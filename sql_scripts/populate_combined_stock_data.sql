-- =====================================================================
-- populate_combined_stock_data.sql
-- Purpose:
--	- COPY: data is copied into 'combined_stock_data' from combined_stock_data.csv
--
-- NOTE:
--	- truncating the table first before copying/inserting the data
-- 		to avoid any duplicates
-- =====================================================================
truncate table combined_stock_data;

COPY combined_stock_data ("Date", "Symbol", "Open", "High", "Low", "Close", "Volume")
FROM '/stocks_datasets/combined_stock_data.csv'
WITH (
    FORMAT csv,
    HEADER true,
    DELIMITER ',',
    NULL ''
);