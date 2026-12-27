#!/usr/bin/env python3
"""Trigger (and optionally wait for) a Databricks job by name.

Replaces the `curl | jq` blocks that were copied into four workflows. Those had
two problems that both looked like "serverless compute is down":

1. `https://${{ secrets.DATABRICKS_HOST }}` - if the secret already contains
   `https://`, the request goes to `https://https://...` and fails.
2. Hardcoded job ids. Every `databricks bundle deploy` creates a job whose name
   carries a mode prefix (`[dev user] energy_kafka_job`); after a re-deploy the
   id can change, and a stale id silently triggers nothing.

This script normalises the host, finds the job by name suffix (so dev and prod
names both work), refuses to stack a second run on top of an active one, and
reports the terminal state. Exit code 0 means the run succeeded.

Two transports, because it runs in two places:
  * GitHub Actions - a PAT in DATABRICKS_HOST / DATABRICKS_TOKEN, no SDK needed.
  * a laptop - `databricks auth login`, i.e. an OAuth profile: pass --profile.

Usage:
    # in CI (env vars set)
    python scripts/trigger_databricks_job.py --job-name energy_kafka_job --wait

    # on a laptop, against the authenticated CLI profile
    python scripts/trigger_databricks_job.py --job-name energy_kafka_job \
        --profile DEFAULT --wait --print-output

    # just check the job resolves, without spending compute
    python scripts/trigger_databricks_job.py --job-name energy_kafka_job \
        --profile DEFAULT --dry-run

Environment (CI):
    DATABRICKS_HOST   workspace host, with or without scheme
    DATABRICKS_TOKEN  personal access token
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

try:
    from databricks_errors import (
        EXIT_DATABRICKS_UNAVAILABLE,
        DatabricksUnavailable,
        is_temporary_unavailable,
        unavailable_message,
    )
except ModuleNotFoundError:  # Imported from the repository root.
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from databricks_errors import (  # type: ignore[no-redef]
        EXIT_DATABRICKS_UNAVAILABLE,
        DatabricksUnavailable,
        is_temporary_unavailable,
        unavailable_message,
    )


def fail(message: str, code: int = 1) -> int:
    print(f"::error::{message}" if os.environ.get("GITHUB_ACTIONS") else f"error: {message}")
    return code


class EnvApi:
    """DATABRICKS_HOST + DATABRICKS_TOKEN transport (what CI uses)."""

    def __init__(self) -> None:
        host = (os.environ.get("DATABRICKS_HOST") or "").strip()
        if not host:
            raise SystemExit(
                "DATABRICKS_HOST is not set. In CI it comes from a secret; locally run "
                "with --profile DEFAULT instead."
            )
        for prefix in ("https://", "http://"):
            while host.startswith(prefix):
                host = host[len(prefix):]
        self._host = f"https://{host.rstrip('/')}"
        token = (os.environ.get("DATABRICKS_TOKEN") or "").strip()
        if not token:
            raise SystemExit("DATABRICKS_TOKEN is not set")
        self._token = token

    def call(self, method: str, path: str, payload: dict | None = None) -> dict:
        data = json.dumps(payload).encode() if payload is not None else None
        req = urllib.request.Request(f"{self._host}{path}", data=data, method=method)
        req.add_header("Authorization", f"Bearer {self._token}")
        if data is not None:
            req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req, timeout=60) as response:
                body = response.read().decode()
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode()[:800]
            if is_temporary_unavailable(detail):
                raise DatabricksUnavailable(unavailable_message(detail)) from exc
            raise RuntimeError(f"{method} {path} -> HTTP {exc.code}: {detail}") from exc
        return json.loads(body) if body.strip() else {}


class SdkApi:
    """Authenticated CLI profile transport (what a laptop uses)."""

    def __init__(self, profile: str) -> None:
        try:
            from databricks.sdk import WorkspaceClient
        except ImportError:
            raise SystemExit(
                "databricks-sdk is not installed. Either 'pip install databricks-sdk' "
                "or export DATABRICKS_HOST and DATABRICKS_TOKEN."
            )
        self._client = WorkspaceClient(profile=profile)
        self._do = self._client.api_client.do

    def call(self, method: str, path: str, payload: dict | None = None) -> dict:
        if payload is None:
            return self._do(method, path)
        return self._do(method, path, body=payload)


_API = None


def api(method: str, path: str, payload: dict | None = None) -> dict:
    return _API.call(method, path, payload)


def find_job(name: str) -> int | None:
    """Resolve a bundle job by name, preferring the production copy.

    A workspace can hold two copies at once - `energy_kafka_job` (prod) and
    `[dev user] energy_kafka_job` (dev mode). They share the same Delta tables,
    so picking the wrong one runs stale code against live tables. An exact,
    unprefixed name always wins; the dev copy is only used when no prod job
    exists. Ties go to the newest job.

    The `name` query parameter is not a reliable filter across workspaces: it
    matches the full job name, so `[dev user] energy_kafka_job` can come back
    empty. When the filtered call finds nothing, list everything and match on
    the suffix ourselves.
    """
    query = urllib.parse.urlencode({"name": name, "limit": 50})
    try:
        payload = api("GET", f"/api/2.1/jobs/list?{query}")
    except RuntimeError:
        payload = {}

    def matches(jobs: list[dict]) -> list[dict]:
        found = []
        for job in jobs:
            full = str(job.get("settings", {}).get("name", ""))
            if full.split("] ")[-1] == name:
                found.append(job)
        return found

    candidates = matches(payload.get("jobs", []))
    if not candidates:
        try:
            payload = api("GET", "/api/2.1/jobs/list?limit=50")
        except RuntimeError:
            return None
        candidates = matches(payload.get("jobs", []))
    if not candidates:
        return None

    def sort_key(job: dict) -> tuple[int, int]:
        full = str(job.get("settings", {}).get("name", ""))
        # 1 for an exact prod name, 0 for a `[dev ...]` prefixed copy.
        return (1 if full == name else 0, int(job.get("created_time", 0)))

    candidates.sort(key=sort_key)
    return int(candidates[-1]["job_id"])


def active_runs(job_id: int) -> list[dict]:
    try:
        payload = api("GET", f"/api/2.1/jobs/runs/list?job_id={job_id}&active_only=true&limit=5")
    except RuntimeError:
        return []
    return payload.get("runs", [])


def print_task_output(run_id: int) -> None:
    """Show the notebook exit value or the error, so a local run needs no UI tab."""
    try:
        run = api("GET", f"/api/2.1/jobs/runs/get?run_id={run_id}")
    except RuntimeError as exc:
        print(f"could not read run {run_id}: {exc}")
        return
    for task in run.get("tasks", []):
        task_run = task.get("run_id")
        if not task_run:
            continue
        print(f"  --- {task.get('task_key')} ---")
        try:
            output = api("GET", f"/api/2.1/jobs/runs/get-output?run_id={task_run}")
        except RuntimeError as exc:
            print(f"  output unavailable: {exc}")
            continue
        result = (output.get("notebook_output") or {}).get("result")
        if result:
            print(f"  notebook exit: {result}")
        error = (output.get("error") or "").strip()
        if error:
            print(f"  error: {error.splitlines()[0][:400]}")
            if "Create it with:" in error:
                print(f"  fix: {error.split('Create it with:')[-1].strip()[:200]}")


def run_error_text(run_id: int) -> str:
    """Collect task error text for a failed run (e.g. warehouse quota errors)."""
    try:
        run = api("GET", f"/api/2.1/jobs/runs/get?run_id={run_id}")
    except RuntimeError:
        return ""
    parts: list[str] = []
    for task in run.get("tasks", []):
        task_run = task.get("run_id")
        if not task_run:
            continue
        try:
            output = api("GET", f"/api/2.1/jobs/runs/get-output?run_id={task_run}")
        except RuntimeError:
            continue
        error = (output.get("error") or "").strip()
        if error:
            parts.append(error)
        result = (output.get("notebook_output") or {}).get("result")
        if result:
            parts.append(str(result))
    return "\n".join(parts)


def main(argv: list[str] | None = None) -> int:
    global _API

    parser = argparse.ArgumentParser(description="Trigger a Databricks job by name")
    parser.add_argument("--job-name", required=True,
                        help="bundle job name, without the dev/prod prefix")
    parser.add_argument("--job-id", default=os.environ.get("DATABRICKS_JOB_ID"),
                        help="skip the name lookup and use this id (optional)")
    parser.add_argument("--wait", action="store_true", help="poll until the run is terminal")
    parser.add_argument("--skip-if-running", action="store_true",
                        help="exit 0 without triggering when a run is already active")
    parser.add_argument("--max-wait-seconds", type=int, default=900)
    parser.add_argument("--profile", default=None,
                        help="Databricks CLI profile; use this locally instead of the "
                             "DATABRICKS_HOST / DATABRICKS_TOKEN env vars")
    parser.add_argument("--print-output", action="store_true",
                        help="show each task's notebook exit value or error")
    parser.add_argument("--dry-run", action="store_true",
                        help="resolve the job and stop, without spending compute")
    args = parser.parse_args(argv)

    has_env = bool(os.environ.get("DATABRICKS_HOST") and os.environ.get("DATABRICKS_TOKEN"))
    _API = EnvApi() if has_env and not args.profile else SdkApi(args.profile or "DEFAULT")

    try:
        return _run(args)
    except DatabricksUnavailable as exc:
        # Free Edition fair-use quota or a paused workspace: warn and let the
        # caller skip this tick instead of retrying in a hot loop.
        prefix = "::warning::" if os.environ.get("GITHUB_ACTIONS") else "warning: "
        print(f"{prefix}{exc}")
        return EXIT_DATABRICKS_UNAVAILABLE


def _run(args: argparse.Namespace) -> int:
    if args.job_id:
        job_id = int(args.job_id)
    else:
        found = find_job(args.job_name)
        if found is None:
            return fail(
                f"no job named {args.job_name!r} in this workspace. Deploy it with "
                "`databricks bundle deploy --target prod`."
            )
        job_id = found
    print(f"job {args.job_name} -> id {job_id}")

    if args.dry_run:
        print("dry run: job resolved, nothing triggered")
        return 0

    if args.skip_if_running:
        active = active_runs(job_id)
        if active:
            states = ", ".join(
                f"{r['run_id']}:{r.get('status', {}).get('state', 'ACTIVE')}" for r in active
            )
            print(f"::notice::skipping trigger, a run is already active ({states})")
            return 0

    try:
        created = api("POST", "/api/2.1/jobs/run-now", {"job_id": job_id})
    except RuntimeError as exc:
        return fail(f"could not start {args.job_name}: {exc}")
    run_id = created.get("run_id")
    if not run_id:
        return fail(f"run-now returned no run_id: {created}")
    print(f"started run {run_id}")
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf8") as handle:
            handle.write(f"run_id={run_id}\n")

    if not args.wait:
        return 0

    deadline = time.monotonic() + args.max_wait_seconds
    last = ""
    while time.monotonic() < deadline:
        try:
            run = api("GET", f"/api/2.1/jobs/runs/get?run_id={run_id}")
        except RuntimeError as exc:
            print(f"poll failed: {exc}")
            time.sleep(10)
            continue
        state = run.get("state", {})
        life = state.get("life_cycle_state", "")
        result = state.get("result_state") or ""
        line = f"{life}{'/' + result if result else ''}"
        if line != last:
            print(f"run {run_id}: {line}")
            last = line
        if life in {"TERMINATED", "SKIPPED", "INTERNAL_ERROR"}:
            if args.print_output:
                print_task_output(run_id)
            if result == "SUCCESS":
                print(f"run {run_id} succeeded")
                return 0
            message = (state.get("state_message") or "").strip().splitlines()
            full_message = "\n".join(message)
            if not is_temporary_unavailable(full_message):
                full_message = f"{full_message}\n{run_error_text(run_id)}"
            if is_temporary_unavailable(full_message):
                raise DatabricksUnavailable(unavailable_message(full_message))
            print(f"::warning::run {run_id} ended {line}")
            if message:
                print(message[0][:500])
            return 1
        time.sleep(10)

    print(f"::warning::run {run_id} still active after {args.max_wait_seconds}s")
    return 1


if __name__ == "__main__":
    sys.exit(main())
