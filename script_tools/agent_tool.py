# --- Tool schema + handler, same shape as agent_tool.py's query_database tool ---

from .script_writer import write_validation_script

"""
This TOOL schema definition is suited to Anthropic's api.
must be converted later to suit the ai used. ex: openAI.
"""
TOOL_SCHEMA = {
    "name": "write_validation_script",
    "description": (
        "Write a SQL validation script (SELECT-only) to a file on disk for "
        "later review or execution. Cannot write anywhere outside the "
        "designated scripts folder, and cannot contain INSERT/UPDATE/DELETE/"
        "DDL statements. Will not overwrite an existing file unless "
        "overwrite is explicitly set to true."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "filename": {
                "type": "string",
                "description": "Filename ending in .sql, e.g. 'check_orders_nulls.sql'. No folders.",
            },
            "sql_content": {
                "type": "string",
                "description": "One or more SELECT statements making up the validation script.",
            },
            "overwrite": {
                "type": "boolean",
                "description": "Set true to replace an existing file with the same name. Defaults to false.",
            },
        },
        "required": ["filename", "sql_content"],
    },
}


def handle_tool_call(tool_input: dict, *, session_id: str) -> dict:
    """
    handling the tool call by executing it
    - returnung the errrors if any
    - else returning the write path/ file path, and the no. of bytes written
    """
    result = write_validation_script(
        tool_input["filename"],
        tool_input["sql_content"],
        requested_by=session_id,
        overwrite=tool_input.get("overwrite", False),
    )
    if not result.success:
        return {"error": result.error}
    return {"path": result.path, "bytes_written": result.bytes_written}