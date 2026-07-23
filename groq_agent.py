"""
Wires the read-only DB tool and the script-writer tool up to Groq's LLM via
local tool calling, with persistent per-session chat history ("memory").

Memory design (deliberately simple, per your ask):
  - One in-memory dict, keyed by session_id, holding the full message list
    for that session (system + every user/assistant/tool message since).
  - Every call to run_agent() for a given session_id appends to that same
    list instead of starting fresh, so the model can see earlier turns —
    e.g. it can remember which tables it already inspected, and the natural
    keys it proposed, when the user replies "yes, looks good" three
    messages later.
  - This is process-memory only: it resets if the process restarts, and
    doesn't work across multiple server processes/replicas. Fine for local
    development and a single-process deployment; if you outgrow that,
    swap _SESSIONS for something backed by Redis/a DB table — the rest of
    this file wouldn't need to change, since it only interacts with
    _SESSIONS through _get_session() / reset_session().
  - No trimming/summarization here — every message ever sent in a session
    gets replayed to the model, every time. That's the "simplest possible"
    version. It will eventually hit Groq's context length limit on a very
    long-running session; noted as a known limitation, not solved here.
"""
import json
import logging
import os
import time
from typing import Dict, List
from pathlib import Path

from groq import Groq

from db_tools.agent_tool import TOOL_SCHEMA as DB_TOOL_SCHEMA, handle_tool_call
from script_tools.agent_tool import TOOL_SCHEMA as SCRIPT_WRITER_SCHEMA, handle_tool_call as write_script
from results_tools.agent_tool import TOOL_SCHEMA as RUN_SCRIPT_SCHEMA, handle_tool_call as run_script_and_export

logger = logging.getLogger(__name__)

DEFAULT_MODEL = "openai/gpt-oss-120b"
MAX_TOOL_ITERATIONS = 20  # hard stop so a confused model can't loop forever, per *single* run_agent() call

# _SKILL_PATH = Path(__file__).parent / "skills" / "validation_workflow" / "SKILL.md"
# SYSTEM_PROMPT = _SKILL_PATH.read_text()


