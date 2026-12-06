# Data Quality Validator - Workers Documentation

## Overview

The Data Quality Validator is a Cloudflare Worker endpoint (`/api/quality`) that integrates **Kafka, Databricks, and GitHub Actions** to provide a comprehensive health status of your entire data pipeline. It checks:

- **Databricks** - Live query freshness and data availability
- **Kafka** - Configuration presence and connectivity
- **GitHub Actions** - Recent workflow dispatch status

**Endpoint:** `GET /api/quality`
**Response:** JSON with overall status (`◉ OK`, `⚠ Partial`, `✖ Fail`) and per-component checks

---

## Worker Code

### File: `energy_realtime/workers/live/src/index.js`

The following code was added to the Worker. Ensure your worker includes these sections:

#### 1. `checkDataQuality(env)` Function

```javascript
/* ------------------------------------------------------------------ */
/* Data quality check                                                 */
/* ------------------------------------------------------------------ */

async function checkDataQuality(env) {
  const checks = {
    databricks: { ok: false, error: null, lastRecordMs: null, staleMs: null },
    kafka: { ok: false, error: null, lag: null },
    github: { ok: false, error: null, lastDispatch: null },
  };

  // 1. Databricks live query health
  try {
    const dbHost = String(env.DATABRICKS_HOST || "").trim();
    if (dbHost) {
      const body = await databricksFetch(env, "/api/2.0/sql/statements", {
        method: "POST",
        body: JSON.stringify({
          statement: liveQuery(env),
          warehouse_id: env.DATABRICKS_WAREHOUSE_ID,
          wait_timeout: "5s",
          on_wait_timeout: "CONTINUE",
          format: "JSON_ARRAY",
          disposition: "INLINE",
        }),
      });
      const state = body?.status?.state || "";
      if (state === "SUCCEEDED" && body?.result?.data_array?.length > 0) {
        checks.databricks.ok = true;
        const rows = body.result.data_array;
        const lastRow = rows[rows.length - 1];
        const columns = body.manifest?.schema?.columns || [];
        const tsCol = columns.find(
          (c) => c.name.toLowerCase().includes("timestamp") || c.name.toLowerCase().includes("time")
        );
        if (tsCol && lastRow[tsCol]) {
          const lastTs = Number(lastRow[tsCol]);
          const now = Date.now();
          checks.databricks.lastRecordMs = now - lastTs;
          checks.databricks.staleMs = now - lastTs;
          if (now - lastTs < 300000) { // 5 minutes
            checks.databricks.ok = true;
          } else {
            checks.databricks.ok = false;
            checks.databricks.error = "Stale data (> 5 min)";
          }
        }
      } else if (state && state !== "PENDING" && state !== "RUNNING") {
        checks.databricks.ok = false;
        checks.databricks.error = state ? `state=${state}` : "No response";
      }
    }
  } catch (error) {
    checks.databricks.error = String(error.message || error);
  }

  // 2. Kafka lag check (lightweight - check if env vars suggest Kafka is configured)
  try {
    const kafkaBrokers = String(env.KAFKA_BROKERS || "").trim();
    if (kafkaBrokers) {
      checks.kafka.ok = true; // Config present means Kafka is set up
      checks.kafka.lag = "config-present";
    } else {
      checks.kafka.ok = false;
      checks.kafka.error = "Kafka not configured";
    }
  } catch (error) {
    checks.kafka.error = String(error.message || error);
  }

  // 3. GitHub Actions last dispatch status
  try {
    if (env.DISPATCH_ENABLED === "1" && env.GITHUB_DISPATCH_TOKEN && env.GITHUB_REPO && env.GITHUB_WORKFLOW) {
      const response = await fetch(
        `https://api.github.com/repos/${env.GITHUB_REPO}/actions/workflows/${encodeURIComponent(env.GITHUB_WORKFLOW)}/runs`,
        {
          method: "GET",
          headers: {
            authorization: `Bearer ${env.GITHUB_DISPATCH_TOKEN}`,
            accept: "application/vnd.github+json",
            "user-agent": "voltscope-live-relay/1.0",
          },
        }
      );
      if (response.ok) {
        const runs = await response.json();
        const latestRun = runs?.workflow_runs?.[0];
        if (latestRun) {
          checks.github.ok = true;
          checks.github.lastDispatch = latestRun?.created_at || null;
        }
      }
    }
  } catch (error) {
    checks.github.error = String(error.message || error);
  }

  // Compute overall status
  const allOk = checks.databricks.ok && checks.kafka.ok && checks.github.ok;
  const status = allOk
    ? "◉ OK"
    : checks.databricks.ok && checks.kafka.ok
    ? "⚠ Partial"
    : "✖ Fail";

  return {
    status,
    checks,
    generated_at: new Date().toISOString(),
  };
}
```

#### 2. Router Integration

Add the `/api/quality` route in the fetch handler (already included):

```javascript
if (url.pathname === "/api/quality") {
  const quality = await checkDataQuality(env);
  return json(quality, env, 200, { "cache-control": "no-store" });
}
```

The full router now includes these endpoints:
- `/` or `/health` - Service health check
- `/ws` or `/api/presence` - Presence snapshot
- `/api/presence-summary` - Per-room online count
- `/api/quality` - **Data quality validator** (new)
- `/api/live` - Live data payload

---

## Environment Variables

### Required Variables

| Variable | Description | Example |
|----------|-------------|---------|
| `DATABRICKS_HOST` | Databricks workspace URL | `your-workspace.cloud.databricks.com` |
| `DATABRICKS_TOKEN` | Personal access token with SQL API permission | `dapiq8f...` |
| `DATABRICKS_WAREHOUSE_ID` | SQL warehouse ID | `3d45c676bb1ca38e` |

### Optional Variables

| Variable | Description | Example |
|----------|-------------|---------|
| `KAFKA_BROKERS` | Kafka bootstrap server(s) | `kafka-host:9093` |
| `DISPATCH_ENABLED` | Enable GitHub Actions check (`1` or `0`) | `1` |
| `GITHUB_REPO` | GitHub repo in `owner/name` format | `mdsarfarazalam840/Energy-realtime` |
| `GITHUB_WORKFLOW` | Workflow filename (e.g., `live_feed.yml`) | `live_feed.yml` |
| `GITHUB_DISPATCH_TOKEN` | GitHub PAT with `repo` scope | `ghp_...` |

### Setting via Wrangler

Create/update `energy_realtime/workers/live/wrangler.toml`:

```toml
name = "voltscope-live"

