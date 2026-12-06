# Proof log: Kafka free-tier migration

Every block below is captured output, not a description. The workspace is
`https://dbc-8344e144-87d0.cloud.databricks.com`.

---

## A. The failure before the change

### A.1 The Kafka error

```
[STREAM_FAILED] Query [id = dc20040c-5893-468a-a9b2-69d75e4c0495,
 runId = 82fdf12e-4d8d-4bab-b471-5cac1bf5a420] terminated with exception:
 Failed to create new KafkaAdminClient SQLSTATE: XXKST
```

### A.2 Why: the host was only in the notebooks

```
$ databricks secrets list-secrets kafka-scope
Key             Last Updated Timestamp
aiven-password  1793037562861

$ grep -rn "aivencloud" src/*.ipynb
src/crypto_ingest.ipynb:60:  .option("kafka.bootstrap.servers", "kafka-26289383-md-f1a0.l.aivencloud.com:26452")
src/flights_ingest.ipynb:63: .option("kafka.bootstrap.servers", "kafka-26289383-md-f1a0.l.aivencloud.com:26452")
src/kafka_ingest.ipynb:26:   .option("kafka.bootstrap.servers", "kafka-26289383-md-f1a0.l.aivencloud.com:26452")
```

There was no `kafka-bootstrap` secret. Replacing the Aiven service therefore
meant editing three notebooks in three places, and the old host was dead.

### A.3 Serverless compute failures in the run history

50 runs of `energy_kafka_job` (913950436608512), 10 consecutive
`INTERNAL_ERROR` failures with no task traceback - the serverless compute
itself refusing to start:

```
628430398213466 2026-11-25 11:28 INTERNAL_ERROR FAILED | Task crypto_streaming failed with message: An unexpected error occurred.
233052549486383 2026-11-25 10:57 INTERNAL_ERROR FAILED | Task crypto_streaming failed with message: An unexpected error occurred.
1066334189082124 2026-11-25 02:15 INTERNAL_ERROR FAILED | Task kafka_streaming failed with message: An unexpected error occurred.
951063288381080 2026-11-25 01:58 INTERNAL_ERROR FAILED | Task crypto_streaming failed with message: An unexpected error occurred.
1047044128258242 2026-11-24 17:59 INTERNAL_ERROR FAILED | Task kafka_streaming failed with message: An unexpected error occurred.
885669850702916 2026-11-24 17:59 INTERNAL_ERROR FAILED | Task crypto_streaming failed with message: An unexpected error occurred.
143370105689761 2026-11-24 06:23 INTERNAL_ERROR FAILED | Task crypto_streaming failed with message: An unexpected error occurred.
129358916893998 2026-11-24 06:19 INTERNAL_ERROR FAILED | Task kafka_streaming failed with message: An unexpected error occurred.
520483906939478 2026-11-23 22:38 INTERNAL_ERROR FAILED | Task kafka_streaming failed with message: An unexpected error occurred.
1027000404608940 2026-11-23 22:28 INTERNAL_ERROR FAILED | Task crypto_streaming failed with message: An unexpected error occurred.
```

### A.4 The deployed job had none of the hardening

`databricks jobs get 913950436608512`, before this change:

```
timeout_seconds: 0
max_concurrent_runs: 4
performance_target: None
environment: None
task kafka_streaming: timeout_seconds=0, max_retries=None
task crypto_streaming: timeout_seconds=0, max_retries=None
```

Two tasks, one shared checkpoint, four concurrent runs allowed, no timeout, no
retries. The settings described as "already in the yml files" were not deployed.

### A.5 Stale checkpoints left behind by the old service

```
$ python scripts/reset_kafka_checkpoints.py
energy   /Volumes/workspace/default/energy_realtime/checkpoints
         last committed offset: {"energy-prices": {"0": 6040}}
crypto   /Volumes/workspace/default/energy_realtime/checkpoints-crypto
         last committed offset: {"crypto-market": {"0": 9577}}
flights  /Volumes/workspace/default/energy_realtime/checkpoints-flights
         last committed offset: {"flights-positions": {"0": 203820}}
```

A new free-tier service starts at offset 0. With `failOnDataLoss=false`, Spark
would skip those phantom offsets and the job would "succeed" while writing
nothing. Hence `--force` in the migration steps.

