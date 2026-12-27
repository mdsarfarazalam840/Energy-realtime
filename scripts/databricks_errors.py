"""Classify Databricks Free Edition compute failures so callers can back off.

Free Edition has no availability guarantee: its fair-use quota shuts compute
down for the rest of the day (and, in extreme cases, the rest of the month),
and a workspace that goes several days without a browser sign-in can refuse to
start its SQL warehouse for scheduled callers. Both look like ordinary HTTP
errors from the REST API:

* ``404 FEATURE_DISABLED`` - "Triggering new runs for organization ... is
  currently disabled temporarily."
* ``400 BAD_REQUEST`` - "The request could not be processed by the warehouse."
* ``RESOURCE_EXHAUSTED`` - "Cannot create the resource, please try again later."

They are not credential problems (those are 401/403) and not SQL bugs. This
module recognises the temporary forms, raises one exception type for them, and
defines the exit code (75, EX_TEMPFAIL) that the scripts return so the GitHub
workflows can warn and skip instead of failing in a tight retry loop.

The scripts stay standard-library only: the same helpers are used by the
producers' job trigger (urllib) and the exporters (requests).
"""
from __future__ import annotations

# sysexits.h EX_TEMPFAIL: "temporary failure, user is invited to retry".
EXIT_DATABRICKS_UNAVAILABLE = 75

# Substrings that appear in the Free Edition quota / paused-workspace responses.
# Matching is case-insensitive against the raw response body.
_TEMPORARY_MARKERS = (
    "feature_disabled",
    "triggering new runs for organization",
    "currently disabled temporarily",
    "free daily limit",
    "resource_exhausted",
    "cannot create the resource",
    "could not be processed by the warehouse",
    "usage limit",
    "fair use",
    "free edition",
)


class DatabricksUnavailable(Exception):
    """Databricks compute is temporarily unavailable (quota or paused workspace).

    Deliberately not a subclass of RuntimeError/ExportError: the existing call
    sites catch those around individual API calls (job lookup, run polling,
    query retries) and must not swallow this signal. It has to reach ``main`` so
    the process exits with ``EXIT_DATABRICKS_UNAVAILABLE``.
    """


def is_temporary_unavailable(text: str | None) -> bool:
    """True when an error body/message is a Free Edition quota or pause block."""
    value = (text or "").lower()
    return any(marker in value for marker in _TEMPORARY_MARKERS)


def unavailable_message(detail: str | None = None) -> str:
    """Human-readable explanation for the ``::warning::``/log line."""
    base = (
        "Databricks compute is temporarily unavailable. On Free Edition this means the "
        "daily fair-use quota is exhausted or the workspace was paused after several days "
        "without a browser sign-in. The last published snapshot stays live. Wait for the "
        "quota reset, open the workspace in a browser (SQL Warehouses -> Start, or run "
        "SELECT 1 in the SQL editor), then rerun. If it persists, check "
        "https://status.databricks.com and retry the next day."
    )
    detail = (detail or "").strip()
    return f"{base} Detail: {detail[:400]}" if detail else base
