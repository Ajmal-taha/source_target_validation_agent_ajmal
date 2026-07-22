"""
Reads a .sql file that was already written via script_tools.write_validation_script,
splits it into individual statements, and executes each one through the
existing read-only pipeline in db_tools (query_executor.run_agent_query) —
so every statement still passes through sql_guard's SELECT-only validation,
the read-only session hardening in db_pool, and the 15s statement_timeout.

This module adds NO new database privileges or trust — it only adds the
"read the file back and run what's in it" step. The file itself is only
ever readable from script_tools' own sandboxed output directory, so this
can't be pointed at an arbitrary path.
"""
import re
from dataclasses import dataclass, field
from typing import List, Optional

import sqlparse

from db_tools.query_executor import run_agent_query
from script_tools.script_guard import ScriptRejected, _validate_filename

MAX_STATEMENTS_PER_SCRIPT = 20  # guard against a runaway script taking forever to execute

# regex used to generated excel sheet label. trying to match --check: "purpose"
_LABEL_PATTERN = re.compile(r"^--\s*check:\s*(.+)$", re.IGNORECASE | re.MULTILINE)

# a regex to match unsafe chars for a sheet name
_UNSAFE_SHEET_CHARS = re.compile(r"[\[\]:\*\?/\\]")

# a marker that denotes the end of header comment inside the sql script
# this header was inserted by script_writer
_HEADER_END_MARKER = "-- ---- end header ----"


@dataclass
class StatementResult:
    """
    a dataclass to store the result of execution of a sql statement
        -label: label for sheet name(generated based on query)
        -sql: the sql statement executed
        -success: flag to state the execution was success
        -columns: list of columns fetched
        -rows: lits of rows fetched
        -row_count: count of the rows fetched
        -duration: execution time
        -error: string containing error message(if any)
    """
    label: str
    sql: str
    success: bool
    columns: List[str] = field(default_factory=list)
    rows: List[tuple] = field(default_factory=list)
    row_count: int = 0
    duration_ms: int = 0
    error: Optional[str] = None

@dataclass
class ScriptRunResult:
    """
    a dataclass to store the result of executing a sql script(can contain multiple sql statements)
        -success: flag to denote execution was success
        -script_filename: filename of the script
        -statements: list of the sql statements execution results
        -error: string containing error message(if any)
    """
    success: bool
    script_filename: str = ""
    statements: List[StatementResult] = field(default_factory=list)
    error: Optional[str] = None


def run_script(script_filename: str, *, requested_by: str = "agent") -> ScriptRunResult:
    """
    Read script_filename (from script_tools' sandboxed output dir), run
    each statement in it, and return per-statement results.
    """
    try:
        target_path = _validate_filename(script_filename)
    except ScriptRejected as e:
        return ScriptRunResult(success=False, error=str(e))

    if not target_path.exists():
        return ScriptRunResult(
            success=False,
            error=f"Script '{script_filename}' does not exist. Write it first with write_validation_script.",
        )

    # reading raw text from the .sql file
    raw_text = target_path.read_text(encoding="utf-8")
    # splits individual statements inside the script
    statement_texts = _split_statements(raw_text)

   # verifying the count of sql statements
    if not statement_texts:
        return ScriptRunResult(success=False, error="No executable SQL statements found in script.")
    if len(statement_texts) > MAX_STATEMENTS_PER_SCRIPT:
        return ScriptRunResult(
            success=False,
            error=f"Script has {len(statement_texts)} statements, exceeding the max of {MAX_STATEMENTS_PER_SCRIPT}.",
        )

    # executing each statment individually
    results = []
    for i, stmt_text in enumerate(statement_texts, start=1):
        label = _extract_label(stmt_text, i)
        query_result = run_agent_query(stmt_text, requested_by=requested_by)
        results.append(
            StatementResult(
                label=label,
                sql=stmt_text,
                success=query_result.success,
                columns=query_result.columns,
                rows=query_result.rows,
                row_count=query_result.row_count,
                duration_ms=query_result.duration_ms,
                error=query_result.error,
            )
        )
    # aggregating all statements execution results and returning
    return ScriptRunResult(success=True, script_filename=script_filename, statements=results)





def _split_statements(sql_text: str) -> List[str]:
    """
    Strip the metadata header script_writer.py adds, then split the
    remainder into individual statements.

    script_writer._with_header always ends its header with an explicit
    marker line (_HEADER_END_MARKER) followed by a blank line — we look
    for that exact marker rather than heuristically guessing where
    comments stop, so a '-- check: ...' label placed on the FIRST
    statement doesn't get mistaken for part of the header and stripped
    along with it. Falls back to "no header found, use the whole file"
    for a .sql file that wasn't produced by write_validation_script.
    """
    lines = sql_text.splitlines()
    marker_idx = next((i for i, line in enumerate(lines) if line.strip() == _HEADER_END_MARKER), None)

    if marker_idx is not None:
        idx = marker_idx + 1
        if idx < len(lines) and lines[idx].strip() == "":
            idx += 1  # consume the single blank separator line after the marker
    else:
        idx = 0

    body = "\n".join(lines[idx:])

    parsed = [s for s in sqlparse.parse(body) if s.tokens]
    texts = [str(s).strip() for s in parsed]
    return [t for t in texts if t]


def _extract_label(statement_text: str, index: int) -> str:
    """
    extracts and generate a lable
    from sql statment that can be used as
    sheet name for the excel sheet.
    """
    # searches for pattern "-- check:[purpose]" to generate sheet label
    match = _LABEL_PATTERN.search(statement_text)
    if match:
        # replaces any chars that are unsafe for sheet name are replaced with underscore(_)
        label = _UNSAFE_SHEET_CHARS.sub("_", match.group(1).strip())[:31]
        if label:
            return label
    # if no match 
    return f"Check_{index}"
