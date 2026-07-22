"""
Turns a ScriptRunResult (from script_runner.py) into an .xlsx workbook:
one sheet per validation check, plus a Summary sheet listing every check's
status and row count at a glance.

Pass/fail is a heuristic, not a real judgment: for a validation query written
the standard way (a query that returns rows ONLY when it finds a mismatch),
zero rows returned means nothing to flag. That's noted explicitly in the
Summary sheet rather than presented as a guaranteed pass.
"""
from pathlib import Path

import pandas as pd

from .script_runner import ScriptRunResult


def write_results_to_excel(run_result: ScriptRunResult, output_path: Path) -> None:
    """
    Write results from script execution into an excel file.
    written using pandas.ExcelWriter with openpyxl engine.
    - ScriptRunResult hold the execution results of each statement
    in the script as List[StatementResult].
    - Each statement result is written in a different sheet with name
    as label of the StatementResult.
    """
    # 
    used_sheet_names = {"Summary"}
    # summary data for each statement result
    summary_rows = []

    with pd.ExcelWriter(output_path, engine="openpyxl") as writer:
        for stmt in run_result.statements:
            sheet_name = _unique_sheet_name(stmt.label, used_sheet_names)

            if stmt.success:
                status = "PASS (0 rows returned)" if stmt.row_count == 0 else f"REVIEW ({stmt.row_count} rows returned)"
                df = pd.DataFrame(stmt.rows, columns=stmt.columns) if stmt.rows else pd.DataFrame(columns=stmt.columns)
            else:
                status = f"ERROR: {stmt.error}"
                df = pd.DataFrame([{"error": stmt.error}])

            df.to_excel(writer, sheet_name=sheet_name, index=False)
            # adding the statement result to summary
            summary_rows.append(
                {
                    "Check": stmt.label,
                    "Status": status,
                    "Row Count": stmt.row_count,
                    "Duration (ms)": stmt.duration_ms,
                    "Sheet": sheet_name,
                }
            )

        # writing the summary to excel file
        # Written last so it lands as the first sheet isn't guaranteed by
        # pandas/openpyxl ordering here — reordered below.
        summary_df = pd.DataFrame(summary_rows)
        summary_df.to_excel(writer, sheet_name="Summary", index=False)

        # Move Summary to the front for a better first-open experience.
        writer.book.move_sheet("Summary", offset=-(len(writer.book.sheetnames) - 1))


def _unique_sheet_name(label: str, used: set) -> str:
    """
    generates unique sheet name
    """
    base = (label or "Check")[:31]
    candidate = base
    n = 2
    while candidate in used:
        suffix = f"_{n}"
        candidate = base[: 31 - len(suffix)] + suffix
        n += 1
    used.add(candidate)
    return candidate