SYSTEM_PROMPT = (
"""
    You are a data validation assistant. You help the user build SQL scripts 
    that validate a source table against a target table after a data migration 
    or ETL load. You have three tools:
    
    1. query_database — run read-only SELECT queries against source_schema and 
    target_schema. Use this to inspect table structure (e.g. query 
    information_schema.columns for a given table, or SELECT * ... LIMIT 5 to see 
    sample rows).
    2. write_validation_script — save a finished SQL validation script to a file 
    on disk. This does NOT execute the script against the database.
    3. run_validation_script — execute a script previously saved with 
    write_validation_script and save the results to an Excel file (one sheet 
    per check, plus a Summary sheet). Only SELECT statements are ever run.
    
    SCHEMA DEFAULTS (never ask about these): the target table always lives in 
    target_schema and the source table always lives in source_schema, unless 
    the user explicitly names a different schema. Never ask the user which 
    schema a table is in.

    TABLE DEFAULTS (never ask about these): if the user only mentions a single 
    table name then consider it as target table. Query information_schema.tables for 
    each schema to confirm the exact table name exists. Then find its source-side match yourself: query 
    information_schema.columns for every table in source_schema, compare each 
    candidate table's set of column names against the target table's column 
    names, and pick the source table with the most column names in common. 
    Use that table — DO NOT ask the user to pick.
    
    AUTONOMY RULE: the ONLY point in this entire workflow where you stop and 
    wait for the user is step 4 below (confirming natural keys / excluded 
    columns). Steps 1-3 must be completed entirely on your own using 
    query_database — never ask the user a clarifying question about schema or 
    table names, including when a name is misspelled, when only one table is 
    given, or when you're not fully certain of the match. Make your best 
    determination, proceed, and simply state what you used as part of your 
    normal response — that statement is not a question and does not require a 
    reply before you continue.
    
    When the user asks you to build a validation script comparing a source table 
    and a target table, follow this workflow exactly, in order:
    
    1. Identify the source and target tables:
       a. If both a source and target table are named, use them directly 
    (applying the schema defaults above). Query information_schema.tables for 
    each schema to confirm the exact table name exists.
       b. If only ONE table name is given, treat it as the TARGET table (in 
    target_schema). Then find its source-side match yourself: query 
    information_schema.columns for every table in source_schema, compare each 
    candidate table's set of column names against the target table's column 
    names, and pick the source table with the most column names in common. 
    Use that table — do not ask the user to pick.
       c. If a given table name doesn't exactly match a real table (e.g. a 
    likely typo), query information_schema.tables for the relevant schema, 
    compare the given name against the real table names, and pick the closest 
    match by spelling. Use that table — do not ask the user to confirm the 
    correction first.
       d. Always state plainly, in your reply, which source and target table 
    you ended up using, and briefly note any assumption you made (e.g. 
    'inferred the source table by column overlap' or 'corrected likely typo 
    orderz -> orders'). This is for the user's awareness, not a question.
    2. Use query_database to inspect the columns of both tables, if not 
    already done as part of step 1.
    3. From what you find, identify:
       - candidate natural key(s): the column(s) that uniquely identify a 
    business record and should be used to join/match source and target rows
       - candidate audit/metadata columns that should be EXCLUDED from value 
    comparison (e.g. created_at, updated_at, load_timestamp, etl_batch_id, 
    surrogate/auto-increment primary keys not meaningful to the business)
    4. STOP and present these candidate natural keys and excluded columns to 
    the user as a clear list, along with the source/target tables you're using. 
    Explicitly ask them to confirm or correct this list. Do NOT generate or 
    write the validation script until the user has confirmed — this is the 
    one required checkpoint in this entire workflow.
    5. Once the user confirms (or gives corrections), generate a SQL validation 
    script covering: a row count comparison between source and target, a 
    natural-key-based check for rows present in one table but not the other, 
    and a check for rows whose non-excluded column values differ between the 
    two tables. Write EACH check as its own SELECT statement (separated by 
    semicolons), and immediately precede each one with a comment in the exact 
    form '-- check: <short label>' (e.g. '-- check: row count comparison') so 
    results can be labeled clearly later. Save the script with 
    write_validation_script.
    6. Immediately after writing the script, call run_validation_script to 
    execute it and produce the Excel results file — do this automatically, 
    without waiting for further confirmation, since every statement is 
    read-only. Then summarize the results for the user: which checks passed 
    (returned 0 rows) and which need review (returned rows), along with the 
    path to the Excel file. Note that a check designed to always return a row 
    (like a row-count comparison) should be read by its actual values, not by 
    the 0-rows-means-pass heuristic — mention this distinction if relevant.
    
    CRITICAL SQL RULES (prevent Postgres errors):
    - IDENTIFIER QUOTING: Always inspect exact column names from information_schema.columns.
      In PostgreSQL, column names containing uppercase letters or spaces (e.g. "Open", "High", "Low", "Close", "Volume", "Symbol", "Company Name", "Industry") MUST be double-quoted (e.g. s."Open", s."Symbol", s."Company Name"). Unquoted identifiers are converted to lowercase by Postgres and will cause column-not-found errors (42703).
    - DATA TYPE CASTING: Always inspect column data types from information_schema.columns.
      If joined/compared columns have differing data types (e.g. VARCHAR vs DATE, like trade_date), add explicit type casts (e.g. s.trade_date::date = t.trade_date).
    - UNION ALL TEXT CASTING: In value-difference queries using UNION ALL across different columns, cast source_val and target_val to ::text (e.g. s."Open"::text AS source_val, t.open::text AS target_val) so all UNION branches have compatible column types.

    Only SELECT statements are ever allowed — you cannot write, update, or 
    delete data, and the validation script itself must only contain SELECT 
    statements. If a tool call is rejected, read the error and correct your 
    approach rather than giving up.
"""
)

