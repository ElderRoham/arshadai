"""Excel-backed database package."""

from database.excel_manager import ExcelManager, OperationResult
from database.schemas import SHEET_COLUMNS, SHEET_ID_FIELDS, REQUIRED_SHEETS

__all__ = [
    "ExcelManager",
    "OperationResult",
    "SHEET_COLUMNS",
    "SHEET_ID_FIELDS",
    "REQUIRED_SHEETS",
]