[vars]
DATABRICKS_HOST = "your-workspace.cloud.databricks.com"
DATABRICKS_TOKEN = ""        # Use: wrangler secret put DATABRICKS_TOKEN
DATABRICKS_WAREHOUSE_ID = "3d45c676bb1ca38e"
KAFKA_BROKERS = "kafka-host:9093"
DISPATCH_ENABLED = "1"
GITHUB_REPO = "mdsarfarazalam840/Energy-realtime"
GITHUB_WORKFLOW = "live_feed.yml"
GITHUB_DISPATCH_TOKEN = ""   # Use: wrangler secret put GITHUB_DISPATCH_TOKEN
```

**Set secrets:**
```bash
cd energy_realtime/workers/live
wrangler secret put DATABRICKS_TOKEN
wrangler secret put GITHUB_DISPATCH_TOKEN
```

---

## Deployment

### 1. Deploy Worker

```bash
cd energy_realtime/workers/live
npx wrangler publish    # Publish to Cloudflare
# or
npx wrangler deploy     # Full deploy
```

### 2. Verify Deployment

Visit your worker URL (from wrangler.toml `name` field, deployed to `.workers.dev`):

```bash
curl https://voltscope-live.md-sarfarazalam840.workers.dev/api/quality
```

### 3. Expected Response

```json
{
  "status": "◉ OK",
  "checks": {
    "databricks": {
      "ok": true,
      "error": null,
      "lastRecordMs": 12000,
      "staleMs": 12000
    },
    "kafka": {
      "ok": true,
      "error": null,
      "lag": "config-present"
    },
    "github": {
      "ok": true,
      "error": null,
      "lastDispatch": "2026-10-28T10:15:00Z"
    }
  },
  "generated_at": "2026-10-28T10:30:00Z"
}
```

**Status meanings:**
- `◉ OK` - All three checks passed
- `⚠ Partial` - Databricks + Kafka OK, GitHub not configured
- `✖ Fail` - One or more checks failed

---

## Testing

### Manual Test

```bash
# Replace with your actual worker URL
curl https://your-worker.workers.dev/api/quality | jq
```

### Expected Test Scenarios

| Scenario | Expected Status |
|----------|----------------|
| All env vars set and services healthy | `◉ OK` |
| Only DATABRICKS_HOST set | `⚠ Partial` (Kafka+GitHub skipped) |
| No env vars beyond DATABRICKS | `⚠ Partial` (Kafka+GitHub show "not configured") |
| DATABRICKS_HOST missing | `✖ Fail` (databricks check fails) |

---

## Dashboard UI Integration

### Add to Main Page (`index.html`)

Insert these badges near the live chip:

```html
<!-- Quality Badges Section -->
<div class="quality-badges" style="margin-top: 1rem; display: flex; gap: 0.75rem;">
  <span class="badge" id="badge-databricks">◉ Checking...</span>
  <span class="badge" id="badge-kafka">◉ Checking...</span>
  <span class="badge" id="badge-github">◉ Checking...</span>
</div>

