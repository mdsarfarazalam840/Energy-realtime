# Kafka on the Aiven free tier: migration and tuning

This page is the runbook for running the VoltScope Kafka pipeline on the Aiven
**free** plan after the paid service expired, plus the evidence behind every
change.

Free plan, as quoted in the Aiven portal:

| Limit | Value |
|---|---|
| Throughput | 250 KiB/s |
| Retention | up to 3 days |
| Topics | 5, each with 2 partitions |
| Schema Registry and REST proxy | included |

---

## 1. Why the pipeline broke

Two different failures were happening, and they are unrelated. Mixing them up is
why the yml changes "did not work".

### 1.1 `Failed to create new KafkaAdminClient SQLSTATE: XXKST`

Spark builds a Kafka admin client **before** it reads a single record, and every
connection problem is reported with that one sentence: dead host, wrong port,
bad password, unreadable CA file, missing topic.

The real cause here: the bootstrap host was **hardcoded in three notebooks**.

```
src/kafka_ingest.ipynb     .option("kafka.bootstrap.servers", "kafka-26289383-md-f1a0.l.aivencloud.com:26452")
src/crypto_ingest.ipynb    .option("kafka.bootstrap.servers", "kafka-26289383-md-f1a0.l.aivencloud.com:26452")
src/flights_ingest.ipynb   .option("kafka.bootstrap.servers", "kafka-26289383-md-f1a0.l.aivencloud.com:26452")
```

A new Aiven service gets a **new hostname**. The old one stops resolving when
the service expires, so all three notebooks kept dialling a host that no longer
existed, and Spark could only say "Failed to create new KafkaAdminClient".

The secret scope confirmed it. Before this change it held exactly one key:

```
$ databricks secrets list-secrets kafka-scope
Key             Last Updated Timestamp
aiven-password  1793037562861
```

There was no `kafka-bootstrap` secret, because the host lived only in the
notebook source.

### 1.2 Serverless compute "going down"

From the workspace's own run history for `energy_kafka_job` (job 913950436608512),
50 runs, **10 failures**, all in the same shape:

```
run 628430398213466  2026-11-25 11:28  INTERNAL_ERROR FAILED
run 233052549486383  2026-11-25 10:57  INTERNAL_ERROR FAILED
run 1066334189082124 2026-11-25 02:15  INTERNAL_ERROR FAILED
...
```

