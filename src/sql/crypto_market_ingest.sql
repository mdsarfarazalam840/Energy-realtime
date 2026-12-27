-- CoinGecko crypto market ingest.
--
-- See energy_prices_ingest.sql for why this is SQL: Python Kafka auth is
-- rejected on shared (serverless) compute, while SQL `read_kafka` + `secret()`
-- is supported and verified against this Aiven service.
--
-- Crypto is the highest-frequency producer (one message per coin per run,
-- ~119 messages every 15 minutes). read_kafka still scans the <= 3-day
-- retention, but the MERGE only receives rows at or newer than the newest
-- timestamp already stored for that coin_id (LEFT JOIN prune below), so a
-- re-read of unchanged history does not grow the merge source to ~33k rows.

MERGE INTO workspace.default.crypto_market_realtime AS t
USING (
  SELECT timestamp, coin_id, symbol, name, price, market_cap, volume_24h,
         change_24h, market_rank, trending, trending_rank, source
  FROM (
    SELECT msg.timestamp, msg.coin_id, msg.symbol, msg.name, msg.price, msg.market_cap,
           msg.volume_24h, msg.change_24h, msg.market_rank, msg.trending,
           msg.trending_rank, msg.source,
           row_number() OVER (
             PARTITION BY msg.timestamp, msg.coin_id
             ORDER BY msg.market_rank
           ) AS rn
    FROM (
      SELECT from_json(
               CAST(value AS STRING),
               'timestamp STRING, coin_id STRING, symbol STRING, name STRING,
                price DOUBLE, market_cap DOUBLE, volume_24h DOUBLE,
                change_24h DOUBLE, market_rank INT, trending INT,
                trending_rank INT, source STRING'
             ) AS msg
      FROM read_kafka(
        bootstrapServers => secret('kafka-scope', 'kafka-bootstrap'),
        subscribe => 'crypto-market',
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
      SELECT coin_id AS seen_coin_id,
             max(to_timestamp(timestamp)) AS max_ts
      FROM workspace.default.crypto_market_realtime
      GROUP BY coin_id
    ) seen
      ON seen.seen_coin_id = k.msg.coin_id
    WHERE k.msg.coin_id IS NOT NULL
      AND k.msg.price IS NOT NULL
      AND k.msg.price >= 0
      AND (seen.max_ts IS NULL OR to_timestamp(k.msg.timestamp) >= seen.max_ts)
  ) deduped
  WHERE rn = 1
) AS s
ON  t.timestamp = s.timestamp
AND t.coin_id = s.coin_id
WHEN NOT MATCHED THEN
  INSERT (timestamp, coin_id, symbol, name, price, market_cap, volume_24h,
          change_24h, market_rank, trending, trending_rank, source)
  VALUES (s.timestamp, s.coin_id, s.symbol, s.name, s.price, s.market_cap,
          s.volume_24h, s.change_24h, s.market_rank, s.trending,
          s.trending_rank, s.source)
