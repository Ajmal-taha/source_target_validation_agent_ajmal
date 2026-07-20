-- =====================================================================
-- Table: target_schema.mismatch_report
-- Purpose: Log of data quality mismatches found while processing stock
--          data (e.g. unmapped symbols, missing metadata, failed joins
--          between combined_stock_data, symbol_map, and stock_metadata).
-- Grain: one row per detected mismatch
-- =====================================================================
CREATE TABLE target_schema.mismatch_report (
    mismatch_id     SERIAL PRIMARY KEY,
    mismatch_type   VARCHAR(50),
    symbol          VARCHAR(20),
    detail          TEXT,
    detected_at     TIMESTAMP DEFAULT NOW()
);


COMMENT ON TABLE target_schema.mismatch_report IS
    'Log of data quality mismatches detected during stock data processing (e.g. unmapped symbols, missing metadata). One row per detected mismatch.';

COMMENT ON COLUMN target_schema.mismatch_report.mismatch_id IS
    'Auto-incrementing unique identifier for each mismatch record.';

COMMENT ON COLUMN target_schema.mismatch_report.mismatch_type IS
    'Category of the mismatch, e.g. UNMAPPED_SYMBOL, MISSING_METADATA, DUPLICATE_ENTRY. Used to group/filter mismatches by type.';

COMMENT ON COLUMN target_schema.mismatch_report.symbol IS
    'Stock ticker symbol associated with the mismatch, as found in the source data.';

COMMENT ON COLUMN target_schema.mismatch_report.detail IS
    'Free-text description of the mismatch, e.g. which table/join it was found in and why it was flagged.';

COMMENT ON COLUMN target_schema.mismatch_report.detected_at IS
    'Timestamp when the mismatch was recorded. Defaults to the time of insertion (NOW()).';