-- =====================================================================
-- Table: target_schema.stock_data_enriched
-- Purpose: Pre-joined daily stock data combining combined_stock_data
--          with symbol_map (canonical symbol resolution) and
--          stock_metadata (company name, industry). Also converts
--          Date from text to a proper DATE type. Acts as a single
--          source for downstream aggregation queries, avoiding
--          repeated joins across combined_stock_data, symbol_map,
--          and stock_metadata.
-- Source tables:
--   - source_schema.combined_stock_data (raw daily OHLCV)
--   - source_schema.symbol_map (raw_symbol -> canonical_symbol mapping)
--   - source_schema.stock_metadata (company name, industry by symbol)
-- Grain: one row per symbol per trade_date (same grain as
--        combined_stock_data)
-- =====================================================================

DROP TABLE IF EXISTS target_schema.stock_data_enriched;

CREATE TABLE target_schema.stock_data_enriched AS
SELECT
    COALESCE(sm.canonical_symbol, c."Symbol")   AS symbol,
    m."Company Name"                             AS company_name,
    m."Industry"                                 AS industry,
    c."Date"::date                                AS trade_date,
    c."Open"                                      AS open,
    c."High"                                      AS high,
    c."Low"                                       AS low,
    c."Close"                                     AS close,
    c."Volume"                                    AS volume
FROM source_schema.combined_stock_data c
LEFT JOIN source_schema.symbol_map sm
    ON c."Symbol" = sm.raw_symbol
LEFT JOIN source_schema.stock_metadata m
    ON COALESCE(sm.canonical_symbol, c."Symbol") = m."Symbol";

-- Index to speed up the grouped aggregations that will run against this table
CREATE INDEX idx_stock_data_enriched_symbol_date
    ON target_schema.stock_data_enriched (symbol, trade_date);


COMMENT ON TABLE target_schema.stock_data_enriched IS
    'Daily stock data pre-joined from combined_stock_data, symbol_map, and stock_metadata, with Date cast to DATE type. One row per symbol per trade_date. Built to avoid repeating the same joins across multiple downstream queries.';

COMMENT ON COLUMN target_schema.stock_data_enriched.symbol IS
    'Canonical stock ticker symbol, resolved via symbol_map where a mapping exists, otherwise the raw symbol from combined_stock_data.';

COMMENT ON COLUMN target_schema.stock_data_enriched.company_name IS
    'Company name from stock_metadata, matched on canonical symbol. NULL if no metadata match found.';

COMMENT ON COLUMN target_schema.stock_data_enriched.industry IS
    'Industry classification from stock_metadata, matched on canonical symbol. NULL if no metadata match found.';

COMMENT ON COLUMN target_schema.stock_data_enriched.trade_date IS
    'Trading date, cast from combined_stock_data.Date (text) to a proper DATE type.';

COMMENT ON COLUMN target_schema.stock_data_enriched.open IS
    'Opening price for the trading day.';

COMMENT ON COLUMN target_schema.stock_data_enriched.high IS
    'Highest traded price for the trading day.';

COMMENT ON COLUMN target_schema.stock_data_enriched.low IS
    'Lowest traded price for the trading day.';

COMMENT ON COLUMN target_schema.stock_data_enriched.close IS
    'Closing price for the trading day.';

COMMENT ON COLUMN target_schema.stock_data_enriched.volume IS
    'Number of shares traded during the day.';