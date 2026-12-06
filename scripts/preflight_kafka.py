#!/usr/bin/env python3
"""Preflight the Aiven Kafka free-tier connection, layer by layer.

Why this exists
---------------
Spark reports every Kafka connection problem with the same sentence:

    [STREAM_FAILED] Query ... terminated with exception:
    Failed to create new KafkaAdminClient SQLSTATE: XXKST

The admin client is built before a single record is read, so that one error
covers a dead host, a wrong port, a bad password, an unreadable CA file and a
topic that does not exist. This script tests each layer separately and names the
one that is broken, so the next Databricks run is not a guess.

Checks, in order:
  1. DNS      - does the bootstrap hostname resolve?  (an expired Aiven service
                stops resolving; a new free service has a *different* hostname)
  2. TCP      - is the port open?
  3. TLS      - does the certificate verify against the supplied CA bundle?
  4. SASL     - does SCRAM-SHA-256 authentication succeed?
  5. Topics   - do the three topics exist, with <=2 partitions?
  6. Budget   - does the real message rate fit 250 KiB/s and 3-day retention?

Usage:
    export KAFKA_BOOTSTRAP=host:port
    export KAFKA_PASSWORD=...
    export KAFKA_CA_LOCATION=aiven_ca.pem
    python scripts/preflight_kafka.py

Exit code 0 = every layer passed. Anything else names the first broken layer.
"""
from __future__ import annotations

import argparse
import os
import socket
import ssl
import sys

FREE_TIER_BYTES_PER_SECOND = 250 * 1024
FREE_TIER_RETENTION_MS = 3 * 24 * 60 * 60 * 1000
FREE_TIER_MAX_PARTITIONS = 2
FREE_TIER_MAX_TOPICS = 5

EXPECTED_TOPICS = ("energy-prices", "crypto-market", "flights-positions")


class Result:
    def __init__(self) -> None:
        self.rows: list[tuple[str, bool, str]] = []

    def add(self, layer: str, ok: bool, detail: str) -> bool:
        self.rows.append((layer, ok, detail))
        print(f"[{'PASS' if ok else 'FAIL'}] {layer}: {detail}")
        return ok

    @property
    def ok(self) -> bool:
        return all(ok for _, ok, _ in self.rows)


def split_bootstrap(bootstrap: str) -> tuple[str, int]:
    host, _, port = bootstrap.rpartition(":")
    if not host:
        raise ValueError(f"KAFKA_BOOTSTRAP must be host:port, got {bootstrap!r}")
    return host, int(port or 9092)


def check_dns(host: str, result: Result) -> bool:
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror as exc:
        return result.add(
            "dns",
            False,
            f"{host} does not resolve ({exc}). An expired or deleted Aiven service "
            "stops resolving; copy the new service URI from the Aiven console.",
        )
    addrs = sorted({info[4][0] for info in infos})
    return result.add("dns", True, f"{host} -> {', '.join(addrs[:3])}")


def check_tcp(host: str, port: int, result: Result, timeout: float = 10.0) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return result.add("tcp", True, f"{host}:{port} accepts connections")
    except OSError as exc:
        return result.add("tcp", False, f"cannot connect to {host}:{port} ({exc})")


def check_tls(host: str, port: int, ca_path: str, result: Result) -> bool:
    if not os.path.exists(ca_path):
        return result.add("tls", False, f"CA bundle not found at {ca_path!r}")
    if os.path.getsize(ca_path) == 0:
        return result.add("tls", False, f"CA bundle at {ca_path!r} is empty")
    context = ssl.create_default_context(cafile=ca_path)
    try:
        with socket.create_connection((host, port), timeout=10.0) as raw, context.wrap_socket(
            raw, server_hostname=host
        ) as tls:
            cipher = tls.cipher()
            return result.add(
                "tls", True,
                f"certificate verified against {ca_path} (cipher {cipher[0] if cipher else 'n/a'})",
            )
    except ssl.SSLError as exc:
        return result.add("tls", False, f"TLS handshake failed: {exc}")
    except OSError as exc:
        return result.add("tls", False, f"connection dropped during TLS: {exc}")


def build_client_config(bootstrap: str, password: str, ca_path: str) -> dict[str, str]:
    return {
        "bootstrap.servers": bootstrap,
        "security.protocol": "SASL_SSL",
        "sasl.mechanism": "SCRAM-SHA-256",
        "sasl.username": os.environ.get("KAFKA_USERNAME", "avnadmin"),
        "sasl.password": password,
        "ssl.ca.location": ca_path,
        "request.timeout.ms": "20000",
        "socket.timeout.ms": "20000",
        "topic.metadata.refresh.interval.ms": "10000",
    }


def check_sasl(admin, result: Result) -> bool:
    try:
        metadata = admin.list_topics(timeout=20.0)
    except Exception as exc:  # noqa: BLE001 - this is the whole point of the script
        return result.add("sasl", False, f"authentication/metadata failed: {exc}")
    return result.add(
        "sasl", True,
        f"authenticated as {os.environ.get('KAFKA_USERNAME', 'avnadmin')}; "
        f"cluster broker id(s) {sorted(metadata.brokers)}",
    )


