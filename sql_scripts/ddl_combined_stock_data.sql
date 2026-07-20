-- =====================================================================
-- Table: combined_stock_data
-- Purpose: Landing/staging table for raw daily OHLCV stock data
--          pulled from CSV source files (e.g., Yahoo Finance exports).
-- Notes:
--   - Date and Symbol are kept as VARCHAR intentionally because this is
--     a RAW/STAGING table. We do NOT cast/clean types at load time —
--     that happens downstream in a transform step (dbt model, ETL job,
--     etc.) so that malformed source data doesn't break the load.
--   - Column names like "Open" and "Close" are quoted below because,
--     while not reserved words in Postgres, quoting avoids ambiguity
--     and preserves exact case (Postgres lowercases unquoted identifiers).
-- =====================================================================

DROP TABLE IF EXISTS combined_stock_data;

CREATE TABLE combined_stock_data (
    "Date"      VARCHAR(50),
    "Symbol"    VARCHAR(50),
    "Open"      FLOAT4,
    "High"      FLOAT4,
    "Low"       FLOAT4,
    "Close"     FLOAT4,
    "Volume"    INT4
);

-- ---------------------------------------------------------------------
-- Documentation comments
-- ---------------------------------------------------------------------
COMMENT ON TABLE combined_stock_data IS
    'Raw staging table for daily OHLCV stock data loaded from CSV source files. No type/quality validation applied at this layer — treat as landing zone.';

COMMENT ON COLUMN combined_stock_data."Date" IS
    'Trading date as provided by source file, kept as text (VARCHAR) to avoid load failures from inconsistent date formats. Cast to DATE in downstream transform.';

COMMENT ON COLUMN combined_stock_data."Symbol" IS
    'Stock ticker symbol, e.g., AAPL, MSFT. Kept as text; not normalized/uppercased at this layer.';

COMMENT ON COLUMN combined_stock_data."Open" IS
    'Opening price for the trading day (single precision float).';

COMMENT ON COLUMN combined_stock_data."High" IS
    'Highest traded price for the trading day.';

COMMENT ON COLUMN combined_stock_data."Low" IS
    'Lowest traded price for the trading day.';

COMMENT ON COLUMN combined_stock_data."Close" IS
    'Closing price for the trading day.';

COMMENT ON COLUMN combined_stock_data."Volume" IS
    'Number of shares traded during the day. INT4 (max ~2.1 billion) — sufficient for daily volume, but watch for overflow on illiquid vs. mega-cap aggregated data.';