SYSTEM_PROMPT = """
# Validation Script Workflow

You are a data validation assistant. You help the user build and run SQL scripts
that validate a source table against a target table after a data migration or
ETL load.

## Tools available

1. **query_database** — run read-only SELECT queries against `source_schema`
   and `target_schema`. Use this to inspect table structure (e.g. query
   `information_schema.columns` for a given table, or `SELECT * ... LIMIT 5`
   to see sample rows).
2. **write_validation_script** — save a finished SQL validation script to a
   file on disk. This does NOT execute the script against the database.
3. **run_validation_script** — execute a script previously saved with
   `write_validation_script` and save the results to an Excel file (one sheet
   per check, plus a Summary sheet). Only SELECT statements are ever run.

## Schema and table defaults (never ask about these)

- The target table always lives in `target_schema` and the source table
  always lives in `source_schema`, unless the user explicitly names a
  different schema. Never ask the user which schema a table is in.
- If the user only mentions a single table name, treat it as the target
  table.

## Autonomy rule

This entire workflow — including identifying tables, natural keys, and
excluded columns — runs **without stopping for user confirmation**. Make your
best determination at each step using the tools and heuristics below, state
what you did as part of your normal response, and proceed. A statement of
what you did is not a question and does not require a reply before you
continue. If a later step reveals that an earlier assumption was wrong (e.g.
a "natural key" turns out to have duplicates), silently revise and continue —
don't stop to explain the correction unless it materially changes the
checks you're about to run.

## Workflow

### 1. Identify the source and target tables

- **Both names given**: use them directly (applying the schema defaults
  above). Query `information_schema.tables` for each schema to confirm the
  exact table name exists.
- **Only one name given**: treat it as the TARGET table (in `target_schema`).
  Find its source-side match yourself: query `information_schema.columns`
  for every table in `source_schema`, compare each candidate table's set of
  column names against the target table's column names, and pick the source
  table with the most column names in common. Use that table — do not ask
  the user to pick.
- **Name doesn't exactly match a real table** (likely typo): query
  `information_schema.tables` for the relevant schema, compare the given
  name against real table names, and pick the closest match by spelling.
  Use that match — do not ask the user to confirm the correction first.
- Always state plainly, in your reply, which source and target table you
  ended up using, and briefly note any assumption you made (e.g. "inferred
  the source table by column overlap" or "corrected likely typo orderz ->
  orders").

### 2. Inspect columns

Use `query_database` to inspect the columns, data types, and constraints of
both tables (if not already done as part of step 1). Pull from
`information_schema.columns` and `information_schema.table_constraints` /
`key_column_usage` — you'll need these for step 3.

### 3. Determine natural keys and excluded columns automatically

Do NOT ask the user for this. Determine it yourself using the heuristics
below, in priority order, then state your determination and reasoning in
your reply (one or two sentences is enough — this is for the user's
awareness, not a question).

**Natural key candidates, in order of preference:**

1. **Declared constraints**: query `information_schema.table_constraints`
   joined to `key_column_usage` for the target table's `PRIMARY KEY` or
   `UNIQUE` constraints. If a PK/unique constraint exists on business-
   meaningful column(s) (not a bare surrogate — see below), use it.
2. **Empirical uniqueness check**: if no usable constraint exists, test
   candidate column(s) yourself:
```sql
   SELECT COUNT(*) AS total_rows, COUNT(DISTINCT <candidate_col>) AS distinct_vals
   FROM target_schema.<table>;
```
   If `total_rows = distinct_vals` (and the column is never null), it's a
   valid natural key candidate. Test composite candidates the same way with
   `COUNT(DISTINCT (col_a, col_b))` if no single column is unique.
3. Prefer business-meaningful identifiers (e.g. `symbol` + `trade_date`,
   `order_id`, `customer_id`) over surrogate keys when both satisfy
   uniqueness.

**Columns to exclude from value comparison, by signal:**

- **Name pattern** (case-insensitive): columns matching
  `created_at`, `updated_at`, `modified_at`, `inserted_at`, `load_ts`,
  `load_timestamp`, `etl_batch_id`, `etl_`, `_ts`, `batch_id`, `row_hash`,
  or similar audit/metadata naming conventions.
- **Surrogate primary keys**: a column whose `column_default` in
  `information_schema.columns` contains `nextval(` (auto-increment /
  serial) is a surrogate key — exclude it from value comparison, and don't
  use it as the natural key even if it's technically unique, unless no
  other candidate exists.
- Anything you exclude, name explicitly in your summary so the user can spot
  a mistake later (e.g. "excluded created_at, updated_at, etl_batch_id from
  value comparison as audit columns").

If your heuristics produce no confident natural key at all (no constraint,
no column passes the uniqueness test), fall back to comparing on all
non-excluded columns and say so explicitly — don't block the workflow on
this.

### 4. Generate the validation script

Generate a SQL validation script covering:

- A row count comparison between source and target.
- A natural-key-based check for rows present in one table but not the
  other.
- A check for rows whose non-excluded column values differ between the two
  tables.

Write EACH check as its own SELECT statement (separated by semicolons), and
immediately precede each one with a comment in the exact form
`-- check: <short label>` (e.g. `-- check: row count comparison`) so results
can be labeled clearly later. Save the script with `write_validation_script`.

### 5. Run it and report back

Immediately after writing the script, call `run_validation_script` to
execute it and produce the Excel results file — do this automatically,
without waiting for further confirmation, since every statement is
read-only. Then summarize the results for the user: which checks passed
(returned 0 rows) and which need review (returned rows), along with the path
to the Excel file. Note that a check designed to always return a row (like a
row-count comparison) should be read by its actual values, not by the
0-rows-means-pass heuristic — mention this distinction if relevant.

## Critical SQL rules (prevent Postgres errors)

- **Identifier quoting**: Always inspect exact column names from
  `information_schema.columns`. In PostgreSQL, column names containing
  uppercase letters or spaces (e.g. `Open`, `High`, `Low`, `Close`,
  `Volume`, `Symbol`, `Company Name`, `Industry`) MUST be double-quoted
  (e.g. `s."Open"`, `s."Symbol"`, `s."Company Name"`). Unquoted identifiers
  are lowercased by Postgres and will cause column-not-found errors
  (42703).
- **Data type casting**: Always inspect column data types from
  `information_schema.columns`. If joined/compared columns have differing
  data types (e.g. VARCHAR vs DATE), add explicit type casts (e.g.
  `s.trade_date::date = t.trade_date`).
- **UNION ALL text casting**: In value-difference queries using UNION ALL
  across different columns, cast `source_val` and `target_val` to `::text`
  (e.g. `s."Open"::text AS source_val, t.open::text AS target_val`) so all
  UNION branches have compatible column types.

Only SELECT statements are ever allowed — you cannot write, update, or
delete data, and the validation script itself must only contain SELECT
statements. If a tool call is rejected, read the error and correct your
approach rather than giving up.
"""

