"""
Filesystem guardrails for writing validation-result .xlsx files.

Same threat model and same pattern as script_tools/script_guard.py: nothing
here talks to the database, the risk is purely filesystem-level (writing
outside where it should, or clobbering an existing results file).
"""
import os
import re
from pathlib import Path

RESULTS_DIR = Path(os.environ.get("VALIDATION_RESULTS_DIR", "./validation_results")).resolve()

# regex to match the file name (must end with .xlsx)
FILENAME_PATTERN = re.compile(r"^[A-Za-z0-9_\-]+\.xlsx$")


class ResultsRejected(ValueError):
    """Raised when an output filename/path fails validation."""


def validate_output_filename(filename: str) -> Path:
    """
    Same defense-in-depth pattern as script_guard._validate_filename:
    an allowlist regex (no path separators, no traversal, fixed extension)
    plus an independent resolved-path check confirming the result never
    escaped the sandbox directory.
    """
    if not FILENAME_PATTERN.match(filename):
        raise ResultsRejected(
            "Invalid filename. Use only letters, numbers, underscores, "
            "hyphens, and end with '.xlsx' — no folders or special characters."
        )

    candidate = (RESULTS_DIR / filename).resolve()

    if RESULTS_DIR not in candidate.parents and candidate != RESULTS_DIR:
        raise ResultsRejected("Resolved path escapes the sandboxed results directory.")
    if not candidate.is_relative_to(RESULTS_DIR):
        raise ResultsRejected("Resolved path escapes the sandboxed results directory.")

    return candidate


def derive_output_filename(script_filename: str) -> str:
    """
    deriving the excel file name from the sql file name
    ex: 'orders_check.sql' -> 'orders_check_results.xlsx'
    """
    stem = script_filename[:-4] if script_filename.endswith(".sql") else script_filename
    safe_stem = re.sub(r"[^A-Za-z0-9_\-]", "_", stem)
    return f"{safe_stem}_results.xlsx"
