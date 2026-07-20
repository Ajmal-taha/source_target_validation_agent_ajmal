-- =====================================================================
-- Table: target_schema.stock_yearly_summary
-- Purpose: Yearly aggregated OHLCV summary per stock symbol, built from
--          raw daily data in source_schema.combined_stock_data.
--          Symbols are resolved to their canonical form via
--          source_schema.symbol_map, and enriched with company/industry
--          info from source_schema.stock_metadata.
-- Source tables:
--   - source_schema.combined_stock_data (raw daily OHLCV)
--   - source_schema.symbol_map (raw_symbol -> canonical_symbol mapping)
--   - source_schema.stock_metadata (company name, industry by symbol)
-- Grain: one row per symbol per trade_year
-- =====================================================================
drop table if exists target_schema.stock_yearly_summary;


CREATE TABLE target_schema.stock_yearly_summary AS
SELECT
    symbol,
    company_name,
    industry,
    EXTRACT(YEAR FROM trade_date)      AS trade_year,
    COUNT(*)                            AS trading_days,
    ROUND(AVG(open)::numeric, 2)        AS avg_open,
    ROUND(AVG(close)::numeric, 2)       AS avg_close,
    ROUND(MAX(high)::numeric, 2)        AS year_high,
    ROUND(MIN(low)::numeric, 2)         AS year_low,
    SUM(volume)                         AS total_volume
FROM target_schema.stock_data_enriched
GROUP BY symbol, company_name, industry, EXTRACT(YEAR FROM trade_date);


COMMENT ON TABLE target_schema.stock_yearly_summary IS
    'Yearly OHLCV summary per stock symbol, aggregated from source_schema.combined_stock_data. Symbols resolved via symbol_map; company/industry enriched from stock_metadata. Grain: one row per symbol per trade_year.';

COMMENT ON COLUMN target_schema.stock_yearly_summary.symbol IS
    'Canonical stock ticker symbol. Resolved from symbol_map.canonical_symbol where a mapping exists, otherwise falls back to the raw symbol from combined_stock_data.';

COMMENT ON COLUMN target_schema.stock_yearly_summary.company_name IS
    'Company name from stock_metadata, matched on canonical symbol.';

COMMENT ON COLUMN target_schema.stock_yearly_summary.industry IS
    'Industry classification from stock_metadata, matched on canonical symbol.';

COMMENT ON COLUMN target_schema.stock_yearly_summary.trade_year IS
    'Calendar year extracted from combined_stock_data."Date".';

COMMENT ON COLUMN target_schema.stock_yearly_summary.trading_days IS
    'Count of daily records (rows) contributing to this symbol-year, i.e. number of trading days with data present.';

COMMENT ON COLUMN target_schema.stock_yearly_summary.avg_open IS
    'Average daily opening price for the symbol-year, rounded to 2 decimal places.';

COMMENT ON COLUMN target_schema.stock_yearly_summary.avg_close IS
    'Average daily closing price for the symbol-year, rounded to 2 decimal places.';

COMMENT ON COLUMN target_schema.stock_yearly_summary.year_high IS
    'Highest daily high price recorded during the year, rounded to 2 decimal places.';

COMMENT ON COLUMN target_schema.stock_yearly_summary.year_low IS
    'Lowest daily low price recorded during the year, rounded to 2 decimal places.';

COMMENT ON COLUMN target_schema.stock_yearly_summary.total_volume IS
    'Sum of daily trading volume across all trading days in the year.';