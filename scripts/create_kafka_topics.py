#!/usr/bin/env python3
"""Create (or adopt) the Kafka topics the VoltScope pipeline needs, sized for
the Aiven **free** tier.

Free-tier budget this script is written against:

| Limit                     | Value                          |
|---------------------------|--------------------------------|
| Throughput                | 250 KiB/s                      |
| Retention                 | up to 3 days                   |
| Topics                    | 5, each with 2 partitions      |
| Schema Registry / REST    | included                       |

Consequences baked in here:

* `num_partitions=2`, not 1 - the plan gives you two, and two partitions double
  the producer's parallelism without touching the throughput ceiling.
* `replication_factor=1` - a free-tier service is a single broker. Asking for
  more fails with INVALID_REPLICATION_FACTOR.
* `retention.ms=259200000` (3 days) - the maximum. The ingest notebooks therefore
  treat `startingOffsets=earliest` as a bounded 3-day replay.
* `compression.type=producer` - the brokers do not re-compress; the producers
  already send lz4.
* Three topics only. Five are allowed; the remaining two are the safety margin,
  because Aiven also counts internal/consumer-group bookkeeping against limits.

Idempotent: existing topics are adopted, not recreated, and their partition
count and retention are reported so you can see whether they match the plan.

Usage:
    export KAFKA_BOOTSTRAP=host:port KAFKA_PASSWORD=... KAFKA_CA_LOCATION=aiven_ca.pem
    python scripts/create_kafka_topics.py            # create + report
    python scripts/create_kafka_topics.py --dry-run  # report only
"""
from __future__ import annotations

import argparse
import os

FREE_TIER_MAX_TOPICS = 5
FREE_TIER_MAX_PARTITIONS = 2
FREE_TIER_RETENTION_MS = 3 * 24 * 60 * 60 * 1000
FREE_TIER_BYTES_PER_SECOND = 250 * 1024

# topic -> why it exists, so the report explains the plan rather than listing names
TOPICS: dict[str, str] = {
    "energy-prices": "AEMO 5-min dispatch, ENTSO-E day-ahead, Elecz spot",
    "crypto-market": "CoinGecko market + trending, one message per coin per run",
    "flights-positions": "adsb.lol aircraft snapshot, one message per aircraft",
}

TOPIC_CONFIG = {
    "retention.ms": str(FREE_TIER_RETENTION_MS),
    "cleanup.policy": "delete",
    "compression.type": "producer",
    "min.insync.replicas": "1",
    "segment.ms": str(6 * 60 * 60 * 1000),
    "max.message.bytes": str(1024 * 1024),
}


def build_config() -> dict[str, str]:
    bootstrap = os.environ.get("KAFKA_BOOTSTRAP")
    password = os.environ.get("KAFKA_PASSWORD")
    missing = [n for n, v in (("KAFKA_BOOTSTRAP", bootstrap), ("KAFKA_PASSWORD", password)) if not v]
    if missing:
        raise SystemExit(f"error: missing required env: {', '.join(missing)}")
    return {
        "bootstrap.servers": bootstrap,
        "security.protocol": "SASL_SSL",
        "sasl.mechanism": "SCRAM-SHA-256",
        "sasl.username": os.environ.get("KAFKA_USERNAME", "avnadmin"),
        "sasl.password": password,
        "ssl.ca.location": os.environ.get("KAFKA_CA_LOCATION", "aiven_ca.pem"),
        "request.timeout.ms": "20000",
        "socket.timeout.ms": "20000",
    }


def existing_topics(admin) -> dict[str, int]:
    """Return topic -> partition count for topics that already exist."""
    md = admin.list_topics(timeout=20.0)
    found = {}
    for name, meta in md.topics.items():
        if meta.error is not None:
            continue
        found[name] = len(meta.partitions)
    return found


def topic_settings(admin, topic: str) -> dict[str, str]:
    """Read config entries for one topic; missing keys mean broker defaults."""
    from confluent_kafka.admin import ConfigResource, ResourceType

    futures = admin.describe_configs([ConfigResource(ResourceType.TOPIC, topic)])
    result: dict[str, str] = {}
    for future in futures.values():
        try:
            for key, entry in future.result(timeout=20.0).items():
                result[key] = str(entry.value)
        except Exception as exc:  # noqa: BLE001 - report, never crash the run
            print(f"  warning: could not read config for {topic}: {exc}")
    return result


