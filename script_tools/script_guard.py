import logging
import os
import re
from pathlib import Path

import sqlparse

from db_tools.sql_guard import QueryRejected, _assert_is_select, _assert_no_blocked_keywords

logger = logging.getLogger(__name__)
audit_logger = logging.getLogger("db_tool.audit")

# Where scripts get written. Override via env var in prod (e.g. mount a
# dedicated volume) rather than writing into the app's own working directory.
OUTPUT_DIR = Path(os.environ.get("VALIDATION_SCRIPTS_DIR", "./generated_sql_scripts")).resolve()

MAX_SCRIPT_LENGTH = 20_000  # scripts can hold several statements, so this is looser than a single query
# file name must end with .sql
FILENAME_PATTERN = re.compile(r"^[A-Za-z0-9_\-]+\.sql$")


class ScriptRejected(ValueError):
    """Raised when a filename or SQL script fails validation."""


def _validate_filename(filename: str) -> Path:
    """
    Validates the filename of the sql script to be written
    checks:
        - the filename must use only letters, numbers, underscores,hyphens, and end with '.sql'
        - the resolved path must not escape the sandboxed output directory
    """

    if not FILENAME_PATTERN.match(filename):
        raise ScriptRejected(
            "Invalid filename. Use only letters, numbers, underscores, "
            "hyphens, and end with '.sql' — no folders or special characters."
        )

    candidate = (OUTPUT_DIR / filename).resolve()

    # Belt-and-suspenders: even though the regex above already blocks '/'
    # and '..', explicitly confirm the resolved path never escaped the
    # sandbox directory before we let anything touch the filesystem.
    if OUTPUT_DIR not in candidate.parents and candidate != OUTPUT_DIR:
        raise ScriptRejected("Resolved path escapes the sandboxed output directory.")
    if not candidate.is_relative_to(OUTPUT_DIR):
        raise ScriptRejected("Resolved path escapes the sandboxed output directory.")

    return candidate


def _validate_sql_content(sql_content: str) -> None:
    """
    validates the content of the sql scripts : sql_content
    checks:
        - content is empty
        - content exceeds max script length
        - could not parse sql content
        - sql statment wise validation using assert_is_select and assert_no_blocked_keywords
            this checks establishes that the sql statments are read only(SELECT)
    """

    sql_content = sql_content.strip()
    if not sql_content:
        raise ScriptRejected("Script content is empty.")
    if len(sql_content) > MAX_SCRIPT_LENGTH:
        raise ScriptRejected(f"Script exceeds max length of {MAX_SCRIPT_LENGTH} chars.")

    statements = [s for s in sqlparse.parse(sql_content) if s.tokens]
    if not statements:
        raise ScriptRejected("Could not parse any SQL statements from the script.")

    for stmt in statements:
        # Re-using the same per-statement checks sql_guard.py uses for live
        # queries: must start with SELECT/WITH, and no DDL/DML keywords
        # anywhere in the statement. These raise QueryRejected (sql_guard's
        # own exception type) — translate to ScriptRejected so callers of
        # this module only ever need to catch one exception type.
        try:
            _assert_is_select(stmt)
            _assert_no_blocked_keywords(stmt)
        except QueryRejected as e:
            raise ScriptRejected(str(e)) from e