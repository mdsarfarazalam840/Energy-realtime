#!/usr/bin/env python3
"""Report (and optionally delete) the structured-streaming checkpoints.

Why this matters after an Aiven service change
----------------------------------------------
A Stream checkpoint stores **absolute Kafka offsets**, e.g.
`{"energy-prices":{"0":6040}}`. A brand-new free-tier service starts at offset
0. Spark keeps asking for offset 6040, which does not exist, and with
`failOnDataLoss=false` it silently skips to the end - so a "successful" job can
write nothing at all.

Deleting the checkpoint makes the next run start from `startingOffsets`, which
this repo sets to `earliest` (bounded by the 3-day retention).

Safe by default: without `--force` it only reports.

Usage:
    python scripts/reset_kafka_checkpoints.py                     # report
    python scripts/reset_kafka_checkpoints.py --force              # delete state
    python scripts/reset_kafka_checkpoints.py --force --only crypto

Environment:
    DATABRICKS_HOST / DATABRICKS_TOKEN, or an authenticated CLI profile.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

VOLUME_ROOT = os.environ.get("CHECKPOINT_ROOT", "/Volumes/workspace/default/energy_realtime")

STREAMS = {
    "energy": "checkpoints",
    "crypto": "checkpoints-crypto",
    "flights": "checkpoints-flights",
}


def client(profile: str | None = "DEFAULT"):
    """Build an authenticated client from an explicit CLI profile.

    The profile is passed explicitly on purpose. Calling `WorkspaceClient()`
    with no argument lets the SDK resolve its own default, and this machine has
    two profiles for the same host - `DEFAULT` (valid) and `DEV` (expired
    refresh token). With no profile the SDK can pick the expired one and fail
    with "A new access token could not be retrieved", which looks like a Kafka
    or checkpoint problem but is only auth.
    """
    try:
        from databricks.sdk import WorkspaceClient
    except ImportError:
        raise SystemExit("databricks-sdk is not installed: pip install databricks-sdk")

    try:
        if profile is None:
            return WorkspaceClient()  # DATABRICKS_HOST / DATABRICKS_TOKEN
        return WorkspaceClient(profile=profile)
    except Exception as exc:
        lines = [
            f"Could not authenticate with profile {profile!r}.",
            f"  {str(exc).splitlines()[-1][:240]}",
            "",
            "Profiles in ~/.databrickscfg:",
        ]
        lines += [f"  {name}" for name in _profile_names()]
        lines += [
            "",
            "Fix one of these:",
            "  databricks auth login --profile DEFAULT      # refresh the valid profile, or",
            "  python scripts/reset_kafka_checkpoints.py --profile <valid-profile-name>",
        ]
        raise SystemExit("\n".join(lines)) from exc


def _profile_names() -> list[str]:
    """Section names from ~/.databrickscfg. Never reads a token value."""
    path = Path.home() / ".databrickscfg"
    if not path.exists():
        return ["(no ~/.databrickscfg found)"]
    names = []
    for line in path.read_text(encoding="utf8", errors="replace").splitlines():
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            names.append(stripped[1:-1])
    return [name for name in names if not name.startswith("__")] or ["(none)"]


def read_offset(ws, checkpoint: str) -> str:
    """Newest offsets batch, as raw JSON."""
    directory = f"{checkpoint}/offsets"
    try:
        entries = list(ws.files.list_directory_contents(directory))
    except Exception as exc:  # noqa: BLE001 - a missing checkpoint is normal
        return f"(no offsets: {exc})"
    numeric = []
    for entry in entries:
        name = (entry.name or "").rsplit("/", 1)[-1]
        if name.isdigit():
            numeric.append(int(name))
    if not numeric:
        return "(empty)"
    latest = max(numeric)
    try:
        response = ws.files.download(f"{directory}/{latest}")
        raw = response.contents.read().decode("utf8", "replace")
    except Exception as exc:  # noqa: BLE001 - reporting only
        return f"(unreadable: {exc})"
    for line in raw.splitlines():
        line = line.strip()
        if line.startswith("{") and ":" in line:
            try:
                payload = json.loads(line)
            except json.JSONDecodeError:
                continue
            if all(isinstance(v, dict) for v in payload.values()):
                return json.dumps(payload)
    return "(no offsets in file)"


def delete(ws, checkpoint: str) -> int:
    removed = 0
    stack = [checkpoint]
    while stack:
        current = stack.pop()
        try:
            entries = list(ws.files.list_directory_contents(current))
        except Exception as exc:  # noqa: BLE001 - keep going, report at the end
            print(f"  could not list {current}: {exc}")
            continue
        for entry in entries:
            if entry.is_directory:
                stack.append(entry.path)
            else:
                try:
                    ws.files.delete(entry.path)
                    removed += 1
                except Exception as exc:  # noqa: BLE001
                    print(f"  could not delete {entry.path}: {exc}")
    return removed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Report or clear streaming checkpoints")
    parser.add_argument("--force", action="store_true", help="actually delete the checkpoint state")
    parser.add_argument("--only", choices=sorted(STREAMS), help="limit to one stream")
    parser.add_argument("--profile", default="DEFAULT",
                        help="Databricks CLI profile (default DEFAULT)")
    parser.add_argument("--no-profile", action="store_true",
                        help="use DATABRICKS_HOST / DATABRICKS_TOKEN instead of a profile")
    args = parser.parse_args(argv)

    ws = client(None if args.no_profile else args.profile)
    try:
        resolved = ws.config.host
    except Exception:  # noqa: BLE001 - informational only
        resolved = "(unknown host)"
    print(f"workspace: {resolved}")
    selected = {args.only: STREAMS[args.only]} if args.only else STREAMS
    print(f"checkpoint root: {VOLUME_ROOT}")
    print(f"time: {datetime.now(UTC).isoformat(timespec='seconds')}\n")

    for label, folder in selected.items():
        checkpoint = f"{VOLUME_ROOT}/{folder}"
        offset = read_offset(ws, checkpoint)
        print(f"{label:<8} {checkpoint}")
        print(f"         last committed offset: {offset}")
        if args.force:
            removed = delete(ws, checkpoint)
            print(f"         deleted {removed} file(s)")
            print("         next run starts from startingOffsets=earliest")
        print()

    if not args.force:
        print("Report only. Re-run with --force to delete, but do it *before* the")
        print("first run against the new Aiven service, not after.")
        print("\nRemember: the streams must be stopped first. A run that is still")
        print("writing will recreate the checkpoint immediately.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
