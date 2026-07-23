# Source-and-Target Table Validation Agent

An AI agent that inspects a source and target table pair (post-migration /
post-ETL), identifies the natural key(s) and audit columns to use for
comparison, and writes a SQL validation script to disk. It only executes read-only 
`SELECT` queries against the database which is used to understand the schema.

This project also wraps the tools into an local stdio MCP server using `FastMCP`,
which is configured with vscode under `.vscode/mcp.json`. Then under `.github/` 
we have configured a validation agent that can utilize this local MCP server. 
We specified the workflow inside the `.github/skill/SKILL.md`.


## Architecture

```
                    ┌─────────────────┐
   You  ───────────▶│  streamlit_app  │  chat UI, one session per browser tab
                    └────────┬────────┘
                             │
                    ┌────────▼─────────────────────────────────────┐
                    │            groq_agent                        │  LLM orchestration + per-session memory
                    │           (Groq API,                         │  system prompt enforces the workflow:
                    │           local tool                         │  inspect → propose keys → confirm → write
                    │           calling loop)                      │
                    └───┬─────────┬─────────────────────┬──────────┘
                        │         │                     |
              ┌─────────▼───┐   ┌─▼──────────────┐    ┌─▼───────────────────────────┐
              │  db_tools   │   │  script_tools  │    |results_tools                |
              │ (read SQL   │   │ (write .sql    │    |(execute .sql scripts        |
              │  from RDS)  │   │  files to disk)│    |and write results to         |
              └──────┬──────┘   └───────┬────────┘    |execl as validation report   |
                     │                  │             └───────┬─────────────────────┘ 
              ┌──────▼──────┐   ┌───────▼────────┐    ┌───────▼─────────────────────┐
              │  Postgres   │   │ generated_sql_ │    |   validation_results/       |
              │  (RDS)      │   │ scripts/       │    |<validation_report_name>.xlsx|
              └─────────────┘   └────────────────┘    └─────────────────────────────┘
```

The LLM never talks to Postgres or the filesystem directly — it only ever
sees the tools schemas (`query_database`, `write_validation_script`, `run_validation_script`) and
decides when to call them. All actual execution, validation, logging, file writing
happens in your own code (`db_tools/`, `script_tools/`, `results_tools/`).

## Agent Workflow
| ![Agent Workflow](screenshots/agent_workflow.png) *General Agent Workflow |
  - 1. Identify the source and target tables.
  - 2. Inspect both tables' columns
  - 3. Identify candidate keys and exclusions
  - 4. generate a SQL validation script covering
  - 5. Run validation script which also writes the results into excel file

## Project Layout

```
db_tools/
  config.py           # loads creds from AWS Secrets Manager (prod) or env vars (dev)
  db_pool.py           # connection pool, hardened to READ ONLY + statement_timeout
  sql_guard.py          # rejects anything that isn't a single safe SELECT
  query_executor.py     # ties it together: validate -> execute -> audit log
  agent_tool.py         # tool schema + handler for an LLM agent framework
  __init__.py

script_tools/
  script_guard.py       # rejects filenames/paths and SQL content that aren't safe
  script_writer.py       # writes validated SQL scripts into OUTPUT dir, with a header
  agent_tool.py          # tool schema + handler for an LLM agent framework
  __init__.py

results_tools/
  results_guard.py       # rejects filenames/paths that aren't safe. used when writing validation report .xlsx
  script_runner.py       # runs the sql commands from already written sql script
  execl_writer.py        # writes results of validated SQL scripts into an xlsx file with each statment in result in seperat sheet
  validation_runner.py   # ties together the other modules into single run_and_export function
  agent_tool.py          # tool schema + handler for an LLM agent framework
  __init__.py

groq_agent.py            # connects the tools to an LLM via Groq's API (OpenAI-compatible)
streamlit_app.py         # chat UI for interacting with the agent
requirements.txt
screenshots/              # see Screenshots section below
```

## Modules

### `db_tools/` — read-only database access

The database side is protected by three independent layers. Any one of
them failing shouldn't be enough to cause a write:

1. **Postgres role (`llm_readonly`)** — the actual backstop, applied
   directly in RDS, not in application code:
   ```sql
   CREATE ROLE llm_readonly WITH LOGIN PASSWORD '...';
   GRANT CONNECT ON DATABASE source_target_db TO llm_readonly;
   GRANT USAGE ON SCHEMA source_schema TO llm_readonly;
   GRANT USAGE ON SCHEMA target_schema TO llm_readonly;
   GRANT SELECT ON ALL TABLES IN SCHEMA source_schema TO llm_readonly;
   GRANT SELECT ON ALL TABLES IN SCHEMA target_schema TO llm_readonly;
   ALTER DEFAULT PRIVILEGES IN SCHEMA source_schema GRANT SELECT ON TABLES TO llm_readonly;
   ALTER DEFAULT PRIVILEGES IN SCHEMA target_schema GRANT SELECT ON TABLES TO llm_readonly;
   ALTER ROLE llm_readonly SET statement_timeout = '15s';
   ```
   This role physically cannot run `INSERT`/`UPDATE`/`DELETE`/DDL, regardless of
   what SQL text reaches it.
2. **`sql_guard.py`** — application-level validation before any query
   reaches Postgres: parses the SQL with `sqlparse`, rejects anything that
   isn't a single `SELECT`/`WITH ... SELECT` statement, rejects known
   DDL/DML keywords anywhere in the statement (not just substring
   matching — actual token-type checks), and caps/injects a `LIMIT` so a
   forgotten or runaway query can't flood memory or context.
