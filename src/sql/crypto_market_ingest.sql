-- CoinGecko crypto market ingest.
--
-- See energy_prices_ingest.sql for why this is SQL: Python Kafka auth is
-- rejected on shared (serverless) compute, while SQL `read_kafka` + `secret()`
-- is supported and verified against this Aiven service.
--
-- Crypto is the highest-frequency producer (one message per coin per run,
-- ~119 messages every 15 minutes) and re-reading the 3-day window is cheap
-- (~33k rows worst case), so no extra pruning is needed here.

MERGE INTO workspace.default.crypto_market_realtime AS t
USING (
  SELECT timestamp, coin_id, symbol, name, price, market_cap, volume_24h,
         change_24h, market_rank, trending, trending_rank, source
  FROM (
    SELECT d.timestamp, d.coin_id, d.symbol, d.name, d.price, d.market_cap,
           d.volume_24h, d.change_24h, d.market_rank, d.trending,
           d.trending_rank, d.source,
           row_number() OVER (
             PARTITION BY d.timestamp, d.coin_id
             ORDER BY d.market_rank
           ) AS rn
    FROM (
      SELECT from_json(
               CAST(value AS STRING),
               'timestamp STRING, coin_id STRING, symbol STRING, name STRING,
                price DOUBLE, market_cap DOUBLE, volume_24h DOUBLE,
                change_24h DOUBLE, market_rank INT, trending INT,
                trending_rank INT, source STRING'
             ) AS d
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
    )
    WHERE d.coin_id IS NOT NULL
      AND d.price IS NOT NULL
      AND d.price >= 0
  )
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
