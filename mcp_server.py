"""
Exposes the existing db_tools / script_tools / results_tools functions as an
MCP (Model Context Protocol) server, so any MCP-aware client — GitHub
Copilot in VS Code, Claude Desktop, etc. — can call them as tools.

This file adds NO new logic and NO new trust boundary: every guardrail
already built (read-only role, sql_guard, path sandboxing, overwrite
protection) is inherited unchanged, because this just calls straight into
the same handle_tool_call() functions groq_agent.py already uses. This is
purely a protocol adapter — Anthropic/Groq-style tool schema in, MCP
protocol out.

Run manually to sanity-check it starts:
    python mcp_server.py
(it will just sit waiting for an MCP client to connect over stdio — Ctrl+C to exit)
"""
from typing import Optional

from dotenv import load_dotenv
from mcp.server.fastmcp import FastMCP

load_dotenv()  # so DB_HOST/GROQ_API_KEY-style vars are available to this process too

from db_tools.agent_tool import handle_tool_call as _query_database
from script_tools.agent_tool import handle_tool_call as _write_validation_script
from results_tools.agent_tool import handle_tool_call as _run_validation_script

mcp = FastMCP("sql-validation-tools")

_REQUESTED_BY = "vscode-copilot"  # audit-log tag; MCP has no session concept of its own here


@mcp.tool()
def query_database(sql: str) -> dict:
    """
    Run a read-only SQL SELECT query against source_schema or target_schema.
    Only SELECT (or WITH ... SELECT) statements are permitted. Results are
    capped at 500 rows unless a smaller LIMIT is specified.
    """
    return _query_database({"sql": sql}, session_id=_REQUESTED_BY)


@mcp.tool()
def write_validation_script(filename: str, sql_content: str, overwrite: bool = False) -> dict:
    """
    Write a SQL validation script (SELECT-only) to a file on disk for later
    review or execution. Will not overwrite an existing file unless
    overwrite is explicitly set to true.
    """
    return _write_validation_script(
        {"filename": filename, "sql_content": sql_content, "overwrite": overwrite},
        session_id=_REQUESTED_BY,
    )


@mcp.tool()
def run_validation_script(
    script_filename: str,
    output_filename: Optional[str] = None,
    overwrite: bool = False,
) -> dict:
    """
    Execute a validation script previously saved with write_validation_script
    and save the results to an Excel file (one sheet per check, plus a
    Summary sheet with a pass/fail row-count indicator).
    """
    return _run_validation_script(
        {"script_filename": script_filename, "output_filename": output_filename, "overwrite": overwrite},
        session_id=_REQUESTED_BY,
    )


if __name__ == "__main__":
    mcp.run()
