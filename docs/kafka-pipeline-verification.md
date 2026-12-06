# Kafka pipeline verification log

A running record of end-to-end checks: what was triggered, what the numbers were,
and what was still broken. Append a new dated section for each check.

Related: [free-tier runbook](kafka-free-tier.md) · [fix proof log](kafka-free-tier-proof.md)

## Status at a glance

| | |
|---|---|
| Last checked | 2026-11-27 06:30-06:45 UTC |
| Producer -> Kafka | working (52 / 106 / 3729 messages) |
| Kafka -> Delta | working (+52 / +106 / +3729 rows, no dupes) |
| CI -> Databricks trigger | **broken**: `403 Invalid access token` |
| Open items | **2 blockers (P0, P1)** + 1 cleanup (P2) |
| Next action | commit the working tree, then rotate `DATABRICKS_TOKEN` |

> The fixes exist **only in the local working tree**. `origin/main` still deploys
the broken notebook jobs - see P0 before anything else.

---

## Outstanding work (as of 2026-11-27)

Nothing below is done. Ordered by what breaks first.

### P0 — `origin/main` is still the broken pipeline

**This is the biggest risk, not a formality.** Every fix lives in the local
working tree only. `origin/main` still contains the three Python notebooks that
cannot work on shared compute, `src/kafka_config.py` does not exist there, and
`resources/energy_job.yml` on the remote still deploys the **notebook** task:

```bash
$ git show origin/main:resources/energy_job.yml
      tasks:
      - task_key: kafka_streaming
        notebook_task:
          notebook_path: ../src/kafka_ingest.ipynb
```

```bash
$ git ls-tree -r origin/main --name-only | grep _ingest
src/crypto_ingest.ipynb
src/flights_ingest.ipynb
src/kafka_ingest.ipynb
```

So `databricks bundle deploy` from any clean checkout — a fresh clone, another
machine, or CI — **recreates the broken jobs**. The deployed workspace is correct
only because it was deployed from this working tree.

```bash
git add -A
git status --short          # review: 25 files, see the list at the end
git commit -m "fix(kafka): SQL ingest for shared compute, free-tier tuning, verification docs"
git push origin main
```

### P1 — `DATABRICKS_TOKEN` is invalid (403)

Every workflow trigger step fails with `403 Invalid access token`, so no CI run
can start an ingest. Nothing else can be verified until this is fixed.

```bash
# Databricks -> Settings -> Developer -> Access tokens -> Generate new token
gh secret set DATABRICKS_TOKEN --repo mdsarfarazalam840/Energy-realtime
```

### P2 — stale repository variables point at deleted jobs

```
DATABRICKS_JOB_ID          = 913950436608512   (deleted)
FLIGHTS_DATABRICKS_JOB_ID  = 660717461995502   (deleted)
```

The new workflows resolve jobs by name and no longer read these, but they remain
a trap for the next person.

```bash
gh variable delete DATABRICKS_JOB_ID --repo mdsarfarazalam840/Energy-realtime
gh variable delete FLIGHTS_DATABRICKS_JOB_ID --repo mdsarfarazalam840/Energy-realtime
```

### P3 — still unverified

| Hop | Status |
|---|---|
| Producer → Kafka (all 3) | ✅ verified 2026-11-27 |
| Kafka → Delta (all 3) | ✅ verified by hand |
| Ingest idempotency | ✅ verified (6087 → 6087) |
| **CI → Databricks trigger** | ❌ blocked by P1 |
| **Cron runs** (as opposed to `workflow_dispatch`) | ❌ not observed |
| `live_feed.yml` 5-minute lane | ❌ not run since the rewrite |

### P4 — hygiene, in priority order

1. **Producer runtime.** The energy producer took ~18 minutes because
   `ENTSOE_ZONES` is unset and the default is 48 zones. Set the variable to the
   zones you actually chart, and add `timeout-minutes` to `dual_to_kafka.yml`
   (it has none, so a hung fetch can run for hours).
2. **Local tooling dependencies.** `scripts/preflight_kafka.py`,
   `scripts/create_kafka_topics.py`, `scripts/reset_kafka_checkpoints.py` and the
   producers need `confluent-kafka`, and the Databricks scripts need
   `databricks-sdk`. Both were installed ad hoc into `.venv`; neither is in
   `pyproject.toml`. Add them so a clean environment works:
   ```toml
   dev = ["pytest", "ruff", "databricks-dlt", "databricks-connect>=16.4,<16.5",
          "ipykernel", "confluent-kafka>=2.4", "databricks-sdk", "lz4"]
   ```
3. **Retired checkpoints.** `/Volumes/.../energy_realtime/checkpoints{,-crypto,-flights}`
   are leftovers from the old streams and are no longer read. Clear them with
   `python scripts/reset_kafka_checkpoints.py --force` when convenient.
