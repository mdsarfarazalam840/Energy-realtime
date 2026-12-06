"""Free-tier guards: the producer settings and the compact serializer.

These run without Spark or a cluster, so they cost no serverless quota.
"""
from __future__ import annotations

import json
import os

import pytest

FREE_TIER_BYTES_PER_SECOND = 250 * 1024


@pytest.fixture(autouse=True)
def kafka_env(monkeypatch):
    monkeypatch.setenv("KAFKA_BOOTSTRAP", "example.invalid:12345")
    monkeypatch.setenv("KAFKA_PASSWORD", "not-a-real-password")
    monkeypatch.delenv("KAFKA_COMPRESSION", raising=False)


def test_compact_json_has_no_whitespace():
    from voltscope_kafka import compact_json

    message = {"timestamp": "2026-11-27T00:00:00Z", "icao24": "abc123", "lat": 1.5}
    payload = compact_json(message)

    assert b" " not in payload, "spaces are ~8% of a 250-byte message on a metered link"
    assert json.loads(payload) == message


def test_compact_json_is_smaller_than_default_dumps():
    from voltscope_kafka import compact_json

    message = {"icao24": "abc123", "callsign": "TEST1", "country": "Chile", "source": "adsb.lol"}
    assert len(compact_json(message)) < len(json.dumps(message).encode())


def test_producer_settings_compress_and_batch():
    from voltscope_kafka import producer_settings

    settings = producer_settings("test-client")

    assert settings["compression.type"] == "lz4"
    assert int(settings["batch.size"]) > 0
    assert int(settings["linger.ms"]) >= 5
    # Single broker, replication_factor=1: acks=all and idempotence buy nothing.
    assert settings["acks"] == "1"
    assert settings["enable.idempotence"] is False


def test_producer_settings_keep_tls_and_scram():
    from voltscope_kafka import producer_settings

    settings = producer_settings("test-client")

    assert settings["security.protocol"] == "SASL_SSL"
    assert settings["sasl.mechanism"] == "SCRAM-SHA-256"
    assert settings["ssl.ca.location"].endswith(".pem")


def test_env_str_treats_empty_as_unset():
    from voltscope_kafka import env_str

    os.environ["VOLTSCOPE_TEST_EMPTY"] = ""
    try:
        assert env_str("VOLTSCOPE_TEST_EMPTY", "fallback") == "fallback"
    finally:
        del os.environ["VOLTSCOPE_TEST_EMPTY"]


def test_report_throughput_flags_a_burst_above_the_ceiling(capsys):
    from voltscope_kafka import report_throughput

    # 1 MiB in one second is 4x the 250 KiB/s free-tier ceiling.
    report_throughput(1024 * 1024, 1.0, 100)
    output = capsys.readouterr().out

    assert "warning" in output.lower()
    assert "free-tier ceiling" in output


def test_report_throughput_accepts_a_normal_snapshot(capsys):
    from voltscope_kafka import report_throughput

    report_throughput(160 * 1024, 30.0, 3730)
    output = capsys.readouterr().out

    assert "warning" not in output.lower()
    assert FREE_TIER_BYTES_PER_SECOND // 1024 == 250
