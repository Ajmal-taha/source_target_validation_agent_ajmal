
-- =====================================================================
-- Table: stock_metadata
-- Purpose: Reference/lookup data holding descriptive information about
--          each stock symbol (company name, industry, listing series,
--          ISIN). Used to enrich price data joins, e.g. in
--          target_schema.stock_yearly_summary.
-- Grain: one row per symbol
-- =====================================================================

DROP TABLE IF EXISTS stock_metadata;

CREATE TABLE stock_metadata (
    "Company Name"      VARCHAR(50),
    "Industry"    VARCHAR(50),
    "Symbol"      VARCHAR(50),
    "Series"      VARCHAR(50),
    "ISIN"       VARCHAR(50)
);


COMMENT ON TABLE stock_metadata IS
    'Reference data holding company name, industry, series, and ISIN for each stock symbol. One row per symbol. Used to enrich price data via joins on Symbol.';

COMMENT ON COLUMN stock_metadata."Company Name" IS
    'Full registered name of the company associated with the symbol.';

COMMENT ON COLUMN stock_metadata."Industry" IS
    'Industry/sector classification of the company, e.g. Banking, IT, Pharmaceuticals.';

COMMENT ON COLUMN stock_metadata."Symbol" IS
    'Stock ticker symbol. Join key used to link this table to price data (e.g. combined_stock_data.Symbol, possibly via symbol_map for canonical resolution).';

COMMENT ON COLUMN stock_metadata."Series" IS
    'Trading series/segment the stock is listed under (e.g. EQ for equity), as defined by the exchange.';

COMMENT ON COLUMN stock_metadata."ISIN" IS
    'International Securities Identification Number - a unique global identifier for the security, independent of exchange-specific ticker symbols.';