4. **`artifacts/reports/kafka-free-tier-proof.html` is out of date.** That
   dashboard still describes the notebook architecture. The markdown docs are
   authoritative; regenerate or delete the artifact.
5. **`ENTSOE_API_KEY` and ENTSO-E quota.** 46 of the 52 energy rows came from
   ENTSO-E; confirm the key's rate limit is comfortable with the zone count you
   settle on.

### Complete list of uncommitted files

```text
 M .github/workflows/crypto_to_kafka.yml      M producer_dual.py
 M .github/workflows/dual_to_kafka.yml        M producer_flights.py
 M .github/workflows/flights_to_kafka.yml     M resources/energy_job.yml
 M .github/workflows/live_feed.yml            M resources/flights_job.yml
 M README.md                                  M scripts/create_kafka_topics.py
 M databricks.yml                             M tests/conftest.py
 M producer_crypto.py                         M tests/sample_taxis_test.py
 D src/crypto_ingest.ipynb                    ? resources/crypto_job.yml
 D src/flights_ingest.ipynb                   ? scripts/preflight_kafka.py
 D src/kafka_ingest.ipynb                     ? scripts/reset_kafka_checkpoints.py
 ? docs/kafka-free-tier.md                    ? scripts/trigger_databricks_job.py
 ? docs/kafka-free-tier-proof.md              ? src/sql/
 ? docs/kafka-pipeline-verification.md        ? tests/test_ingest_sql.py
 ? voltscope_kafka.py                         ? tests/test_kafka_topic_plan.py
                                              ? tests/test_voltscope_kafka.py
```

Not mine, already dirty before this work, leave out of the commit:
`docs/diagrams/dataflow.html`, `docs/index.html`, `workers/live/src/index.js`,
`workers/workers.md`.

---

## 2026-11-27 06:30–06:45 UTC — first check after the new Aiven service

**Context.** New free-tier Aiven service created, the three topics recreated, the
Databricks secrets (`kafka-bootstrap`, `aiven-password`) set, the CA bundle
uploaded, and the GitHub producer secrets updated at 06:10 UTC. Kafka ingest was
rewritten from Python notebook streaming to SQL tasks (`read_kafka` + `MERGE`)
because shared (serverless) compute rejects Python SASL credentials.

### Verdict

| Hop | Result |
|---|---|
| GitHub Actions producer → new Aiven Kafka | ✅ working for all three feeds |
| Aiven Kafka → Databricks Delta | ✅ working, exact counts, no duplicates |
| GitHub Actions → Databricks job trigger | ❌ HTTP 403, invalid `DATABRICKS_TOKEN` |

The ingest numbers below were produced by running the Databricks jobs **from a
workstation** (`scripts/trigger_databricks_job.py`), because the workflow trigger
step could not authenticate. That is the one hop not yet proven from CI.

### 1. Producers

