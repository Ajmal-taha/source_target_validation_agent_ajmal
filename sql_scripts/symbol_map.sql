-- =============================================================================
-- Table: source_schema.symbol_map
-- =============================================================================
-- Purpose:
--   Maps historical/legacy stock ticker symbols ("raw_symbol") to their
--   current, canonical ticker symbol ("canonical_symbol"). Indian equities
--   have undergone numerous renames, mergers, and rebrands between 2000-2021
--   (e.g., company name changes, M&A activity), which means the same
--   underlying company may appear under multiple ticker symbols across
--   historical price data.
--
--   This table acts as a lookup/translation layer so that time-series data
--   tagged with old symbols (e.g., 'TELCO') can be correctly joined to
--   current reference/metadata tables keyed on the modern symbol
--   (e.g., 'TATAMOTORS').
--
-- Schema notes:
--   - raw_symbol       : PRIMARY KEY. The historical/legacy symbol as it
--                         appeared in source data. Guaranteed unique -- each
--                         old symbol maps to exactly ONE canonical symbol.
--   - canonical_symbol : The current/active ticker symbol. NOT unique --
--                         multiple raw symbols can map to the same canonical
--                         symbol (e.g., 'SESAGOA' and 'SSLT' both map to
--                         'VEDL' due to a merger).
--
-- Maintenance:
--   - This table must be updated whenever a company undergoes a rename,
--     merger, or symbol change on the exchange.
--   - Because raw_symbol is a PRIMARY KEY, each legacy symbol can only ever
--     point to ONE canonical symbol. If a symbol was reused for a DIFFERENT
--     company at a different point in time, this simple mapping breaks down
--     and would need a time-bounded (effective_date / end_date) design instead.
--
-- Example:
--   'HEROHONDA' -> 'HEROMOTOCO'  (Hero Honda split from Honda, rebranded)
--   'TELCO'     -> 'TATAMOTORS'  (Tata Engineering and Locomotive Co. renamed)
--   'SESAGOA'   -> 'VEDL'        (merged into Vedanta Ltd.)
--   'SSLT'      -> 'VEDL'        (Sesa Sterlite renamed to Vedanta Ltd.)
-- =============================================================================


CREATE TABLE if not EXISTS source_schema.symbol_map (
    raw_symbol       VARCHAR(20) PRIMARY KEY,
    canonical_symbol VARCHAR(20) NOT NULL
);

COMMENT ON TABLE source_schema.symbol_map IS
    'Maps legacy/historical stock ticker symbols to their current canonical symbol, to handle renames and mergers in Indian equity data (2000-2021).';

COMMENT ON COLUMN source_schema.symbol_map.raw_symbol IS
    'Historical ticker symbol as it appeared in source price data. Unique per row.';

COMMENT ON COLUMN source_schema.symbol_map.canonical_symbol IS
    'Current/active ticker symbol. Not unique — multiple raw symbols may map to one canonical symbol (e.g. mergers).';
 
INSERT INTO source_schema.symbol_map (raw_symbol, canonical_symbol) VALUES
    ('INFOSYSTCH', 'INFY'),
    ('HEROHONDA',  'HEROMOTOCO'),
    ('HINDALC0',   'HINDALCO'),
    ('HINDLEVER',  'HINDUNILVR'),
    ('TELCO',      'TATAMOTORS'),
    ('TISCO',      'TATASTEEL'),
    ('UTIBANK',    'AXISBANK'),
    ('JSWSTL',     'JSWSTEEL'),
    ('KOTAKMAH',   'KOTAKBANK'),
    ('ZEETELE',    'ZEEL'),
    ('BHARTI',     'BHARTIARTL'),
    ('SESAGOA',    'VEDL'),
    ('SSLT',       'VEDL'),
    ('UNIPHOS',    'UPL');