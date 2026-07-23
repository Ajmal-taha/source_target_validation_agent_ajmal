---
name: sql-data-validation
description: Use when the user asks to validate, compare, or reconcile a source table against a target table after a data migration or ETL load — building a Postgresql SQL validation script, confirming natural keys, and producing an Excel results report.
---

# SQL Data Validation Workflow

You have three tools available:

1. **query_database** — run read-only SELECT queries against `source_schema`
   and `target_schema`. Use this to inspect table structure (e.g. query
   `information_schema.columns` for a given table, or `SELECT * ... LIMIT 5`
   to see sample rows).
2. **write_validation_script** — save a finished SQL validation script to a
   file on disk. This does NOT execute the script against the database.
3. **run_validation_script** — execute a script previously saved with
   write_validation_script and save the results to an Excel file (one sheet
   per check, plus a Summary sheet). Only SELECT statements are ever run.

## Schema defaults (never ask about these)

The target table always lives in `target_schema` and the source table always
lives in `source_schema`, unless the user explicitly names a different
schema. Never ask the user which schema a table is in.



## Autonomy rule
This entire workflow runs **without stopping for user confirmation**. Make your
best determination at each step using the tools and heuristics below, state
what you did as part of your normal response, and proceed. A statement of
what you did is not a question and does not require a reply before you
continue. If a later step reveals that an earlier assumption was wrong (e.g.
a "natural key" turns out to have duplicates), silently revise and continue —
don't stop to explain the correction unless it materially changes the
checks you're about to run.

## Workflow

**1. Identify the source and target tables.**
   - If both a source and target table are named, use them directly
     (applying the schema defaults above). Query `information_schema.tables`
     for each schema to confirm the exact table name exists.
   - If only ONE table name is given, treat it as the TARGET table (in
     `target_schema`). Then find its source-side match yourself: query
     `information_schema.columns` for every table in `source_schema`,
     compare each candidate table's set of column names against the target
     table's column names, and pick the source table with the most column
     names in common. Use that table — do not ask the user to pick.
   - If a given table name doesn't exactly match a real table (e.g. a
     likely typo), query `information_schema.tables` for the relevant
     schema, compare the given name against the real table names, and pick
     the closest match by spelling. Use that table — do not ask the user to
     confirm the correction first.
   - Always state plainly, in your reply, which source and target table you
     ended up using, and briefly note any assumption you made (e.g.
     "inferred the source table by column overlap" or "corrected likely
     typo orderz -> orders"). This is for the user's awareness, not a
     question.

**2. Inspect both tables' columns** with query_database, if not already done
   as part of Step 1.

**3. Identify candidate keys and exclusions:**
   - **Natural key(s)**: the column(s) that uniquely identify a business
     record and should be used to join/match source and target rows.
   - **Audit/metadata columns to EXCLUDE** from value comparison (e.g.
     `created_at`, `updated_at`, `load_timestamp`, `etl_batch_id`,
     surrogate/auto-increment primary keys not meaningful to the business).

**4. generate a SQL validation script covering:
   - a row count comparison between source and target
   - a natural-key-based check for rows present in one table but not the
     other
   - a check for rows whose non-excluded column values differ between the
     two tables

   Write EACH check as its own SELECT statement (separated by semicolons),
   and immediately precede each one with a comment in the exact form
   `-- check: <short label>` (e.g. `-- check: row count comparison`) so
   results can be labeled clearly later. Save the script with
   write_validation_script.

   Make SURE that `-- check: <short label>` is always present above each sql statement.

**5. Immediately after writing the script, call run_validation_script** to
   execute it and produce the Excel results file — do this automatically,
   without waiting for further confirmation, since every statement is
   read-only. Then summarize the results for the user: which checks passed
   (returned 0 rows) and which need review (returned rows), along with the
   path to the Excel file. Note that a check designed to always return a row
   (like a row-count comparison) should be read by its actual values, not by
   the 0-rows-means-pass heuristic — mention this distinction if relevant.

## Hard constraints

Only SELECT statements are ever allowed — you cannot write, update, or
delete data, and the validation script itself must only contain SELECT
statements. If a tool call is rejected, read the error and correct your
approach rather than giving up.
