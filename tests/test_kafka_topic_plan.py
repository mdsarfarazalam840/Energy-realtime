"""The topic plan must fit the Aiven free tier.

Free tier: 250 KiB/s, 3-day retention, 5 topics with 2 partitions each. These
tests pin the plan so a future edit cannot quietly ask for a third partition or
a longer retention and get rejected at creation time.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))


def test_three_topics_leave_headroom_under_the_five_topic_limit():
    import create_kafka_topics as plan

    assert len(plan.TOPICS) == 3
    assert len(plan.TOPICS) < plan.FREE_TIER_MAX_TOPICS
    assert set(plan.TOPICS) == {"energy-prices", "crypto-market", "flights-positions"}


def test_topic_config_asks_for_exactly_two_partitions_and_one_replica():
    import create_kafka_topics as plan

    assert plan.FREE_TIER_MAX_PARTITIONS == 2
    assert plan.TOPIC_CONFIG["min.insync.replicas"] == "1"
    assert plan.TOPIC_CONFIG["cleanup.policy"] == "delete"
    assert plan.TOPIC_CONFIG["compression.type"] == "producer"


def test_retention_is_exactly_the_three_day_cap():
    import create_kafka_topics as plan

    assert plan.TOPIC_CONFIG["retention.ms"] == str(3 * 24 * 60 * 60 * 1000)
    assert plan.FREE_TIER_RETENTION_MS == 259_200_000


def test_throughput_constant_matches_the_plan():
    import create_kafka_topics as plan

    assert plan.FREE_TIER_BYTES_PER_SECOND == 250 * 1024


@pytest.mark.parametrize(
    "bootstrap,expected",
    [
        ("kafka-123.l.aivencloud.com:26452", ("kafka-123.l.aivencloud.com", 26452)),
        ("localhost:9092", ("localhost", 9092)),
        ("broker.example.com:9092", ("broker.example.com", 9092)),
    ],
)
def test_preflight_splits_bootstrap(bootstrap, expected):
    import preflight_kafka

    assert preflight_kafka.split_bootstrap(bootstrap) == expected


def test_preflight_rejects_a_scheme_in_the_bootstrap():
    import preflight_kafka

    with pytest.raises(ValueError):
        preflight_kafka.split_bootstrap("https://example.com")


def test_preflight_expected_topics_match_the_plan():
    import create_kafka_topics
    import preflight_kafka

    assert set(preflight_kafka.EXPECTED_TOPICS) == set(create_kafka_topics.TOPICS)
