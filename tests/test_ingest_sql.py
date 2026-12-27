"""The Kafka ingest must stay SQL, and must stay idempotent.

Background: serverless compute on Free Edition is Unity Catalog *shared* access
mode, where the Python Kafka connector rejects SASL credentials:

    [UNSUPPORTED_STREAMING_OPTIONS_PERMISSION_ENFORCED] Streaming options
    kafka.sasl.password, kafka.sasl.username are not supported for data source
    kafka on a shared cluster. SQLSTATE: 0A000

That fires for `kafka.sasl.username`/`password` and for a `kafka.sasl.jaas.config`
containing them, because Databricks normalises the jaas string into those same
two options before the permission check. The SQL `read_kafka` table function
resolves `secret()` after the check and is supported.

These tests keep that decision locked in, and keep every merge key correct.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SQL_DIR = ROOT / "src" / "sql"

FILES = {
    "energy_prices_ingest.sql": ("energy-prices", "energy_prices_realtime"),
    "crypto_market_ingest.sql": ("crypto-market", "crypto_market_realtime"),
    "flights_positions_ingest.sql": ("flights-positions", "flights_positions"),
}


def read(name: str) -> str:
    return (SQL_DIR / name).read_text(encoding="utf8")


@pytest.mark.parametrize("name", FILES)
def test_file_exists_and_merges_into_the_contract_table(name: str):
    topic, table = FILES[name]
    sql = read(name)

    assert f"MERGE INTO workspace.default.{table}" in sql
    assert f"subscribe => '{topic}'" in sql


@pytest.mark.parametrize("name", FILES)
def test_uses_sql_read_kafka_with_secret(name: str):
    sql = read(name)

    assert "FROM read_kafka(" in sql, "Python Kafka auth is rejected on shared compute"
    assert "secret('kafka-scope', 'kafka-bootstrap')" in sql
    assert "secret('kafka-scope', 'aiven-password')" in sql


@pytest.mark.parametrize("name", FILES)
def test_uses_the_shaded_scram_login_module(name: str):
    sql = read(name)

    # Databricks requires kafkashaded. in front of every org.apache.kafka class.
    assert "kafkashaded.org.apache.kafka.common.security.scram.ScramLoginModule" in sql
    assert "required username=" in sql


@pytest.mark.parametrize("name", FILES)
def test_never_contains_a_literal_password(name: str):
    sql = read(name)

    # The only thing allowed after `password="` is the secret() call.
    literals = re.findall(r'password="(?!\')([^"\']{6,})', sql)
    assert not literals, f"a password literal leaked into {name}: {literals}"
    assert sql.count("secret('kafka-scope', 'aiven-password')") == 1


@pytest.mark.parametrize("name", FILES)
def test_dedupes_the_source_before_merging(name: str):
    sql = read(name)

    # Delta MERGE fails with "multiple source rows matched" without this: a
    # batch read re-reads the whole retention window on every run.
    assert "row_number() OVER (" in sql
    assert "WHERE rn = 1" in sql


@pytest.mark.parametrize("name", FILES)
def test_bounds_the_read_to_the_retention_window(name: str):
    sql = read(name)

    assert "startingOffsets => 'earliest'" in sql
    assert "endingOffsets => 'latest'" in sql
    # 3-day retention is what makes `earliest` bounded rather than unbounded.
    assert "`kafka.request.timeout.ms`" in sql


def test_flights_prunes_to_new_snapshots_only():
    """~78k retained rows per run would otherwise be merged every trigger."""
    sql = read("flights_positions_ingest.sql")

    assert "coalesce(max(snapshot_id)" in sql
    assert "snapshot_id >= (" in sql


def test_energy_and_crypto_prune_to_newer_rows_only():
    """The MERGE source must not carry the whole 3-day Kafka retention."""
    for name in ("energy_prices_ingest.sql", "crypto_market_ingest.sql"):
        sql = read(name)
        assert "LEFT JOIN (" in sql, name
        assert "max(to_timestamp(timestamp)) AS max_ts" in sql, name
        assert "to_timestamp(k.msg.timestamp) >= seen.max_ts" in sql, name

    energy = read("energy_prices_ingest.sql")
    # Per-source cutoff: ENTSO-E day-ahead timestamps are in the future, so a
    # single global max would prune every AEMO/Elecz real-time row.
    assert "GROUP BY source, zone" in energy
    crypto = read("crypto_market_ingest.sql")
    assert "GROUP BY coin_id" in crypto


def test_merge_keys_match_the_message_contract():
    assert "ON  t.timestamp = s.timestamp" in read("energy_prices_ingest.sql")
    assert "AND t.zone = s.zone" in read("energy_prices_ingest.sql")
    assert "AND t.source = s.source" in read("energy_prices_ingest.sql")

    assert "AND t.coin_id = s.coin_id" in read("crypto_market_ingest.sql")

    flights = read("flights_positions_ingest.sql")
    assert "ON  t.snapshot_id = s.snapshot_id" in flights
    assert "AND t.icao24 = s.icao24" in flights


def test_topics_match_the_topic_plan():
    import sys

    sys.path.insert(0, str(ROOT / "scripts"))
    import create_kafka_topics as plan

    for name, (topic, _table) in FILES.items():
        assert topic in plan.TOPICS, f"{name} reads a topic the plan does not create"
    # And the other way round: every planned topic must have an ingest file.
    assert set(plan.TOPICS) == {topic for topic, _table in FILES.values()}


def test_every_topic_has_exactly_one_ingest_file():
    topics = [re.search(r"subscribe => '([^']+)'", read(n)).group(1) for n in FILES]
    assert sorted(topics) == sorted(["energy-prices", "crypto-market", "flights-positions"])
    assert len(set(topics)) == len(topics), "two files read the same topic"


def test_no_notebook_kafka_path_remains():
    """The Python streaming path cannot work on this workspace - keep it gone."""
    for leftover in ("kafka_ingest.ipynb", "crypto_ingest.ipynb", "flights_ingest.ipynb",
                     "kafka_config.py"):
        assert not (ROOT / "src" / leftover).exists(), (
            f"src/{leftover} is back; Python Kafka auth fails with "
            "UNSUPPORTED_STREAMING_OPTIONS_PERMISSION_ENFORCED on shared compute"
        )