They are not task errors. `INTERNAL_ERROR` with no task traceback is the
serverless compute itself refusing to start. [Databricks Free Edition
limitations](https://docs.databricks.com/aws/en/getting-started/free-edition-limitations)
explains it: exceed the fair-use quota and *"your workspace's compute resources
will be shut down and unavailable for the rest of the day"*.

The quota was being spent by the cadence. The two GitHub workflows ran every
**5 minutes**:

* `crypto_to_kafka.yml` → triggered the combined job, which started **two**
  tasks (energy + crypto) = 288 triggers × 2 tasks/day.
* `live_feed.yml` → triggered the same combined job again = 288 more.

That is up to **864 serverless task starts per day** for three small feeds.

And the yml changes that were supposed to harden it were not there. The deployed
job settings were:

```
timeout_seconds: 0        performance_target: None
max_concurrent_runs: 4    environment: None
```

No timeout, no performance target, no retry, and `max_concurrent_runs: 4` on two
tasks that share **one checkpoint location** — which is exactly the setup that
produces "another instance of this query is currently running".

---

## 2. What changed

### 2.1 The Kafka read had to move to SQL

Attempting to fix the hardcoded host first produced a *new* platform error, and
that error is the reason the ingest is no longer a Python notebook:

```
[UNSUPPORTED_STREAMING_OPTIONS_PERMISSION_ENFORCED] Streaming options
kafka.sasl.password, kafka.sasl.username are not supported for data source
kafka on a shared cluster. SQLSTATE: 0A000
```

Serverless compute on Free Edition is **always** Unity Catalog shared access
mode, and there the Kafka connector refuses SASL credentials. Both forms fail:

| Form tried | Result |
|---|---|
| `kafka.sasl.username` + `kafka.sasl.password` | rejected |
| `kafka.sasl.jaas.config` with `kafkashaded...ScramLoginModule` | rejected — Databricks normalises the jaas string into those same two options before the permission check |

Unity Catalog service credentials, the documented replacement for shared
compute, only cover **AWS MSK with IAM**, **Event Hubs (Entra ID)** and **GCP
Managed Kafka**. There is no service-credential path for an Aiven SCRAM service.

What *is* supported is the SQL `read_kafka` table function, because it resolves
`secret()` **after** the permission check. Verified on this workspace against the
new Aiven service:

```sql
SELECT count(*) FROM read_kafka(
  bootstrapServers => secret('kafka-scope','kafka-bootstrap'),
  subscribe => 'energy-prices',
  `kafka.sasl.jaas.config` => concat(
     'kafkashaded.org.apache.kafka.common.security.scram.ScramLoginModule required username="avnadmin" password="',
     secret('kafka-scope','aiven-password'), '";'),
  ...
)  -- OK
```

So the three ingest notebooks were replaced by three SQL files that the jobs run
as **SQL tasks on the SQL warehouse** (`src/sql/*.sql`):

| File | Topic | Table |
|---|---|---|
| `energy_prices_ingest.sql` | `energy-prices` | `energy_prices_realtime` |
| `crypto_market_ingest.sql` | `crypto-market` | `crypto_market_realtime` |
| `flights_positions_ingest.sql` | `flights-positions` | `flights_positions` |

Side benefits: no serverless *job* compute is consumed (the warehouse does the
work), and `secret()` never puts a credential in the query plan.

Connection settings still resolve from the `kafka-scope` secret scope
(`kafka-bootstrap`, `aiven-password`), so replacing the Aiven service stays a
one-secret change.

#### Idempotency replaces the checkpoint

A batch read has no checkpoint, so each run re-reads what the 3-day retention
window still holds. Every file is a single `MERGE` keyed on the message
contract, which makes a re-read a no-op:

| Stream | Merge key |
|---|---|
| energy | `(timestamp, zone, source)` |
| crypto | `(timestamp, coin_id)` |
| flights | `(snapshot_id, icao24)` |

Two details that are required, not stylistic:

* a `row_number()` guard over each key — without it Delta fails with
  *"multiple source rows matched"* when the window contains the same key twice
  (ENTSO-E republishes day-ahead prices with unchanged timestamps);
* flights prunes to `snapshot_id >= max(snapshot_id)` in the table, which keeps
  the merge at ~3.7k rows instead of ~78k for every trigger.

### 2.2 Topics sized for the free plan (`scripts/create_kafka_topics.py`)

| Before | After |
|---|---|
| `num_partitions=1` | `num_partitions=2` (the plan gives you two) |
| no topic config | `retention.ms=259200000` (3d), `cleanup.policy=delete`, `compression.type=producer`, `min.insync.replicas=1` |
| fails on an existing topic | adopts existing topics, then verifies |
| creates blindly | refuses to create a 6th topic, reports partitions/retention/watermarks |

Three topics are used of the five allowed; the two spare slots are deliberate
headroom.

### 2.3 Producer tuning (`voltscope_kafka.py`)

| Setting | Value | Effect |
|---|---|---|
| `compression.type` | `lz4` | the free tier meters **compressed** bytes |
| `linger.ms` | 50 | 3730 messages leave in tens of requests, not 3730 |
| `batch.size` | 65536 | |
| `acks` | 1 | `rf=1` on a single broker; `acks=all` buys nothing |
| `enable.idempotence` | false | requires `acks=all`, so it is off |
| JSON | `separators=(",", ":")` | ~7% smaller than `json.dumps` default |

Measured on the real `docs/data/flights.json` snapshot (3730 aircraft) and the
real `docs/data/crypto.json` coin list (119 coins):

**Flights - the largest burst in the pipeline**

```
compact JSON   933,067 B  (911 KiB, unchanged - flights already used compact JSON)
lz4 (level 0)  164,192 B  = 17.6% of raw
zlib (reference) 98,850 B = 10.6% of raw
```

| | per snapshot | of the 250 KiB/s ceiling | per day (7 snapshots) |
|---|---|---|---|
| raw | 911 KiB | 3.6 s | 6.23 MiB |
| compact + lz4 | **160 KiB** | **0.6 s** | **1.10 MiB** |

**Crypto - the highest-frequency producer**

```
spaced  (old)  32,368 B
compact (new)  29,607 B   saved 8.5%
lz4            8,845 B    = 29.9% of compact
```

One crypto run is 28.9 KiB, so 96 runs a day is **2.71 MiB/day**.

**Energy** now also sends compact JSON and keys by `zone` instead of sending
unkeyed messages (which round-robined a single market across partitions).

### 2.4 Serverless compute reliability

Jobs split so a trigger starts only the task it needs, and every job hardened:

| Setting | Before | After | Why |
|---|---|---|---|
| jobs | 2 (energy job had 2 tasks) | 3 (one task each) | a crypto failure cannot block energy; a trigger starts 1 task, not 2 |
| `max_concurrent_runs` | 4 | 1 | two runs on one checkpoint collide |
| `queue.enabled` | default | true | a trigger during a run queues instead of failing |
| `timeout_seconds` | 0 (never) | 1800 / 1800 / 3600 | a stuck run cannot hold quota until the reset |
| `performance_target` | none | `STANDARD` | cheapest serverless start |
| task `max_retries` | none | 2 @ 30s | a 30 s start-up failure retries the task without a new job run |

Cadence, the actual quota fix:

| Workflow | Before | After |
|---|---|---|
| `crypto_to_kafka.yml` | every 5 min, 2 tasks | every **15 min**, 1 task |
| `live_feed.yml` | every 5 min, 2 tasks | every 5 min, **1 task**, skipped if a run is active |
| `dual_to_kafka.yml` | every 30 min | every 30 min, skipped if a run is active |

Serverless task starts per day drop from up to **864** to about **336**, and no
trigger starts a task it does not need.

`scripts/trigger_databricks_job.py` replaces the four copies of `curl | jq`:

* normalises `DATABRICKS_HOST` (a secret containing `https://` used to produce
  `https://https://...`, which looks exactly like "compute is down")
* resolves the job id **by name**, so a re-deploy cannot leave a workflow
  pointing at a dead id
* `--skip-if-running` refuses to stack a run on an active one
* `--wait` turns a broken ingest into a red workflow instead of a silent pass

### 2.5 Checkpoints, tests and trigger resolution

* `scripts/reset_kafka_checkpoints.py` is now **cleanup only**. The SQL ingest has
  no Stream checkpoint, but the retired Python streams left three behind
  (`6040 / 9577 / 203820`); the script reports and clears them so a future
  streaming experiment cannot inherit stale offsets. An explicit `--profile`
  (default `DEFAULT`) is required because this machine has a second, expired
  `DEV` profile for the same host.
* `tests/conftest.py` no longer starts a serverless Spark session at
  `pytest_configure`. Unit tests run in ~8 s with no cluster and no quota.
* `scripts/trigger_databricks_job.py` prefers the **production** job when a
  workspace holds both `energy_kafka_job` and `[dev user] energy_kafka_job`.
  Before that, a dev copy was picked and stale code ran against live tables —
  which is exactly how the shared-access-mode error reappeared after the rewrite.

---

## 3. One-time migration steps

Run these once, after creating the new free-tier Aiven service.

### 3.1 Point Databricks at the new service

```bash
# 1. Bootstrap host: Aiven console -> your service -> Overview -> "Service URI"
#    host part only, e.g. kafka-XXXXX-USER.l.aivencloud.com:26452
databricks secrets put-secret kafka-scope kafka-bootstrap
# (paste host:port, then Ctrl-D)

# 2. The password from the same page ("Access" tab -> avnadmin)
databricks secrets put-secret kafka-scope aiven-password

# 3. The CA bundle
curl -sS https://letsencrypt.org/certs/isrgrootx1.pem > aiven_ca.pem
databricks fs cp aiven_ca.pem dbfs:/Volumes/workspace/default/energy_realtime/aiven_ca.pem --overwrite
```

Also update the GitHub Actions secrets `KAFKA_BOOTSTRAP`, `KAFKA_PASSWORD`,
`KAFKA_CA_PEM` to the same values, and the repository variable
`FLIGHTS_TRIGGER_DATABRICKS` (optional).

### 3.2 Create the topics

```bash
export KAFKA_BOOTSTRAP=... KAFKA_PASSWORD=... KAFKA_CA_LOCATION=aiven_ca.pem
python scripts/create_kafka_topics.py
```

Expected output ends with:

```
all topics present and shaped for the free tier.
```

### 3.3 Prove the connection before running a job

```bash
python scripts/preflight_kafka.py
```

This tests DNS, TCP, TLS, SASL, the topics and the byte budget **separately**, so
the next failure names its own layer instead of `SQLSTATE XXKST`.

### 3.4 Clear the retired streaming checkpoints (cleanup)

The SQL ingest has no checkpoint. This only removes leftovers from the old
Python streams, so nothing can inherit offsets from the previous service.

```bash
python scripts/reset_kafka_checkpoints.py          # report first
python scripts/reset_kafka_checkpoints.py --force  # then clear
```

### 3.5 Deploy and run

```bash
databricks bundle validate --target prod
databricks bundle deploy --target prod
databricks bundle run energy_kafka_job --target prod
```

---

## 4. Daily checks

```bash
python scripts/preflight_kafka.py                    # every layer still green?
python scripts/create_kafka_topics.py --verify-only   # topics and retention
python scripts/trigger_databricks_job.py --job-name energy_kafka_job --profile DEFAULT --wait --print-output
```

A healthy run ends `TERMINATED/SUCCESS` on the SQL task, and the row count in
`energy_prices_realtime` grows:

```sql
SELECT count(*), max(timestamp) FROM workspace.default.energy_prices_realtime;
```

---

### End-to-end verification log

Live checks with dates, run ids and row counts: [`docs/kafka-pipeline-verification.md`](kafka-pipeline-verification.md).

## 5. Proof of the changes

See [`docs/kafka-free-tier-proof.md`](kafka-free-tier-proof.md) for the captured
outputs: the failing runs before, the fail-fast error after, bundle validation,
the job settings actually deployed, and the measured throughput numbers.
