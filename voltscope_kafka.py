"""Kafka producer settings shared by every VoltScope producer.

The Aiven free tier caps a service at **250 KiB/s** of throughput, so the
producer side is where the budget is actually won or lost. Three settings do
almost all of the work:

* `compression.type=lz4` - these messages are repetitive JSON (`"source":
  "adsb.lol"`, `"timestamp": ...` on every record). lz4 typically takes 60-75%
  off the wire, and the free tier counts compressed bytes.
* `linger.ms` + `batch.size` - one request per message means one TLS record per
  message. Waiting 50 ms lets a snapshot of 3730 aircraft leave in ~60 hints
  instead of 3730 round trips.
* `acks=1` with `enable.idempotence=false` - a free-tier service is a single
  broker with `replication_factor=1`, so `acks=all` and idempotence buy nothing
  and only add latency.

`compact_json` is the other half: `json.dumps` inserts a space after every
colon and comma. On a 250-byte message that is ~8% of the payload for free.
"""
from __future__ import annotations

import json
import os
from typing import Any

FREE_TIER_BYTES_PER_SECOND = 250 * 1024


def env_str(name: str, default: str | None = None) -> str | None:
    value = os.environ.get(name)
    return value if value and value.strip() else default


def compact_json(message: dict[str, Any]) -> bytes:
    """Serialize without whitespace - the cheapest win on a metered link."""
    return json.dumps(message, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def producer_settings(client_id: str, extra: dict[str, Any] | None = None) -> dict[str, Any]:
    """Base librdkafka settings for every producer in this repo."""
    settings: dict[str, Any] = {
        "bootstrap.servers": os.environ["KAFKA_BOOTSTRAP"],
        "security.protocol": "SASL_SSL",
        "sasl.mechanism": "SCRAM-SHA-256",
        "sasl.username": env_str("KAFKA_USERNAME", "avnadmin"),
        "sasl.password": os.environ["KAFKA_PASSWORD"],
        "ssl.ca.location": env_str("KAFKA_CA_LOCATION", "aiven_ca.pem"),
        "client.id": client_id,
        # --- free-tier tuning -------------------------------------------------
        "compression.type": env_str("KAFKA_COMPRESSION", "lz4"),
        "linger.ms": "50",
        "batch.size": "65536",
        "queue.buffering.max.messages": "100000",
        "queue.buffering.max.kbytes": "32768",
        "acks": "1",
        "enable.idempotence": False,
        "message.timeout.ms": "30000",
        "request.timeout.ms": "20000",
    }
    if extra:
        settings.update(extra)
    return settings


def bytes_per_second(payload_bytes: int, elapsed_seconds: float) -> float:
    return payload_bytes / elapsed_seconds if elapsed_seconds > 0 else 0.0


def report_throughput(payload_bytes: int, elapsed_seconds: float, count: int) -> None:
    """Print the measured rate against the free-tier ceiling.

    This is the number that proves the free plan is enough - or that a snapshot
    has outgrown it.
    """
    rate = bytes_per_second(payload_bytes, elapsed_seconds)
    pct = 100.0 * rate / FREE_TIER_BYTES_PER_SECOND
    print(
        f"produced {count} message(s), {payload_bytes / 1024:.1f} KiB "
        f"in {elapsed_seconds:.1f}s = {rate / 1024:.1f} KiB/s "
        f"({pct:.0f}% of the {FREE_TIER_BYTES_PER_SECOND // 1024} KiB/s free-tier ceiling)"
    )
    if rate > FREE_TIER_BYTES_PER_SECOND:
        print(
            "warning: this burst is above the free-tier throughput and will be "
            "throttled; raise linger.ms or lower the message count per run."
        )
