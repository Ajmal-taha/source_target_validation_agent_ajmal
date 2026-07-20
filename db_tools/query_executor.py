"""
The actual function an AI agent framework calls to query the database.
errors are handled custom, to give ai agent an understanding of the error.
"""
import hashlib
import logging
import time
from dataclasses import dataclass, field
from typing import Any, List, Optional, Tuple

import psycopg2

# to get connection from a pool of database connections
from .db_pool import get_connection
# for validating and preparing sql query
from .sql_guard import QueryRejected, validate_and_prepare

logger = logging.getLogger(__name__)
# Point this at its own handler/CloudWatch log group in prod — you want
# every query an agent ever ran to be searchable independently of app logs.
audit_logger = logging.getLogger("db_tool.audit")


@dataclass
class QueryResult:
    """"
    A data class to hold query results
        - success: whether the query executed with success(True) or failure/errors(False)
        - columns: list of column names
        - rows: list of rows fetched
        - row_count: the count of rows returned(int)
        - duration: query execution duration
        - error: error encountered(if any)
    """
    success: bool
    columns: List[str] = field(default_factory=list)
    rows: List[Tuple[Any, ...]] = field(default_factory=list)
    row_count: int = 0
    duration_ms: int = 0
    error: Optional[str] = None


def run_agent_query(raw_sql: str, *, requested_by: str = "agent") -> QueryResult:
    """
    Validate and execute LLM-generated SQL against database(postgresql).

    `requested_by` is a free-text tag (agent name, session id, end-user id)
    used purely for audit logging — pass whatever identifier your agent
    framework gives you for the current run.
    """
    # recording execution start time
    start = time.monotonic()
    # generating query hash to track each query uniquely
    query_hash = hashlib.sha256(raw_sql.encode()).hexdigest()[:12]

    try:
        # from sql_guard module: used to validate sql(readonly[select] + single statement + limit capped)
        safe_sql = validate_and_prepare(raw_sql)
    except QueryRejected as e:
        # log the error as warning.
        audit_logger.warning(
            "query_rejected",
            extra={"query_hash": query_hash, "requested_by": requested_by, "reason": str(e)},
        )
        # return the query results as failed with error
        return QueryResult(success=False, error=str(e))

    try:
        with get_connection() as conn:
            with conn.cursor() as cur:
                # executing the sql query
                cur.execute(safe_sql)
                # getting the column names
                columns = [desc[0] for desc in cur.description] if cur.description else []
                # getting the rows fetched
                rows = cur.fetchall()

        # calculating the query execution time
        duration_ms = int((time.monotonic() - start) * 1000)
        # logging the info
        audit_logger.info(
            "query_executed",
            extra={
                "query_hash": query_hash,
                "requested_by": requested_by,
                "duration_ms": duration_ms,
                "row_count": len(rows),
            },
        )
        # returning the result of successful query
        return QueryResult(
            success=True, columns=columns, rows=rows, row_count=len(rows), duration_ms=duration_ms
        )

    except psycopg2.errors.QueryCanceled:
        # fires when statement_timeout is hit 
        audit_logger.warning(
            "query_timeout", extra={"query_hash": query_hash, "requested_by": requested_by}
        )
        # returns the query result as failed with error: timeout error
        return QueryResult(success=False, error="Query exceeded the 15s timeout and was canceled.")

    except psycopg2.Error as e:
        # fires when there is an postgresql / unkown error
        audit_logger.error(
            "query_failed",
            extra={"query_hash": query_hash, "requested_by": requested_by, "error": str(e)},
        )
        # returns the query result as failed with error: Database error
        return QueryResult(success=False, error=f"Database error ({e.pgcode or 'unknown'})")
