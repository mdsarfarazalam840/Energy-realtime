-- adsb.lol flights ingest (ODbL 1.0).
--
-- See energy_prices_ingest.sql for why this is SQL rather than a Python
-- notebook: Python Kafka auth is rejected on shared (serverless) compute.
--
-- Flights is the largest burst in the pipeline: ~3730 messages of ~250 B per
-- snapshot, seven snapshots a day, against 3-day retention (~21 snapshots,
-- ~78k rows). Re-reading all of that every trigger would make the MERGE source
-- 20x larger than needed, so the source is pruned to snapshots at or after the
-- newest snapshot already stored. That keeps the merge at ~3.7k rows per run.

MERGE INTO workspace.default.flights_positions AS t
USING (
  SELECT observed_at, icao24, callsign, country, lat, lon, last_update_ms,
         snapshot_id, fetched_at, source
  FROM (
    SELECT to_timestamp(d.timestamp)  AS observed_at,
           d.icao24,
           d.callsign,
           d.country,
           d.lat,
           d.lon,
           d.last_update_ms,
           to_timestamp(d.snapshot_id) AS snapshot_id,
           to_timestamp(d.fetched_at)  AS fetched_at,
           d.source,
           row_number() OVER (
             PARTITION BY d.snapshot_id, d.icao24
             ORDER BY d.last_update_ms DESC
           ) AS rn
    FROM (
      SELECT from_json(
               CAST(value AS STRING),
               'timestamp STRING, icao24 STRING, callsign STRING, country STRING,
                lat DOUBLE, lon DOUBLE, last_update_ms LONG, snapshot_id STRING,
                fetched_at STRING, source STRING'
             ) AS d
      FROM read_kafka(
        bootstrapServers => secret('kafka-scope', 'kafka-bootstrap'),
        subscribe => 'flights-positions',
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
    )
    WHERE d.icao24 IS NOT NULL
      AND d.lat IS NOT NULL
      AND d.lon IS NOT NULL
      AND d.snapshot_id IS NOT NULL
  )
  WHERE rn = 1
    AND snapshot_id >= (
      SELECT coalesce(max(snapshot_id), TIMESTAMP'1970-01-01')
      FROM workspace.default.flights_positions
    )
) AS s
ON  t.snapshot_id = s.snapshot_id
AND t.icao24 = s.icao24
WHEN NOT MATCHED THEN
  INSERT (observed_at, icao24, callsign, country, lat, lon, last_update_ms,
          snapshot_id, fetched_at, source)
  VALUES (s.observed_at, s.icao24, s.callsign, s.country, s.lat, s.lon,
          s.last_update_ms, s.snapshot_id, s.fetched_at, s.source)
