"""
Ties script_runner.py (execute) and excel_writer.py (format) together,
with the same validate -> do -> audit-log shape as db_tools/query_executor.py
and script_tools/script_writer.py.
"""
import logging
from dataclasses import dataclass, field
from typing import List, Optional

from .excel_writer import write_results_to_excel
from .results_guard import ResultsRejected, derive_output_filename, validate_output_filename
from .script_runner import run_script

logger = logging.getLogger(__name__)
audit_logger = logging.getLogger("db_tool.audit")


@dataclass
class RunAndExportResult:
    success: bool
    excel_path: Optional[str] = None
    checks_summary: List[dict] = field(default_factory=list)
    error: Optional[str] = None


def run_and_export(
    script_filename: str,
    *,
    output_filename: Optional[str] = None,
    overwrite: bool = False,
    requested_by: str = "agent",
) -> RunAndExportResult:
    resolved_output_name = output_filename or derive_output_filename(script_filename)

    try:
        output_path = validate_output_filename(resolved_output_name)
    except ResultsRejected as e:
        audit_logger.warning(
            "results_export_rejected",
            extra={"requested_by": requested_by, "script_filename": script_filename, "reason": str(e)},
        )
        return RunAndExportResult(success=False, error=str(e))

    if output_path.exists() and not overwrite:
        msg = f"Results file '{resolved_output_name}' already exists. Pass overwrite=True to replace it."
        audit_logger.warning(
            "results_export_rejected",
            extra={"requested_by": requested_by, "script_filename": script_filename, "reason": "exists"},
        )
        return RunAndExportResult(success=False, error=msg)

    run_result = run_script(script_filename, requested_by=requested_by)
    if not run_result.success:
        audit_logger.warning(
            "script_run_failed",
            extra={"requested_by": requested_by, "script_filename": script_filename, "reason": run_result.error},
        )
        return RunAndExportResult(success=False, error=run_result.error)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    write_results_to_excel(run_result, output_path)

    # Only counts/status go back to the model — not raw row data — so a
    # validation run with many rows doesn't blow up the conversation's
    # context. The human opens the actual .xlsx for the details.
    checks_summary = [
        {
            "check": stmt.label,
            "success": stmt.success,
            "row_count": stmt.row_count,
            "error": stmt.error,
        }
        for stmt in run_result.statements
    ]

    audit_logger.info(
        "results_exported",
        extra={
            "requested_by": requested_by,
            "script_filename": script_filename,
            "output_path": str(output_path),
            "checks": len(checks_summary),
        },
    )
    return RunAndExportResult(success=True, excel_path=str(output_path), checks_summary=checks_summary)
