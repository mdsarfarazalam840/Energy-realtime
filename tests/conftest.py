"""This file configures pytest, initializes Databricks Connect, and provides fixtures for Spark and loading test data.

Databricks Connect is optional. Pure-Python unit tests (Kafka producer settings,
the free-tier topic plan, the ingest notebook contracts) run with a bare pytest
and cost no serverless quota. Tests that ask for the `spark` or `load_fixture`
fixtures are skipped with a clear message when Databricks Connect is missing.
"""

import csv
import json
import os
import pathlib
import sys
from contextlib import contextmanager

import pytest

_SPARK_IMPORT_ERROR: str | None = None
try:
    from databricks.connect import DatabricksSession
    from databricks.sdk import WorkspaceClient
except ImportError as exc:  # pragma: no cover - environment dependent
    _SPARK_IMPORT_ERROR = (
        f"Databricks Connect is not installed ({exc}). Install it with "
        "'pip install databricks-connect' or run 'uv run pytest'."
    )


def _require_spark_support() -> None:
    if _SPARK_IMPORT_ERROR:
        pytest.skip(_SPARK_IMPORT_ERROR, allow_module_level=False)


@pytest.fixture()
def spark():
    """Provide a SparkSession fixture for tests.

    The session is created here, not in `pytest_configure`, on purpose: on
    Databricks Free Edition every serverless session start spends fair-use
    quota, and a plain unit-test run should not need a cluster at all.

    Minimal example:
        def test_uses_spark(spark):
            df = spark.createDataFrame([(1,)], ["x"])
            assert df.count() == 1
    """
    _require_spark_support()
    _enable_fallback_compute()
    session = DatabricksSession.builder.getOrCreate()
    return session


@pytest.fixture()
def load_fixture(spark):
    """Provide a callable to load JSON or CSV from fixtures/ directory.

    Example usage:

        def test_using_fixture(load_fixture):
            data = load_fixture("my_data.json")
            assert data.count() >= 1
    """

    def _loader(filename: str):
        _require_spark_support()
        path = pathlib.Path(__file__).parent.parent / "fixtures" / filename
        suffix = path.suffix.lower()
        if suffix == ".json":
            rows = json.loads(path.read_text())
            return spark.createDataFrame(rows)
        if suffix == ".csv":
            with path.open(newline="") as f:
                rows = list(csv.DictReader(f))
            return spark.createDataFrame(rows)
        raise ValueError(f"Unsupported fixture type for: {filename}")

    return _loader


def _enable_fallback_compute():
    """Enable serverless compute if no compute is specified."""
    _require_spark_support()
    conf = WorkspaceClient().config
    if conf.serverless_compute_id or conf.cluster_id or os.environ.get("SPARK_REMOTE"):
        return

    url = "https://docs.databricks.com/dev-tools/databricks-connect/cluster-config"
    print("☁️ no compute specified, falling back to serverless compute", file=sys.stderr)
    print(f"  see {url} for manual configuration", file=sys.stdout)

    os.environ["DATABRICKS_SERVERLESS_COMPUTE_ID"] = "auto"


@contextmanager
def _allow_stderr_output(config: pytest.Config):
    """Temporarily disable pytest output capture."""
    capman = config.pluginmanager.get_plugin("capturemanager")
    if capman:
        with capman.global_and_fixture_disabled():
            yield
    else:
        yield


def pytest_configure(config: pytest.Config):
    """Register the suite; create compute lazily, only when a test needs it."""
    with _allow_stderr_output(config):
        # No session is created here. See the `spark` fixture: serverless starts
        # cost Free Edition quota and a pure-Python test must not trigger one.
        pass