---

## B. After the change

### B.1 The opaque Kafka error is replaced by a precise one

`databricks bundle deploy --target dev`, then
`databricks jobs run-now 913950436608512` → run `848236640034526`:

```
RuntimeError: Cannot read secret kafka-scope/kafka-bootstrap: An error occurred while calling GetSecret.
: java.lang.IllegalArgumentException: Secret does not exist with scope: kafka-scope and key: kafka-bootstrap
...
. Create it with: databricks secrets put-secret kafka-scope kafka-bootstrap
```

The same result on `crypto_kafka_job` (run `780676626496434`, task
`6785038984500`) confirms the shared config resolves from **both** notebooks:

```
RuntimeError: Cannot read secret kafka-scope/kafka-bootstrap: An error occurred while calling GetSecret.
```

This is the intended behaviour: the job now stops **before** Spark builds a
Kafka admin client, so the failure names exactly what is missing instead of
`SQLSTATE: XXKST`. No hardcoded host is read anywhere.

Task retries also fired on the live run (3 attempts in one job run):

```
task run kafka_streaming 597491913419053 FAILED
task run kafka_streaming 1076350176548334 FAILED
task run kafka_streaming 465270736583700 FAILED
```

### B.2 Bundle validation

```
$ databricks bundle validate --target prod
Name: energy_realtime
Target: prod
Workspace:
  Host: https://dbc-8344e144-87d0.cloud.databricks.com
  User: ajaysin840@gmail.com
  Path: /Workspace/Users/ajaysin840@gmail.com/.bundle/energy_realtime/prod

Validation OK!
```

(`--target dev` also validates OK; earlier it failed with
`multiple profiles matched: DEFAULT, DEV`, now fixed by `workspace.profile: DEFAULT`.)

### B.3 Deploy

```
$ databricks bundle deploy --target dev
Building python_artifact...
Uploading dist/energy_realtime-0.0.1-py3-none-any.whl...
Uploading bundle files to /Workspace/Users/ajaysin840@gmail.com/.bundle/energy_realtime/dev/files...
Files: 84 uploaded, 0 deleted
Resources: 1 created, 2 changed, 0 deleted, 0 unchanged
```

### B.4 The deployed job settings now read back from the API

```
[dev ajaysin840] crypto_kafka_job : max_concurrent_runs=1 timeout=1800 perf=STANDARD queue=True
[dev ajaysin840] flights_kafka_job: max_concurrent_runs=1 timeout=3600 perf=STANDARD queue=True
[dev ajaysin840] energy_kafka_job : max_concurrent_runs=1 timeout=1800 perf=STANDARD queue=True

task kafka_streaming | timeout 1500 | retries 2 | params
  {'checkpoint_root': '/Volumes/workspace/default/energy_realtime',
   'kafka_bootstrap': '',
   'kafka_ca_path': '/Volumes/workspace/default/energy_realtime/aiven_ca.pem'}
```

`kafka_bootstrap: ''` is deliberate: an empty parameter falls through to the
secret, so the host is never in git and never in the bundle.

### B.5 The notebook really runs the shared config

`databricks workspace export .../src/kafka_ingest`, after the fix:

```
# MAGIC %run ./kafka_config
```

and the job output shows the config notebook executing:

```
NameError: name 'read_kafka_stream' is not defined        <- before the cell fix
RuntimeError: Cannot read secret kafka-scope/kafka-bootstrap: ...  <- after
```

The first line is kept on purpose: a duplicate `# Databricks notebook source`
marker inside the `.ipynb` made the importer split the file and silently skip the
`%run`. That is now generated correctly by `scripts/build_ingest_notebooks.py`,
and `tests/test_ingest_notebooks.py` fails if it comes back.

### B.6 Throughput measured against the 250 KiB/s ceiling

Flights, the largest burst (3730 aircraft, real snapshot):

```
compact JSON    933,067 B  (911 KiB)
lz4 (level 0)   164,192 B  = 17.6% of raw
zlib (reference) 98,850 B  = 10.6% of raw

raw: 911 KiB per snapshot -> 3.6s of the 250 KiB/s ceiling   6.23 MiB/day
lz4: 160 KiB per snapshot -> 0.6s of the 250 KiB/s ceiling   1.10 MiB/day
```