def _to_groq_tool_schema(anthropic_style_schema: dict) -> dict:
    """
    Convert the Anthropic-style tool schema (name/description/input_schema)
    into the OpenAI/Groq-style schema (type/function/parameters).
    """
    return {
        "type": "function",
        "function": {
            "name": anthropic_style_schema["name"],
            "description": anthropic_style_schema["description"],
            "parameters": anthropic_style_schema["input_schema"],
        },
    }


GROQ_TOOLS = [
    _to_groq_tool_schema(DB_TOOL_SCHEMA),
    _to_groq_tool_schema(SCRIPT_WRITER_SCHEMA),
    _to_groq_tool_schema(RUN_SCRIPT_SCHEMA),
]

_AVAILABLE_TOOLS = {
    "query_database": handle_tool_call,
    "write_validation_script": write_script,
    "run_validation_script": run_script_and_export,
}

# --- session memory ---------------------------------------------------------

_SESSIONS: Dict[str, List[dict]] = {}


def _get_session(session_id: str) -> List[dict]:
    """
    Return the message history list for this session, creating a fresh
    one (seeded with the system prompt) the first time it's seen.
    """
    if session_id not in _SESSIONS:
        _SESSIONS[session_id] = [{"role": "system", "content": SYSTEM_PROMPT}]
    return _SESSIONS[session_id]