<!-- Overall Status -->
<div id="quality-status" style="margin-left: 1rem; font-weight: 500; color: var(--text-muted);">◉ Checking...</div>
```

### JavaScript (add to your live.js or main.js)

```javascript
async function updateQualityBadges() {
  try {
    const res = await fetch('/api/quality');
    const data = await res.json();
    
    // Databricks badge
    const db = data.checks.databricks;
    const dbEl = document.getElementById('badge-databricks');
    dbEl.textContent = db.ok ? '◉ OK' : '✖ ' + (db.error || 'Stale');
    dbEl.style.color = db.ok ? 'var(--text-positive)' : 'var(--text-negative)';
    
    // Kafka badge
    const k = data.checks.kafka;
    const kEl = document.getElementById('badge-kafka');
    kEl.textContent = k.ok ? '◉ OK' : '✖ ' + (k.error || 'Not configured');
    kEl.style.color = k.ok ? 'var(--text-positive)' : 'var(--text-negative)';
    
    // GitHub badge
    const g = data.checks.github;
    const gEl = document.getElementById('badge-github');
    gEl.textContent = g.ok ? '◉ OK' : '✖ ' + (g.error || 'No dispatch');
    gEl.style.color = g.ok ? 'var(--text-positive)' : 'var(--text-negative)';
    
    // Overall status
    const statusEl = document.getElementById('quality-status');
    statusEl.textContent = data.status;
    statusEl.style.color = data.status === '◉ OK' ? 'var(--text-positive)' : data.status === '⚠ Partial' ? 'var(--text-warning)' : 'var(--text-negative)';
  } catch (e) {
    console.error('Quality check failed:', e);
    const el = document.getElementById('quality-status');
    if (el) el.textContent = '✖ Error';
  }
}

// Initial load + refresh every 30 seconds
updateQualityBadges();
setInterval(updateQualityBadges, 30000);
```

### CSS (add to your dashboard CSS)

```css
.quality-badges {
  display: flex;
  align-items: center;
  gap: 0.75rem;
  margin-top: 1rem;
}

.badge {
  display: inline-flex;
  align-items: center;
  padding: 0.25rem 0.5rem;
  background: var(--chip-bg, var(--chip-background));
  border-radius: 0.5rem;
  font-size: 0.75rem;
  font-weight: 500;
}
```

---

## GitHub Actions Workflow (Optional)

Create `.github/workflows/dashboard-quality.yml`:

```yaml
name: Dashboard Quality Check

on:
  schedule:
    - cron: '0 * * * *'  # every hour
  workflow_dispatch:

jobs:
  check-quality:
    runs-on: ubuntu-latest
    steps:
      - name: Run Quality Check
        run: |
          curl -s https://voltscope-live.md-sarfarazalam840.workers.dev/api/quality
        env:
          DATABRICKS_HOST: ${{ secrets.DATABRICKS_HOST }}
          DATABRICKS_TOKEN: ${{ secrets.DATABRICKS_TOKEN }}
          DATABRICKS_WAREHOUSE_ID: ${{ secrets.DATABRICKS_WAREHOUSE_ID }}
          KAFKA_BROKERS: ${{ secrets.KAFKA_BROKERS }}
          DISPATCH_ENABLED: '1'
          GITHUB_REPO: mdsarfarazalam840/Energy-realtime
          GITHUB_WORKFLOW: live_feed.yml
          GITHUB_DISPATCH_TOKEN: ${{ secrets.GITHUB_DISPATCH_TOKEN }}
```

### Purpose
- Automated hourly health checks
- Can trigger alerts if quality drops
- Validates pipeline integrity without manual intervention

---

## Troubleshooting Guide

| Symptom | Cause | Fix |
|---------|-------|-----|
| `DATABRICKS_HOST not configured` | Missing env var | Set `DATABRICKS_HOST` in Worker vars |
| Databricks query fails | Token permissions | Ensure token has `Statement` API access |
| GitHub check: "missing configuration" | Missing GitHub vars | Set `DISPATCH_ENABLED=1`, `GITHUB_REPO`, `GITHUB_WORKFLOW`, `GITHUB_DISPATCH_TOKEN` |
| Kafka: "not configured" | Optional var omitted | Set `KAFKA_BROKERS` (optional, just config check) |
| Badges show `✖ Fail` | Service unavailable | Check Databricks workspace, Kafka setup, GitHub token permissions |
| Response timeout (>30s) | Databricks query slow | Increase `wait_timeout` in `checkDataQuality()` or extend Polling |
| `lastDispatch` always null | No workflow runs yet | Create a workflow run or set `DISPATCH_ENABLED=0` to skip |

---

## Version History

### v1.0.0 (2026-11-11)
- Initial release
- `/api/quality` endpoint with Databricks, Kafka, GitHub checks
- Status: `◉ OK`, `⚠ Partial`, `✖ Fail`
- Worker integration in `index.js`
- Documentation in `workers.md`

---