Crypto, the highest-frequency producer (119 coins):

```
spaced  (old)  32,368 B
compact (new)  29,607 B   saved 8.5%
lz4             8,845 B   = 29.9% of compact
per run 28.9 KiB -> 96 runs/day = 2.71 MiB/day
```

A dry run of the new producer path, with no Kafka credentials:

```
$ python producer_flights.py --dry-run
...
Dry run: 3730 flight message(s), 911.2 KiB (avg 250 B); nothing produced to Kafka.
```

### B.7 Unit tests (no cluster, no quota)

```
$ python -m pytest -q
........................................................                 [100%]
56 passed, 1 skipped in 16.39s
```

The one skip is `tests/sample_taxis_test.py`, which needs a live workspace and
now skips itself instead of failing collection.

New tests that guard this work:

| File | Guards |
|---|---|
| `tests/test_voltscope_kafka.py` | lz4 + batching + `acks=1` in the producer settings, compact JSON, the over-ceiling warning |
| `tests/test_ingest_notebooks.py` | every notebook still uses `%run ./kafka_config`, has **no** hardcoded host / JAAS / bootstrap, keeps `availableNow`, reports `numInputRows` |
| `tests/test_kafka_topic_plan.py` | 3 topics under the 5 limit, exactly 2 partitions, exactly 3-day retention, bootstrap parsing |

### B.8 Lint

```
$ python -m ruff check <changed files>
Found 9 errors.
```

All 9 are pre-existing style findings in `producer_dual.py` / `producer_crypto.py`
(`BLE001` blind excepts in the feed fetchers, `UP017 datetime.UTC` alias,
`UP035 Callable` import). None are in new code; the unused imports and the
duplicated `env_int` that these changes introduced were removed.

---

### End-to-end verification log

Live checks with dates, run ids and row counts: [`docs/kafka-pipeline-verification.md`](kafka-pipeline-verification.md).

## C. What is still required from the service owner

The one thing that cannot be done from this repository is the new Aiven service's
hostname and password. Until they are stored, both ingest jobs stop at
`Cannot read secret kafka-scope/kafka-bootstrap`, which is the correct, safe
behaviour.

```bash
databricks secrets put-secret kafka-scope kafka-bootstrap     # host:port from the Aiven console
databricks secrets put-secret kafka-scope aiven-password      # avnadmin password
databricks fs cp aiven_ca.pem dbfs:/Volumes/workspace/default/energy_realtime/aiven_ca.pem --overwrite

export KAFKA_BOOTSTRAP=... KAFKA_PASSWORD=... KAFKA_CA_LOCATION=aiven_ca.pem
python scripts/create_kafka_topics.py
python scripts/preflight_kafka.py
python scripts/reset_kafka_checkpoints.py --force
```

Then the ingest leaves this in the task output, which is the real end-to-end proof:

```
kafka_config ready: bootstrap=<host>:26452 user=avnadmin ca=/Volumes/.../aiven_ca.pem checkpoints=/Volumes/...
energy-prices: wrote <n> row(s) in <batch>
```

---

## D. Second pass: the shared-access-mode restriction and the SQL rewrite

The first fix (secret-backed streaming config) replaced `SQLSTATE: XXKST` with a
different, harder error. This section records that error, the proof of what is
supported, and the resulting rewrite.

### D.1 The error

```
[UNSUPPORTED_STREAMING_OPTIONS_PERMISSION_ENFORCED] Streaming options
kafka.sasl.password, kafka.sasl.username are not supported for data source
kafka on a shared cluster. Please confirm that the options are specified and
spelled correctly including the "kafka." prefix ... SQLSTATE: 0A000
```

Both credential forms were tried against the live job:

| Attempt | Options passed | Result |
|---|---|---|
| 1 | `kafka.sasl.username`, `kafka.sasl.password` | rejected |
| 2 | `kafka.sasl.jaas.config` = `kafkashaded...scram.ScramLoginModule required username="avnadmin" password="<secret>";` | **also rejected with the identical message** |

Attempt 2 is the important data point: Databricks normalises the jaas string into
`sasl.username`/`sasl.password` before the permission check, so neither form can
work on shared compute. Serverless on Free Edition is always shared access mode.

