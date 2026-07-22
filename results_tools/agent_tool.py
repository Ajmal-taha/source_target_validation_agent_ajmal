from .validation_runner import run_and_export

TOOL_SCHEMA = {
    "name": "run_validation_script",
    "description": (
        "Execute a validation SQL script that was already written via "
        "write_validation_script, and save the results to an Excel file — "
        "one sheet per check plus a Summary sheet with row counts and a "
        "pass/fail indicator. Only runs scripts that already exist on disk; "
        "cannot execute arbitrary SQL text directly. All statements are "
        "still SELECT-only and read-only, same as query_database."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "script_filename": {
                "type": "string",
                "description": "Filename of the .sql script previously written, e.g. 'orders_check.sql'.",
            },
            "output_filename": {
                "type": "string",
                "description": "Optional .xlsx filename for the results. Defaults to '<script_name>_results.xlsx'.",
            },
            "overwrite": {
                "type": "boolean",
                "description": "Set true to replace an existing results file with the same name. Defaults to false.",
            },
        },
        "required": ["script_filename"],
    },
}


def handle_tool_call(tool_input: dict, *, session_id: str) -> dict:
    """
    handling the tool call by the agent
    """
    result = run_and_export(
        tool_input["script_filename"],
        output_filename=tool_input.get("output_filename"),
        overwrite=tool_input.get("overwrite", False),
        requested_by=session_id,
    )
    if not result.success:
        return {"error": result.error}
    return {"excel_path": result.excel_path, "checks": result.checks_summary}
