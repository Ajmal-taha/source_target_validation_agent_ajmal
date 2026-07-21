"""
Static validation of LLM-generated SQL before it ever reaches RDS.

This is layer 2 of the defense (see module docstring in db_pool.py for
layer 3, and the CREATE ROLE grants for layer 1 — which is the real
backstop). This module exists to fail fast with a clear error message
for the agent to react to, not to be the sole line of defense.
"""
import re

import sqlparse
from sqlparse.sql import Statement, Comment
from sqlparse.tokens import DDL, DML, Keyword # these are the token types of sql

MAX_QUERY_LENGTH = 5_000 # limit on the number of character in query
DEFAULT_ROW_LIMIT = 50 # default limit to number of rows fetched
MAX_ROW_LIMIT = 5_000 # hard limit to number of rows fetched

# keywords that are blocked (only allowing select / with ... select stmts)
_BLOCKED_KEYWORDS = {
    "INSERT", "UPDATE", "DELETE", "DROP", "ALTER", "TRUNCATE",
    "GRANT", "REVOKE", "CREATE", "COPY", "CALL", "DO", "VACUUM",
    "REFRESH", "MERGE", "EXECUTE", "SET",
}

# custom error to be thrown when the llm generated query is rejected
class QueryRejected(ValueError):
    """Raised when agent-generated SQL fails validation."""


def validate_and_prepare(raw_sql: str) -> str:
    """
    Validate raw_sql is a single, safe SELECT statement and return a
    LIMIT-capped version of it if it's not already. Raises QueryRejected otherwise.
    """
    sql = raw_sql.strip().rstrip(";")

    if not sql:
        raise QueryRejected("Empty query.")
    if len(sql) > MAX_QUERY_LENGTH:
        raise QueryRejected(f"Query exceeds max length of {MAX_QUERY_LENGTH} chars.")

    # parsing sql query to tokenize it
    statements = sqlparse.parse(sql)
    if len(statements) != 1:
        # query rejected: more than one sql stmt identified
        raise QueryRejected("Only a single SQL statement is allowed per call (no ';' stacking).")

    stmt = statements[0]
    _assert_is_select(stmt)
    _assert_no_blocked_keywords(stmt)

    return _enforce_row_limit(sql)


def _assert_is_select(stmt: Statement) -> None:
    """
    Checks if the given sql statement (stmt: which is a result of parsing one sql string) 
        is a select statment
    if NO: raises query exception: not an select or with ... select statement
    else: Do nothing
    """

    # generates the first meaningful token inside the sql parsed stmt
    # a meaningful token here refers to a token that is NOT whitespace and NOT a comment
    # the next(generator, default) here pulls the tokens one by one as per request
    first_meaningful = next(
        # collect all tokens that are NOT whitespace and NOT comment
        (t for t in stmt.tokens if not _is_ignorable(t)),
        None,
    )

    # case when the sql query is not parsed or empty
    if first_meaningful is None:
        raise QueryRejected("Could not parse query.")

    # text now contains the first meaningful token as returned by the generator

    text = first_meaningful.value.upper()
    if not (text.startswith("SELECT") or text.startswith("WITH")):
        # if the first token is not SELECT or WITH then reject query.
        raise QueryRejected("Only SELECT (or WITH ... SELECT) statements are allowed.")
    
def _is_ignorable(token) -> bool:
    """
    True for whitespace and comments, whether sqlparse represents the
    comment as a composite sqlparse.sql.Comment object (ttype=None — this
    is what a leading '-- ...' or '/* ... */' comment actually parses as)
    or, in some contexts, as a plain token whose ttype falls under the
    Comment token-type hierarchy.
    """
    if token.is_whitespace:
        return True
    if isinstance(token, Comment):
        return True
    if token.ttype is not None and token.ttype in sqlparse.tokens.Comment:
        return True
    return False


def _assert_no_blocked_keywords(stmt: Statement) -> None:
    """
    Checks if the given sql statement (stmt) contains a blocked keyword
    if YES: raises query exception: Disallowed keyword detected
    else: Do nothing
    """

    # looping through each token
    for token in stmt.flatten():
        # if token type found to be DDL, DML or a keyword
        if token.ttype in (DDL, DML, Keyword):
            value = token.value.upper()
            # check if the token is a blocked keyword
            if value in _BLOCKED_KEYWORDS:
                raise QueryRejected(f"Disallowed keyword detected: {value}")


def _enforce_row_limit(sql: str) -> str:
    """
    Cap result size so a runaway query can't blow up memory or flood the
    agent's context window. Caps an existing LIMIT, or appends a default one.
    """

    # matching the sql statement with regex to check whether it contains
    match = re.search(r"\bLIMIT\s+(\d+)\b", sql, flags=re.IGNORECASE)

    r"""
    Break down the pattern \bLIMIT\s+(\d+)\b:

    1. \b — a "word boundary." Makes sure we match the whole word LIMIT, not a substring inside something like MYLIMIT_COLUMN.
    2. LIMIT — literal text. Combined with flags=re.IGNORECASE, this matches LIMIT, limit, Limit, etc.
    3. \s+ — one or more whitespace characters (the space(s) between LIMIT and the number).
    4. (\d+) — one or more digits, captured in a group. The parentheses are what make this a "capture group" 
        — \d+ alone would just match the digits, but wrapping it in () lets us pull that specific chunk out afterward via .group(1).
    5. \b — another word boundary.
    """

    
    if match:
        # LIMIT is found in  sql
        # extract the limit number
        limit_number = int(match.group(1))
        if limit_number > MAX_ROW_LIMIT:
            #limit number exceeds the MAX_ROW_LIMIT threshold
            # remove the limit_number and replace it with MAX_ROW_LIMIT
            sql = sql[: match.start(1)] + str(MAX_ROW_LIMIT) + sql[match.end(1):]
        return sql
    
    # LIMIT os not found in sql, so add one at last with DEFAULT_ROW_LIMIT
    return f"{sql}\nLIMIT {DEFAULT_ROW_LIMIT}"


