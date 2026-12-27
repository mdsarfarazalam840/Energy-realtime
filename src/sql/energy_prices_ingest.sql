-- Energy price ingest: AEMO 5-min dispatch, ENTSO-E day-ahead, Elecz spot.
--
-- WHY THIS IS SQL AND NOT A PYTHON NOTEBOOK
-- Serverless compute on Free Edition is always Unity Catalog *shared* access
-- mode, and there the Kafka connector rejects SASL credentials in Python:
--
--   [UNSUPPORTED_STREAMING_OPTIONS_PERMISSION_ENFORCED] Streaming options
--   kafka.sasl.password, kafka.sasl.username are not supported for data source
--   kafka on a shared cluster. SQLSTATE: 0A000
--
-- That error appears for both `kafka.sasl.username/password` and a
-- `kafka.sasl.jaas.config` containing them, because Databricks normalises the
-- jaas string into those same two options before the permission check.
-- Unity Catalog service credentials (the documented replacement) only cover
-- MSK-IAM, Event Hubs and GCP Managed Kafka - there is no path for an Aiven
-- SCRAM service.
--
-- The SQL `read_kafka` table function resolves `secret()` AFTER the permission
-- check, which is supported on shared compute and verified working against this
-- Aiven service from this workspace.
--
-- WHY A MERGE
-- A batch read has no checkpoint, so every run re-reads what retention still
-- holds (<= 3 days, the free-tier cap). MERGE on (timestamp, zone, source) makes
-- that idempotent: re-reading the same window inserts nothing twice.
-- ENTSO-E republishes day-ahead prices with unchanged timestamps, so a plain
-- append would duplicate the whole feed on every run.
--
-- The `row_number()` guard is required, not decorative: Delta MERGE fails with
-- "multiple source rows matched" when the USING side has two rows for one key.
--
-- PRUNING
-- read_kafka still scans the <= 3-day retention, but the MERGE should not
-- receive every retained row. The LEFT JOIN keeps only rows at or newer than
-- the newest timestamp already stored for that (source, zone). The cutoff is
-- per source and zone because ENTSO-E day-ahead timestamps sit in the future
-- relative to AEMO/Elecz rows - a single global max would drop the real-time
-- feeds. This is the energy equivalent of the flights snapshot_id prune.

MERGE INTO workspace.default.energy_prices_realtime AS t
USING (
  SELECT timestamp, zone, price, source
  FROM (
    SELECT msg.timestamp, msg.zone, msg.price, msg.source,
           row_number() OVER (
             PARTITION BY msg.timestamp, msg.zone, msg.source
             ORDER BY msg.price DESC
           ) AS rn
    FROM (
      SELECT from_json(
               CAST(value AS STRING),
               'timestamp STRING, zone STRING, price DOUBLE, source STRING,
                country STRING, market STRING'
             ) AS msg
      FROM read_kafka(
        bootstrapServers => secret('kafka-scope', 'kafka-bootstrap'),
        subscribe => 'energy-prices',
        startingOffsets => 'earliest',
        endingOffsets => 'latest',
        `kafka.security.protocol` => 'SASL_SSL',
        `kafka.sasl.mechanism` => 'SCRAM-SHA-256',
        `kafka.sasl.jaas.config` => concat(
          'kafkashaded.org.apache.kafka.common.security.scram.ScramLoginModule required username="avnadmin" password="',
          secret('kafka-scope', 'aiven-password'),
          '";'
        ),
        `kafka.ssl.truststore.location` => '/Volumes/workspace/default/energy_realtime/aiven_ca.pem',
        `kafka.ssl.truststore.type` => 'PEM',
        `kafka.request.timeout.ms` => '20000',
        `kafka.session.timeout.ms` => '10000'
      )
    ) k
    LEFT JOIN (
      SELECT source AS seen_source,
             zone AS seen_zone,
             max(to_timestamp(timestamp)) AS max_ts
      FROM workspace.default.energy_prices_realtime
      GROUP BY source, zone
    ) seen
      ON seen.seen_source = k.msg.source
     AND seen.seen_zone = k.msg.zone
    WHERE k.msg.timestamp IS NOT NULL
      AND k.msg.zone IS NOT NULL
      AND k.msg.price IS NOT NULL
      AND (seen.max_ts IS NULL OR to_timestamp(k.msg.timestamp) >= seen.max_ts)
  ) deduped
  WHERE rn = 1
) AS s
ON  t.timestamp = s.timestamp
AND t.zone = s.zone
AND t.source = s.source
WHEN NOT MATCHED THEN
  INSERT (timestamp, zone, price, source)
  VALUES (s.timestamp, s.zone, s.price, s.source)
