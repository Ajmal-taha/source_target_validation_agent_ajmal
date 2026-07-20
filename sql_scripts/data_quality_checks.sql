-- =====================================================================
-- Script: data_quality_checks.sql
-- Purpose: Populates target_schema.mismatch_report with three data
--          quality checks run against target_schema.stock_yearly_summary
--          and its source tables. Each block below is independent and
--          can be run/re-run on its own.
-- =====================================================================


-- -----------------------------------------------------------------------
-- Check 1: missing_metadata
-- -----------------------------------------------------------------------
-- What it does: Finds symbols in stock_yearly_summary that have no
--   matching company_name — meaning the join to stock_metadata (via
--   symbol_map/canonical_symbol) failed to find a record.
-- Cause: Symbol exists in price data but is missing from
--   source_schema.stock_metadata, or symbol_map does not map it to a
--   symbol that exists in stock_metadata.
-- Output: One row per distinct affected symbol.
-- Example output row:
--   mismatch_type = 'missing_metadata'
--   symbol        = 'XYZ'
--   detail        = 'No matching company metadata found for this symbol'
-- -----------------------------------------------------------------------
INSERT INTO target_schema.mismatch_report (mismatch_type, symbol, detail)
SELECT DISTINCT
    'missing_metadata' AS mismatch_type,
    symbol,
    'No matching company metadata found for this symbol' AS detail
FROM target_schema.stock_yearly_summary
WHERE company_name IS NULL;


-- -----------------------------------------------------------------------
-- Check 2: duplicate_check
-- -----------------------------------------------------------------------
-- What it does: Finds symbol/trade_year combinations that appear more
--   than once in stock_yearly_summary. Since the table's intended grain
--   is one row per symbol per year, any group with COUNT(*) > 1
--   indicates a grouping/aggregation problem upstream (e.g. symbol_map
--   mapping two raw symbols to the same canonical symbol inconsistently,
--   or a bad join causing row duplication before the GROUP BY).
-- Output: One row per symbol/year combination that has duplicates,
--   with the duplicate count embedded in the detail text.
-- Example output row:
--   mismatch_type = 'duplicate_check'
--   symbol        = 'ABC'
--   detail        = 'Symbol has 2 rows for the same year: 2023'
-- -----------------------------------------------------------------------
INSERT INTO target_schema.mismatch_report (mismatch_type, symbol, detail)
SELECT 
    'duplicate_check',
    symbol,
    'Symbol has ' || COUNT(*) || ' rows for the same year: ' || trade_year
FROM target_schema.stock_yearly_summary
GROUP BY symbol, trade_year
HAVING COUNT(*) > 1;


-- -----------------------------------------------------------------------
-- Check 3: unused_metadata
-- -----------------------------------------------------------------------
-- What it does: Finds symbols that exist in source_schema.stock_metadata
--   but have no corresponding rows in source_schema.combined_stock_data
--   (no price history at all). Flags reference data that may be stale,
--   unused, or for a symbol that hasn't started trading yet.
-- Output: One row per metadata symbol with zero matching price rows.
-- Example output row:
--   mismatch_type = 'unused_metadata'
--   symbol        = 'DEF'
--   detail        = 'Symbol exists in metadata but has no price history'
-- -----------------------------------------------------------------------
INSERT INTO target_schema.mismatch_report (mismatch_type, symbol, detail)
SELECT
    'unused_metadata',
    m."Symbol",
    'Symbol exists in metadata but has no price history'
FROM source_schema.stock_metadata m
LEFT JOIN source_schema.combined_stock_data c ON m."Symbol" = c."Symbol"
WHERE c."Symbol" IS NULL;

