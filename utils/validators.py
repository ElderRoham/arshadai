"""Validation helpers for Excel sheet operations."""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from pydantic import ValidationError

from database.schemas import (
    REQUIRED_SHEETS,
    SHEET_COLUMNS,
    SHEET_ID_FIELDS,
    SHEET_MODELS,
    SHEET_REQUIRED_FIELDS,
    apply_defaults,
)


def validate_sheet_name(sheet_name: str) -> Tuple[bool, str]:
    """Return (ok, message) for a sheet name."""
    if not sheet_name or not str(sheet_name).strip():
        return False, "نام صفحه خالی است."
    name = str(sheet_name).strip()
    if name not in REQUIRED_SHEETS:
        return False, f"صفحه نامعتبر: {name}. صفحات مجاز: {', '.join(REQUIRED_SHEETS)}"
    return True, "ok"


def validate_record(
    sheet_name: str,
    data: Dict[str, Any],
    *,
    for_update: bool = False,
) -> Tuple[bool, str, Optional[Dict[str, Any]]]:
    """
    Validate a record against the sheet schema.

    Returns (ok, message, normalized_data).
    """
    ok, msg = validate_sheet_name(sheet_name)
    if not ok:
        return False, msg, None

    if not isinstance(data, dict):
        return False, "داده باید دیکشنری باشد.", None

    if for_update:
        # Partial update: only validate provided keys against column names
        unknown = [k for k in data if k not in SHEET_COLUMNS[sheet_name]]
        if unknown:
            return False, f"ستون‌های ناشناخته: {', '.join(unknown)}", None
        # Business rule checks for partial updates
        err = _business_rules_partial(sheet_name, data)
        if err:
            return False, err, None
        return True, "ok", dict(data)

    # Required fields
    required = SHEET_REQUIRED_FIELDS[sheet_name]
    missing = [f for f in required if f not in data or data[f] in (None, "")]
    if missing:
        return False, f"فیلدهای الزامی ناقص: {', '.join(missing)}", None

    prepared = apply_defaults(sheet_name, data)
    model = SHEET_MODELS[sheet_name]
    try:
        validated = model.model_validate(prepared)
        normalized = validated.model_dump()
    except ValidationError as exc:
        errors = "; ".join(
            f"{'.'.join(str(x) for x in e['loc'])}: {e['msg']}" for e in exc.errors()
        )
        return False, f"اعتبارسنجی ناموفق: {errors}", None

    # Ensure only known columns
    columns = SHEET_COLUMNS[sheet_name]
    normalized = {col: normalized.get(col) for col in columns}
    return True, "ok", normalized


def _business_rules_partial(sheet_name: str, data: Dict[str, Any]) -> Optional[str]:
    """Lightweight business checks for partial updates."""
    if sheet_name == "Inventory":
        for key in ("quantity", "reserved_quantity", "available_quantity"):
            if key in data and data[key] is not None:
                try:
                    if float(data[key]) < 0:
                        return f"{key} نمی‌تواند منفی باشد."
                except (TypeError, ValueError):
                    return f"{key} باید عدد باشد."
    if sheet_name == "Products":
        for key in ("purchase_price", "selling_price", "minimum_stock"):
            if key in data and data[key] is not None:
                try:
                    if float(data[key]) < 0:
                        return f"{key} نمی‌تواند منفی باشد."
                except (TypeError, ValueError):
                    return f"{key} باید عدد باشد."
    if sheet_name in ("Purchases", "Sales"):
        for key in ("quantity", "unit_price", "discount", "total_amount"):
            if key in data and data[key] is not None:
                try:
                    val = float(data[key])
                    if key == "quantity" and val <= 0:
                        return "quantity باید بزرگ‌تر از صفر باشد."
                    if val < 0:
                        return f"{key} نمی‌تواند منفی باشد."
                except (TypeError, ValueError):
                    return f"{key} باید عدد باشد."
    return None


def get_id_field(sheet_name: str) -> str:
    return SHEET_ID_FIELDS[sheet_name]


def list_required_fields(sheet_name: str) -> List[str]:
    return list(SHEET_REQUIRED_FIELDS.get(sheet_name, []))