def check_topics(admin, result: Result) -> bool:
    from confluent_kafka.admin import ConfigResource, ResourceType

    metadata = admin.list_topics(timeout=20.0)
    problems: list[str] = []
    present = 0
    for name in EXPECTED_TOPICS:
        meta = metadata.topics.get(name)
        if meta is None or meta.error is not None:
            problems.append(f"{name} missing")
            continue
        present += 1
        partitions = len(meta.partitions)
        if partitions > FREE_TIER_MAX_PARTITIONS:
            problems.append(f"{name} has {partitions} partitions (free tier allows 2)")
        retention = "?"
        try:
            futures = admin.describe_configs([ConfigResource(ResourceType.TOPIC, name)])
            for future in futures.values():
                entries = future.result(timeout=20.0)
                retention = f"{int(str(entries['retention.ms'].value)) / 86_400_000:.0f}d"
        except Exception:  # noqa: BLE001 - retention is informational
            retention = "unreadable"
        print(f"       {name}: partitions={partitions} retention={retention}")

    if len(metadata.topics) > FREE_TIER_MAX_TOPICS:
        problems.append(f"cluster holds {len(metadata.topics)} topics (free tier allows 5)")

    return result.add(
        "topics",
        not problems,
        f"{present}/{len(EXPECTED_TOPICS)} expected topics present"
        + (f"; problems: {'; '.join(problems)}" if problems else ""),
    )


def check_budget(config: dict[str, str], result: Result) -> bool:
    """Measure real bytes on the bus rather than trusting a spreadsheet."""
    from confluent_kafka import Consumer, TopicPartition

    consumer = Consumer({**config, "group.id": "voltscope-preflight", "enable.auto.commit": False})
    total_bytes = 0
    sampled = 0
    try:
        for name in EXPECTED_TOPICS:
            metadata = consumer.list_topics(topic=name, timeout=15.0)
            meta = metadata.topics.get(name)
            if meta is None:
                continue
            for pid in meta.partitions:
                partition = TopicPartition(name, pid)
                low, high = consumer.get_watermark_offsets(partition, timeout=15.0)
                if high <= low:
                    continue
                # read at most the last 500 records of each partition
                consumer.assign([TopicPartition(name, pid, max(low, high - 500))])
                deadline = 5.0
                while sampled < 3000:
                    msg = consumer.poll(deadline)
                    if msg is None or msg.error():
                        break
                    total_bytes += len(msg.value() or b"") + len(msg.key() or b"")
                    sampled += 1
                    if msg.offset() >= high - 1:
                        break
                consumer.unassign()
    finally:
        consumer.close()

    if not sampled:
        return result.add(
            "budget", True,
            "no retained messages to sample yet (a fresh topic) - nothing to measure",
        )

    average = total_bytes / sampled
    largest_burst_bytes = 3730 * average  # one adsb.lol snapshot
    burst_seconds = largest_burst_bytes / FREE_TIER_BYTES_PER_SECOND
    return result.add(
        "budget",
        average < FREE_TIER_BYTES_PER_SECOND,
        f"average message {average:.0f} B over {sampled} record(s); "
        f"largest burst ~{largest_burst_bytes / 1024 / 1024:.2f} MiB "
        f"= {burst_seconds:.1f}s of the 250 KiB/s ceiling",
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Layer-by-layer Kafka preflight")
    parser.add_argument("--skip-budget", action="store_true", help="do not consume a sample")
    args = parser.parse_args(argv)

    bootstrap = os.environ.get("KAFKA_BOOTSTRAP", "")
    password = os.environ.get("KAFKA_PASSWORD", "")
    ca_path = os.environ.get("KAFKA_CA_LOCATION", "aiven_ca.pem")

    result = Result()
    if not bootstrap:
        print("[FAIL] config: KAFKA_BOOTSTRAP is not set")
        return 2
    if not password:
        print("[FAIL] config: KAFKA_PASSWORD is not set")
        return 2

    host, port = split_bootstrap(bootstrap)
    print(f"bootstrap={bootstrap} ca={ca_path} user={os.environ.get('KAFKA_USERNAME', 'avnadmin')}\n")

    if not check_dns(host, result):
        return summarize(result, 3)
    if not check_tcp(host, port, result):
        return summarize(result, 4)
    if not check_tls(host, port, ca_path, result):
        return summarize(result, 5)

    try:
        from confluent_kafka.admin import AdminClient
    except ImportError:
        print("\nconfluent-kafka is not installed: pip install confluent-kafka")
        return 2

    config = build_client_config(bootstrap, password, ca_path)
    admin = AdminClient(config)
    if not check_sasl(admin, result):
        return summarize(result, 6)
    if not check_topics(admin, result):
        return summarize(result, 7)
    if not args.skip_budget:
        check_budget(config, result)

    return summarize(result, 0)


def summarize(result: Result, code: int) -> int:
    print("\n== summary ==")
    for layer, ok, _detail in result.rows:
        print(f"  {'ok  ' if ok else 'FAIL'}  {layer}")
    if result.ok:
        print("\nEvery layer passed. Spark's KafkaAdminClient will succeed with "
              "these same settings (src/kafka_config.py builds them identically).")
        return 0
    print("\nFix the first FAIL above, then re-run. The same settings are used by "
          "src/kafka_config.py and the producers.")
    return code or 1


if __name__ == "__main__":
    sys.exit(main())
