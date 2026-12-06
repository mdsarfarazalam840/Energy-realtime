"""Sample trips test - needs a live Databricks workspace and the sample data.

Skipped automatically when Databricks Connect or workspace auth is missing, so
`pytest` stays usable for the free-tier unit tests without spinning up (and
paying quota for) serverless compute.
"""
from __future__ import annotations

import pytest

pytest.importorskip("databricks.sdk", reason="databricks-sdk is not installed")

try:  # importing databricks.sdk.runtime authenticates as a side effect
    from databricks.sdk.runtime import spark  # noqa: F401
    from pyspark.sql import DataFrame  # noqa: F401
except Exception as exc:  # noqa: BLE001 - no workspace, no credentials, no test
    pytest.skip(f"no Databricks workspace available: {exc}", allow_module_level=True)

from energy_realtime import taxis


def test_find_all_taxis():
    results = taxis.find_all_taxis()
    assert results.count() > 5
