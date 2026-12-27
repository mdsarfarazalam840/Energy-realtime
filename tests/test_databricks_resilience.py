"""Free Edition resilience: quota/paused-workspace handling without a retry storm.

Covers:
  * classification of the real Free Edition error bodies,
  * explicit SQL warehouse start before a statement is sent,
  * the scripts' exit code 75 (EX_TEMPFAIL) so workflows warn and skip,
  * the workflow/resource guards that stop the 5-minute quota burn.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import databricks_errors as de


class FakeResponse:
    """Minimal stand-in for requests.Response."""

    def __init__(self, status: int = 200, body: dict | None = None) -> None:
        self.status_code = status
        self._body = body if body is not None else {}
        self.text = json.dumps(self._body)

    def json(self) -> dict:
        return self._body


def test_real_free_edition_error_bodies_are_classified_temporary():
    messages = [
        '{"error_code":"BAD_REQUEST","message":"The request could not be processed by the warehouse."}',
        '{"error_code":"FEATURE_DISABLED","message":"Triggering new runs for organization 7474656588853491 is currently disabled temporarily."}',
        '{"error_code":"RESOURCE_EXHAUSTED","message":"Cannot create the resource, please try again later."}',
        "Sorry, cannot run the resource because you have hit your free daily limit.",
    ]
    for message in messages:
        assert de.is_temporary_unavailable(message), message


def test_auth_and_sql_errors_are_not_classified_temporary():
    for message in (
        '{"error_code":"UNAUTHENTICATED","message":"Invalid access token."}',
        '{"error_code":"BAD_REQUEST","message":"[PARSE_SYNTAX_ERROR] Syntax error at or near SELECT"}',
        "no job named energy_kafka_job in this workspace",
    ):
        assert not de.is_temporary_unavailable(message), message


def test_message_explains_quota_and_browser_pause():
    message = de.unavailable_message("FEATURE_DISABLED").lower()
    assert "quota" in message
    assert "browser" in message
    assert "free edition" in message


def test_ensure_warehouse_starts_a_stopped_warehouse(monkeypatch):
    import export_dashboard_data as ed

    calls: list[tuple[str, str]] = []
    states = iter(["STOPPED", "STARTING", "RUNNING"])

    def fake_request(self, method, url, json=None, timeout=120):
        calls.append((method, url.rsplit("/", 1)[-1]))
        if method == "GET":
            return FakeResponse(200, {"state": next(states, "RUNNING")})
        return FakeResponse(200, {})

    monkeypatch.setattr("requests.Session.request", fake_request)
    monkeypatch.setattr(ed.time, "sleep", lambda _seconds: None)

    client = ed.SqlClient("https://example.invalid", "token", "wh123")
    assert client.ensure_warehouse(timeout=60) == "RUNNING"
    assert calls[0] == ("GET", "wh123")
    assert ("POST", "start") in calls


def test_ensure_warehouse_raises_unavailable_when_start_is_quota_blocked(monkeypatch):
    import export_dashboard_data as ed

    def fake_request(self, method, url, json=None, timeout=120):
        if method == "GET":
            return FakeResponse(200, {"state": "STOPPED"})
        return FakeResponse(
            400,
            {"error_code": "BAD_REQUEST", "message": "Cannot create the resource, please try again later."},
        )

    monkeypatch.setattr("requests.Session.request", fake_request)
    monkeypatch.setattr(ed.time, "sleep", lambda _seconds: None)

    client = ed.SqlClient("https://example.invalid", "token", "wh123")
    with pytest.raises(de.DatabricksUnavailable):
        client.ensure_warehouse(timeout=30)


def test_statement_warehouse_400_is_retried_then_classified_temporary(monkeypatch):
    import export_dashboard_data as ed

    calls: list[tuple[str, str]] = []
    sleeps: list[float] = []

    def fake_request(self, method, url, json=None, timeout=120):
        if method == "GET":
            calls.append((method, "state"))
            return FakeResponse(200, {"state": "RUNNING"})
        calls.append((method, "statements"))
        return FakeResponse(
            400,
            {
                "error_code": "BAD_REQUEST",
                "message": "The request could not be processed by the warehouse.",
            },
        )

    monkeypatch.setattr("requests.Session.request", fake_request)
    monkeypatch.setattr(ed.time, "sleep", lambda seconds: sleeps.append(seconds))

    client = ed.SqlClient("https://example.invalid", "token", "wh123")
    with pytest.raises(de.DatabricksUnavailable):
        client.query("SELECT 1", label="probe")
    # 4 attempts (1 + 3 retries) and the backoff actually happened.
    assert len([c for c in calls if c[1] == "statements"]) == 4
    assert sleeps == [2, 4, 8]


def test_non_temporary_400_still_raises_export_error(monkeypatch):
    import export_dashboard_data as ed

    def fake_request(self, method, url, json=None, timeout=120):
        if method == "GET":
            return FakeResponse(200, {"state": "RUNNING"})
        return FakeResponse(
            400,
            {
                "error_code": "BAD_REQUEST",
                "message": "[PARSE_SYNTAX_ERROR] Syntax error at or near SELECT",
            },
        )

    monkeypatch.setattr("requests.Session.request", fake_request)
    client = ed.SqlClient("https://example.invalid", "token", "wh123")
    with pytest.raises(ed.ExportError) as excinfo:
        client.query("SELECT 1", label="probe")
    assert not isinstance(excinfo.value, de.DatabricksUnavailable)
    assert "PARSE_SYNTAX_ERROR" in str(excinfo.value)


def test_exporter_returns_exit_code_75_when_databricks_is_unavailable(monkeypatch, tmp_path):
    import export_dashboard_data as ed

    class BlockedClient:
        def __init__(self, *args, **kwargs):
            pass

        def query(self, *args, **kwargs):
            raise de.DatabricksUnavailable(de.unavailable_message("HTTP 400"))

    monkeypatch.setattr(ed, "SqlClient", BlockedClient)
    code = ed.main(
        [
            "--host",
            "https://example.invalid",
            "--token",
            "token",
            "--warehouse-id",
            "wh123",
            "--out",
            str(tmp_path / "energy.json"),
        ]
    )
    assert code == de.EXIT_DATABRICKS_UNAVAILABLE


def test_live_exporter_returns_exit_code_75_when_databricks_is_unavailable(monkeypatch, tmp_path):
    import export_live_data as eld

    class BlockedClient:
        def __init__(self, *args, **kwargs):
            pass

        def query(self, *args, **kwargs):
            raise de.DatabricksUnavailable("blocked")

    monkeypatch.setattr(eld, "SqlClient", BlockedClient)
    code = eld.main(
        [
            "--host",
            "https://example.invalid",
            "--token",
            "token",
            "--warehouse-id",
            "wh123",
            "--out",
            str(tmp_path / "live.json"),
        ]
    )
    assert code == de.EXIT_DATABRICKS_UNAVAILABLE


def test_trigger_returns_exit_code_75_when_run_now_is_disabled(monkeypatch, capsys):
    import trigger_databricks_job as tj

    class BlockedApi:
        def call(self, method, path, payload=None):
            raise de.DatabricksUnavailable(de.unavailable_message("FEATURE_DISABLED"))

    monkeypatch.setenv("DATABRICKS_HOST", "https://example.invalid")
    monkeypatch.setenv("DATABRICKS_TOKEN", "token")
    monkeypatch.setattr(tj, "EnvApi", lambda: BlockedApi())

    code = tj.main(["--job-name", "energy_kafka_job"])
    assert code == de.EXIT_DATABRICKS_UNAVAILABLE
    assert "temporarily unavailable" in capsys.readouterr().out.lower()


def test_trigger_returns_75_when_run_fails_with_warehouse_error(monkeypatch):
    import trigger_databricks_job as tj

    class FailingRunApi:
        def call(self, method, path, payload=None):
            if "/jobs/list" in path:
                return {"jobs": [{"job_id": 42, "settings": {"name": "energy_kafka_job"}}]}
            if path.endswith("/run-now"):
                return {"run_id": 7}
            if "runs/get-output" in path:
                return {
                    "error": "RESOURCE_EXHAUSTED: Cannot create the resource, please try again later."
                }
            if "runs/get?" in path:
                return {
                    "state": {
                        "life_cycle_state": "TERMINATED",
                        "result_state": "FAILED",
                        "state_message": "Workload failed",
                    },
                    "tasks": [{"run_id": 8}],
                }
            raise AssertionError(path)

    monkeypatch.setenv("DATABRICKS_HOST", "https://example.invalid")
    monkeypatch.setenv("DATABRICKS_TOKEN", "token")
    monkeypatch.setattr(tj, "EnvApi", lambda: FailingRunApi())
    monkeypatch.setattr(tj.time, "sleep", lambda _seconds: None)

    code = tj.main(["--job-name", "energy_kafka_job", "--wait", "--max-wait-seconds", "30"])
    assert code == de.EXIT_DATABRICKS_UNAVAILABLE


def test_workflows_no_longer_poll_databricks_every_five_minutes():
    workflows = ROOT / ".github" / "workflows"
    for name in ("live_feed.yml", "crypto_live.yml", "crypto_to_kafka.yml", "crypto_publish.yml"):
        text = (workflows / name).read_text(encoding="utf8")
        assert "cron: \"*/5" not in text and "cron: '*/5" not in text, name
        assert "cron: \"*/15" not in text and "cron: '*/15" not in text, name
    crypto_publish = (workflows / "crypto_publish.yml").read_text(encoding="utf8")
    assert "schedule:" not in crypto_publish
    assert "workflow_run:" not in crypto_publish


def test_jobs_do_not_queue_and_retry_only_once():
    resources = ROOT / "resources"
    for name in ("energy_job.yml", "crypto_job.yml", "flights_job.yml"):
        text = (resources / name).read_text(encoding="utf8")
        assert "enabled: false" in text, name
        assert "max_retries: 1" in text, name
        assert "max_retries: 2" not in text, name