def create(admin, dry_run: bool) -> int:
    from confluent_kafka.admin import NewTopic

    existing = existing_topics(admin)
    print(f"cluster already holds {len(existing)} topic(s): {', '.join(sorted(existing)) or '(none)'}")

    to_create = [name for name in TOPICS if name not in existing]
    if to_create and len(existing) + len(to_create) > FREE_TIER_MAX_TOPICS:
        print(
            f"error: creating {len(to_create)} topic(s) would exceed the free tier's "
            f"{FREE_TIER_MAX_TOPICS}-topic limit ({len(existing)} already present)."
        )
        return 1

    if dry_run:
        print(f"dry run: would create {to_create or 'nothing'}")
        return 0

    if to_create:
        wanted = [
            NewTopic(name, num_partitions=FREE_TIER_MAX_PARTITIONS,
                     replication_factor=1, config=TOPIC_CONFIG)
            for name in to_create
        ]
        futures = admin.create_topics(wanted, request_timeout=30.0, operation_timeout=30.0)
        for topic, future in futures.items():
            try:
                future.result(timeout=30.0)
                print(f"created '{topic}' (2 partitions, rf=1, retention=3d)")
            except Exception as exc:  # noqa: BLE001 - fall back, then report
                text = str(exc)
                if "TOPIC_ALREADY_EXISTS" in text:
                    print(f"'{topic}' already existed; adopting it")
                    continue
                print(f"error creating '{topic}': {exc}")
                return 1

    return verify(admin)


def verify(admin) -> int:
    """Prove the topics exist, are shaped for the free tier, and report budget."""
    problems: list[str] = []
    md = admin.list_topics(timeout=20.0)
    print("\n== topic report ==")
    for name, purpose in TOPICS.items():
        meta = md.topics.get(name)
        if meta is None or meta.error is not None:
            print(f"  MISSING  {name}")
            problems.append(f"{name} is missing")
            continue
        partitions = len(meta.partitions)
        config = topic_settings(admin, name)
        retention = config.get("retention.ms", "(broker default)")
        try:
            retention_ms = int(retention)
            retention_txt = f"{retention_ms / 86_400_000:.0f}d" if retention_ms > 0 else "infinite"
            if retention_ms > FREE_TIER_RETENTION_MS:
                problems.append(f"{name} retention {retention_txt} exceeds the 3-day free-tier cap")
        except ValueError:
            retention_txt = retention
        if partitions > FREE_TIER_MAX_PARTITIONS:
            problems.append(f"{name} has {partitions} partitions; the free tier allows 2")
        leaders = {p.leader for p in meta.partitions.values()}
        print(
            f"  OK       {name}: partitions={partitions} replicas="
            f"{ {p.id: len(p.replicas) for p in meta.partitions.values()} } "
            f"retention={retention_txt} leaders={sorted(leaders)}"
        )
        print(f"           purpose: {purpose}")

    # Sample the watermarks so the report shows real traffic, not just config.
    print("\n== message volume ==")
    try:
        from confluent_kafka import Consumer, TopicPartition

        consumer = Consumer({**build_config(), "group.id": "voltscope-topic-report",
                             "enable.auto.commit": False})
        for name in TOPICS:
            meta = md.topics.get(name)
            if meta is None:
                continue
            total = 0
            for pid in meta.partitions:
                low, high = consumer.get_watermark_offsets(TopicPartition(name, pid), timeout=10.0)
                total += max(0, high - low)
            print(f"  {name}: {total} message(s) retained")
        consumer.close()
    except Exception as exc:  # noqa: BLE001 - reporting only
        print(f"  (watermark sample skipped: {exc})")

    print("\n== free-tier budget ==")
    print(f"  topics:     {len(md.topics)} present / {FREE_TIER_MAX_TOPICS} allowed")
    print(f"  partitions: max {FREE_TIER_MAX_PARTITIONS} per topic")
    print(f"  retention:  {FREE_TIER_RETENTION_MS // 86_400_000} days")
    print(f"  throughput: {FREE_TIER_BYTES_PER_SECOND // 1024} KiB/s "
          f"({FREE_TIER_BYTES_PER_SECOND * 86400 / 1e9:.1f} GB/day ceiling)")
    print("  note: the largest single burst in this pipeline is one adsb.lol snapshot,")
    print("        ~3.7k messages x 250 B = 0.93 MiB, about 3.7s of the ceiling.")

    if problems:
        print("\nproblems:")
        for problem in problems:
            print(f"  - {problem}")
        return 1
    print("\nall topics present and shaped for the free tier.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="report the plan without creating")
    parser.add_argument("--verify-only", action="store_true", help="only verify existing topics")
    args = parser.parse_args(argv)

    from confluent_kafka.admin import AdminClient

    admin = AdminClient(build_config())
    if args.verify_only:
        return verify(admin)
    return create(admin, args.dry_run)


if __name__ == "__main__":
    raise SystemExit(main())