| Workflow | Run | Producer output |
|---|---|---|
| Energy Market Data to Kafka | [45950407065](https://github.com/mdsarfarazalam840/Energy-realtime/actions/runs/45950407065) | 52 messages → `energy-prices` |
| Crypto Market Data to Kafka | [45952577158](https://github.com/mdsarfarazalam840/Energy-realtime/actions/runs/45952577158) | `Produced 106 crypto message(s) to crypto-market.` |
| Flights Data to Kafka | [45952698051](https://github.com/mdsarfarazalam840/Energy-realtime/actions/runs/45952698051) | `Produced 3729 flight message(s) to flights-positions.` |

Notes:

* The energy run spent ~18 minutes in the producer step. Nothing limits it: the
  default is **48 ENTSO-E zones** with a 48h lookback, and `dual_to_kafka.yml`
  has no `timeout-minutes`. Setting the `ENTSOE_ZONES` repository variable to the
  zones you actually need is the cheapest fix.
* All three producer steps succeeded on the **new** service, which confirms
  `KAFKA_BOOTSTRAP`, `KAFKA_PASSWORD` and `KAFKA_CA_PEM` are correct.

### 2. Kafka → Delta

| Table | Before | After | Delta | Newest row |
|---|---|---|---|---|
| `energy_prices_realtime` | 6035 | **6087** | **+52** | 2026-11-27T06:30:00 |
| `crypto_market_realtime` | 9577 | **9683** | **+106** | 2026-11-27T06:33:11 |
| `flights_positions` | 203820 | **207549** | **+3729** | 2026-11-27 06:40:43 |

The delta equals the message count exactly for all three, so the `MERGE` keys
neither duplicated nor dropped anything.

Energy by source (all rows added today): `entsoe 46`, `aemo 5`, `elecz 1` = 52.

Databricks job runs used:

```
energy_kafka_job   (716897603616518)  run 90644425479485   TERMINATED/SUCCESS
crypto_kafka_job   (561415129253500)  run 46571560954569   TERMINATED/SUCCESS
flights_kafka_job  (395747341277905)  run 456054740658046  TERMINATED/SUCCESS
```

**Idempotency, verified.** The energy ingest was then run a second time over the
same 3-day window (run `340528333103932`, TERMINATED/SUCCESS):

```
after re-running the same ingest twice: rows=6087  newest=2026-11-27T06:30:00
```

6087 stayed 6087. A batch read has no checkpoint, so this is the property that
keeps repeated runs safe - the `MERGE` key `(timestamp, zone, source)` absorbs
the re-read.

### 3. What was still broken

#### 3.1 `DATABRICKS_TOKEN` is invalid

Every trigger step returned:

```
curl: (22) The requested URL returned error: 403
{"error_code":403,"message":"Invalid access token. [ReqId: ...]"}
```

Fix:

```bash
# Databricks -> Settings -> Developer -> Access tokens -> Generate new token
gh secret set DATABRICKS_TOKEN --repo mdsarfarazalam840/Energy-realtime
```

#### 3.2 The workflows were still the old code

The four workflow files and `scripts/trigger_databricks_job.py` were left
**local, uncommitted** at the user's request. Consequences observed live:

* `dual_to_kafka.yml` reported the run as **success** while its trigger hit 403 —
  `curl` without `--fail` swallows the error (a false green).
* `crypto_to_kafka.yml` and `flights_to_kafka.yml` used `--fail`, so the same 403
  turned them red.
* The trigger used a hardcoded job id, so a re-deploy silently breaks it.

#### 3.3 Stale repository variables

```
DATABRICKS_JOB_ID          = 913950436608512   <- deleted job
FLIGHTS_DATABRICKS_JOB_ID  = 660717461995502   <- deleted job
```

The updated workflows no longer read either one (they resolve the job by name),
but leaving them set is a trap for the next person. Delete with:

```bash
gh variable delete DATABRICKS_JOB_ID --repo mdsarfarazalam840/Energy-realtime
gh variable delete FLIGHTS_DATABRICKS_JOB_ID --repo mdsarfarazalam840/Energy-realtime
```

### 4. Bug found and fixed during this check

`live_feed.yml` and `flights_to_kafka.yml` were passing those stale ids as
`--job-id`, which **overrides** the by-name lookup in
`scripts/trigger_databricks_job.py`. Both would have failed on the first run
after the push. The override was removed; job resolution is now purely by name.

### 5. Not yet verified

* CI triggering the ingest (blocked by 3.1).
* The scheduled cron paths, as opposed to `workflow_dispatch`.

---

## How to re-run this check

### Count messages currently in Kafka

```sql
SELECT 'energy-prices' AS topic, count(*) FROM read_kafka(
  bootstrapServers => secret('kafka-scope','kafka-bootstrap'),
  subscribe => 'energy-prices',
  `kafka.security.protocol` => 'SASL_SSL',
  `kafka.sasl.mechanism` => 'SCRAM-SHA-256',
  `kafka.sasl.jaas.config` => concat(
     'kafkashaded.org.apache.kafka.common.security.scram.ScramLoginModule required username="avnadmin" password="',
     secret('kafka-scope','aiven-password'), '";'),
  `kafka.ssl.truststore.location` => '/Volumes/workspace/default/energy_realtime/aiven_ca.pem',
  `kafka.ssl.truststore.type` => 'PEM'
);
```

### Compare against the tables

```sql
SELECT 'energy' AS t, count(*), max(timestamp) FROM workspace.default.energy_prices_realtime
UNION ALL SELECT 'crypto', count(*), max(timestamp) FROM workspace.default.crypto_market_realtime
UNION ALL SELECT 'flights', count(*), CAST(max(snapshot_id) AS STRING) FROM workspace.default.flights_positions;
```

### Trigger a producer and an ingest by hand

```bash
gh workflow run "Energy Market Data to Kafka" --ref main
python scripts/trigger_databricks_job.py --job-name energy_kafka_job \
    --profile DEFAULT --wait --print-output
```

### Local connection check (no Databricks quota)

```bash
export KAFKA_BOOTSTRAP=<host>:26452 KAFKA_PASSWORD=... KAFKA_CA_LOCATION=aiven_ca.pem
python scripts/preflight_kafka.py
```

### Green run checklist

- [ ] Producer step logs `Produced N message(s) to <topic>`
- [ ] Trigger step logs `job <name> -> id <id>` and `started run <id>` (no 403)
- [ ] Run ends `TERMINATED/SUCCESS` with `--print-output` showing no error
- [ ] Table row count grows by N, and `max(timestamp)` moves forward
- [ ] Running the ingest twice does not change the count (MERGE is idempotent)
