"""
expose run_agent_query as a tool an LLM agent can call.

This schema shape matches Anthropic's tool_use / MCP tool format.
"""
from typing import Any, Dict

# the main query runner - run_agent_query
from .query_executor import run_agent_query

# defining the tool schema
# a tool schema gives the metadata/information about the tool.
# what the tool does, expects as input, and returns as output
TOOL_SCHEMA = {
    "name": "query_database", # tool name
    # tool description
    "description": ( 
        """Run a read-only SQL SELECT query against source_schema and 
        target_schema. Only SELECT (or WITH ... SELECT) statements are 
        permitted — no writes, no DDL. Results are capped at 500 rows 
        unless a smaller LIMIT is specified."""
    ),
    # define input schema
    "input_schema": {
        # input type is object(Dict)
        "type": "object",
        "properties": {
            # sql key is passed
            "sql": {
                "type": "string",
                "description": "A single SQL SELECT statement.",
            }
        },
        # the value for sql key is required
        "required": ["sql"],
    },
}


def handle_tool_call(tool_input: Dict[str, Any], *, session_id: str) -> Dict[str, Any]:
    """
    handling the tool call.
    
    """
    result = run_agent_query(tool_input["sql"], requested_by=session_id)
    if not result.success:
        return {"error": result.error}
    return {
        "columns": result.columns,
        "rows": result.rows,
        "row_count": result.row_count,
        "duration_ms": result.duration_ms,
    }