### D.2 What is supported, proven on the real warehouse

SQL `read_kafka` resolves `secret()` after the permission check:

```
$ (statements API, warehouse 3d45c676bb1ca38e)
SELECT count(*) AS n FROM read_kafka(
  bootstrapServers => secret('kafka-scope','kafka-bootstrap'),
  subscribe => 'energy-prices',
  `kafka.security.protocol` => 'SASL_SSL',
  `kafka.sasl.mechanism` => 'SCRAM-SHA-256',
  `kafka.sasl.jaas.config` => concat('kafkashaded...ScramLoginModule required
      username="avnadmin" password="', secret('kafka-scope','aiven-password'), '";'),
  `kafka.ssl.truststore.location` => '/Volumes/.../aiven_ca.pem',
  `kafka.ssl.truststore.type` => 'PEM')

state: StatementState.SUCCEEDED
ROWS: [['0']]
```

This simultaneously proved three things:

1. the new Aiven host, CA bundle and SCRAM password are **all correct**;
2. SQL Kafka auth passes the shared-access-mode check;
3. all three topics were **empty** at that moment - the producers were still
   writing to the old service.

All three topics, same query, one statement:

```
TOPIC                MESSAGES
energy-prices               0
crypto-market               0
flights-positions           0
```

### D.3 The rewrite

`src/kafka_ingest.ipynb`, `src/crypto_ingest.ipynb`, `src/flights_ingest.ipynb`
and `src/kafka_config.py` were **deleted** - they can never work on this
workspace. They are replaced by three single-statement SQL files, run as SQL
tasks on the warehouse (`resources/*.yml` → `sql_task`).

Each file was executed against the production warehouse before being wired to a
job:

```
energy_prices_ingest.sql:    StatementState.SUCCEEDED   rows affected [['0','0','0','0']]
crypto_market_ingest.sql:    StatementState.SUCCEEDED   rows affected [['0','0','0','0']]
flights_positions_ingest.sql: StatementState.SUCCEEDED  rows affected [['0','0','0','0']]
```

### D.4 Jobs, end to end on production

A trap worth recording: the first post-rewrite run failed with the *old* error
because the trigger resolved the **dev** copy (`[dev ajaysin840] energy_kafka_job`,
still carrying the notebook task) while the prod job had been fixed. The deployed
prod task now reads:

```
task_key: energy_price_ingest
sql_task: {"file": {"path": ".../prod/files/src/sql/energy_prices_ingest.sql"},
           "warehouse_id": "3d45c676bb1ca38e"}
```

Runs after deploying to `prod`:

```
energy_kafka_job  (716897603616518) run 606503540195079 -> TERMINATED/SUCCESS
crypto_kafka_job  (561415129253500) run 371476051525917 -> TERMINATED/SUCCESS
flights_kafka_job (395747341277905) run 29395372116508  -> TERMINATED/SUCCESS
```

Existing data survived the MERGEs unchanged, and no row was duplicated:

```
energy_prices_realtime   rows=    6035  newest=2026-11-23T11:15:00+00:00
crypto_market_realtime   rows=    9577  newest=2026-11-23T10:54:31Z
flights_positions        rows=  203820  newest=2026-11-23 13:11:46
```

The three `[dev ...]` duplicates created during testing were deleted, and
`scripts/trigger_databricks_job.py` now prefers an exact production name over a
`[dev ...]` copy, so that trap cannot repeat.

### D.5 Tests

```
$ python -m pytest -q
61 passed, 1 skipped in 8.43s
```

`tests/test_ingest_sql.py` locks the decision in: it fails if any ingest file
stops using `read_kafka` + `secret()`, grows a password literal, loses its
`row_number()` dedupe guard, reads a topic the topic plan does not create, merges
on the wrong key, or if a Python Kafka notebook is ever reinstated.

### D.6 Still required: the producers

Every topic returned `0` messages, so the ingest is correct but there is nothing
to ingest. The GitHub Actions producer secrets must point at the **new** service:

```
KAFKA_BOOTSTRAP = <new-host>:26452
KAFKA_PASSWORD  = <new avnadmin password>
KAFKA_CA_PEM    = contents of the new ca.pem
```

Then run **Energy Market Data to Kafka** once and re-check the counts.