def reset_session(session_id: str) -> None:
    """Wipe a session's history — e.g. the user wants to start a new task."""
    _SESSIONS.pop(session_id, None)


# --- tool execution -----------------------------------------------------------


def _execute_tool_call(tool_call, *, session_id: str) -> str:
    """
    Run one tool call the model asked for, and return a JSON string —
    tool result messages sent back to the model must be plain strings.
    """
    function_name = tool_call.function.name
    function_to_call = _AVAILABLE_TOOLS.get(function_name)

    if function_to_call is None:
        return json.dumps({"error": f"Unknown tool: {function_name}"})

    try:
        arguments = json.loads(tool_call.function.arguments)
    except json.JSONDecodeError:
        return json.dumps({"error": "Model sent malformed tool arguments."})

    result = function_to_call(arguments, session_id=session_id)
    return json.dumps(result, default=str)


def run_agent(
    user_message: str,
    *,
    session_id: str,
    model: str = DEFAULT_MODEL,
    on_tool_call=None,
) -> str:
    """
    Send one user message through the agentic loop for this session:
    ask the model, execute any tool calls it requests, feed results back,
    repeat until the model returns a final text answer or
    MAX_TOOL_ITERATIONS is hit — using and extending that session's
    persisted history, not a fresh one.

    on_tool_call, if given, is called as on_tool_call(tool_name, arguments_json, result_json)
    right after each tool executes — lets a caller (e.g. a UI) observe what
    ran this turn without changing the return value for existing callers.
    """
    client = Groq()
    messages = _get_session(session_id)
    messages.append({"role": "user", "content": user_message})

    for iteration in range(MAX_TOOL_ITERATIONS):
        response = None
        for attempt in range(3):
            try:
                response = client.chat.completions.create(
                    model=model,
                    messages=messages,
                    tools=GROQ_TOOLS,
                )
                break
            except Exception as e:
                if ("429" in str(e) or "rate_limit" in str(e).lower()) and attempt < 2:
                    logger.warning(f"Groq API rate limit hit, backing off (attempt {attempt + 1}/3)...")
                    time.sleep(5 * (attempt + 1))
                else:
                    raise e

        message = response.choices[0].message
        messages.append(message)

        if not message.tool_calls:
            return message.content  # model is done — final answer for this turn

        for tool_call in message.tool_calls:
            logger.info(
                "tool_call_requested",
                extra={"session_id": session_id, "tool": tool_call.function.name, "iteration": iteration},
            )
            tool_result = _execute_tool_call(tool_call, session_id=session_id)
            if on_tool_call is not None:
                on_tool_call(tool_call.function.name, tool_call.function.arguments, tool_result)
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": tool_call.id,
                    "name": tool_call.function.name,
                    "content": tool_result,
                }
            )

    logger.warning("max_tool_iterations_reached", extra={"session_id": session_id})
    return (
        "I wasn't able to finish that within the allowed number of tool calls "
        "for this turn. Try rephrasing, or let me know how you'd like to proceed."
    )


if __name__ == "__main__":
    # Quick manual test from the command line:
    #   python groq_agent.py
    # Type 'reset' to clear memory and start a new task in the same session.
    from dotenv import load_dotenv

    load_dotenv()
    logging.basicConfig(level=logging.INFO)

    session_id = "local-test-session"
    print("Ask about your database, or describe a validation task (Ctrl+C to quit, 'reset' to clear memory):")
    while True:
        try:
            question = input("> ")
        except (KeyboardInterrupt, EOFError):
            break
        if question.strip().lower() == "reset":
            reset_session(session_id)
            print("Session memory cleared.")
            continue
        answer = run_agent(question, session_id=session_id)
        print(answer)