3. **`db_pool.py`** — every connection checked out of the pool is
   re-hardened at the session level: `SET default_transaction_read_only =
   on` and `SET statement_timeout`, independent of the role-level
   settings. Connections that error out mid-query are discarded rather
   than returned to the pool, so one bad connection can't poison the next
   request.

`query_executor.py` ties these together (validate → execute → audit log)
and `config.py` loads credentials from AWS Secrets Manager in production
or environment variables locally, cached per-process.

### `script_tools/` — SQL validation script writer

Different threat model from `db_tools/`: nothing here touches the
database. The risk is entirely filesystem-level.

1. **`script_guard.py`** — filenames are restricted to an allowlist regex
   (letters, numbers, underscores, hyphens, and a mandatory `.sql`
   extension — no path separators, no `..` traversal), and the resolved
   absolute path is independently re-checked to confirm it's still inside
   the sandboxed `generated_sql_scripts/` directory before anything
   touches disk. SQL content is re-validated as SELECT-only, reusing the
   same checks from `db_tools/sql_guard.py`, so a "validation script"
   can't itself become a DROP/DELETE payload sitting on disk.
2. **`script_writer.py`** — never silently overwrites an existing file
   unless `overwrite=True` is explicitly passed. Every generated file gets
   a metadata header (who generated it, when) for traceability.

### `results_tools/` — SQL validation script executor + excel report writer.

The risk here involves both running scripts and then writing files.
(database + filesystem-level).
Reusing validations from both db_tools and script_tools

1. **`results_guard.py`** — filenames are restricted to an allowlist regex
   (letters, numbers, underscores, hyphens, and a mandatory `.xlsx`
   extension — no path separators, no `..` traversal), and the resolved
   absolute path is independently re-checked to confirm it's still inside
   the sandboxed `validation_results/` directory before anything
   touches disk. 
2. **`script_runner.py`** — reuses `_validate_filename` from `script_tools`
    to verify that sql script is within sandbox. splits the script into 
    sql statements that are executed by reusing the `run_agent_query` from
    `db_tools` 
3. **`excel_writer.py`** - writes the results of the execution of sql
    script into a excel validation report using pandas and openpyxl.
    each sql statement execution result is written in a sperate sheet
    and the name of sheet is determined by the tag `--check: <tag-name>`

### `groq_agent.py` — LLM orchestration

- **Local tool calling**: Groq's API never touches the database or
  filesystem — it only sees the two tool schemas and decides when to call
  them. This file converts the Anthropic-shape schemas from
  `db_tools`/`script_tools` into the OpenAI/Groq-shape schema and runs the
  request → tool call → tool result → response loop, capped at
  `MAX_TOOL_ITERATIONS` so a confused model can't loop forever.
- **Session memory**: an in-memory dict keyed by `session_id`, storing the
  full message history for that conversation. This is what lets the agent
  remember, three messages later, which tables it already inspected and
  which natural keys it proposed — required for the confirmation
  checkpoint below to actually work across turns. Known limitation:
  process-local only (lost on restart, doesn't scale across multiple
  server replicas), and the full history is replayed to the model on
  every call with no trimming, so a very long session will eventually hit
  Groq's context length limit.
- **Enforced workflow**: the system prompt requires the model to (1)
  confirm the source/target tables, (2) inspect their schemas via
  `query_database`, (3) identify candidate natural keys and audit columns
  to exclude, (4) generate and save the validation script, (5) execute the
  validation script and write the results into an excel file as validation report.


### `streamlit_app.py` — chat UI

- One `session_id` (UUID) per browser tab, mapped 1:1 onto `groq_agent`'s
  memory, so multiple people using the app at once get fully isolated
  conversations.
- Every assistant turn shows an expandable "🔧 tool calls this turn"
  panel with the exact arguments and results — lets you verify what the
  agent actually queried, rather than trusting its summary.
- A sidebar "Reset conversation" button wired to `groq_agent.reset_session()`.

## Setup

```bash
pip install -r requirements.txt
```

Create a `.env` file in the project root (loaded automatically via
`python-dotenv`) — or set these as real environment variables if you
prefer:

```bash
DB_HOST=your-rds-endpoint.rds.amazonaws.com
DB_PORT=5432
DB_NAME=source_target_db
DB_USER=llm_readonly
DB_PASSWORD=your_password
DB_SSLMODE=require

GROQ_API_KEY=your_groq_api_key

VALIDATION_SCRIPTS_DIR=generated_sql_scripts   # optional, defaults to this
```

For production, set `DB_SECRET_ARN` instead of the `DB_*` variables to
pull credentials from AWS Secrets Manager.

## Usage

**Chat UI:**
```bash
streamlit run streamlit_app.py
```
Then go to `http://localhost:8501` if your browser doesn't open automatically.

**Command line:**
```bash
python groq_agent.py
```
Type `reset` at any point to clear the conversation and start a new task.

**Github Copilot Agent:**
  - Open copilot Chat
  - select the SQL Data Validation Agent
  - Now give the prompt and let the agent work

## Screenshots

| | |
|---|---|
| ![Github Copilot Agent Interface](screenshots/screenshot_copilot.png) *Results of validation agent inside github copilot* | ![Streamlit Chat Interface](screenshots/screenshot_streamlit.png) *Requesting a validation script for a source/target table pair* |

