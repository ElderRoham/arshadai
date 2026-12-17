"""Excel workbook manager with atomic writes and file locking."""

from __future__ import annotations

import logging
import shutil
import tempfile
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

import pandas as pd
from filelock import FileLock, Timeout
from openpyxl import Workbook, load_workbook

from database.schemas import REQUIRED_SHEETS, SHEET_COLUMNS, SHEET_ID_FIELDS
from utils.validators import validate_record, validate_sheet_name

logger = logging.getLogger(__name__)


@dataclass
class OperationResult:
    """Structured result for all ExcelManager operations."""

    success: bool
    message: str
    data: Any = None
    errors: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "success": self.success,
            "message": self.message,
            "data": self.data,
            "errors": self.errors,
        }


class ExcelManager:
    """
    Thread/process-safe Excel CRUD manager.

    - Validates sheet names and records
    - Prevents duplicate IDs
    - Uses file locking + atomic replace for writes
    - Never silently discards existing data
    """

    LOCK_TIMEOUT = 30  # seconds

    def __init__(self, file_path: Union[str, Path], backup_dir: Optional[Union[str, Path]] = None):
        self.file_path = Path(file_path)
        self.backup_dir = Path(backup_dir) if backup_dir else self.file_path.parent.parent / "backups"
        self.lock_path = self.file_path.with_suffix(self.file_path.suffix + ".lock")
        self.file_path.parent.mkdir(parents=True, exist_ok=True)
        self.backup_dir.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def initialize_workbook(self) -> OperationResult:
        """Create the workbook with all required sheets if it does not exist."""
        try:
            with self._lock():
                if self.file_path.exists():
                    validation = self._validate_workbook_unlocked()
                    if validation.success:
                        return OperationResult(
                            True,
                            "Workbook already exists and is valid.",
                            data={"path": str(self.file_path)},
                        )
                    # Corrupted / incomplete – recreate while backing up remnant
                    backup = self._backup_unlocked(suffix="corrupt")
                    logger.warning(
                        "Existing workbook invalid (%s). Backed up to %s and recreating.",
                        validation.message,
                        backup.data,
                    )
                    self._create_empty_workbook()
                    return OperationResult(
                        True,
                        "Invalid workbook replaced with a fresh schema. Previous file backed up.",
                        data={"path": str(self.file_path), "backup": backup.data},
                    )

                self._create_empty_workbook()
                return OperationResult(
                    True,
                    "Workbook created successfully.",
                    data={"path": str(self.file_path)},
                )
        except Exception as exc:
            logger.exception("initialize_workbook failed")
            return OperationResult(False, f"Failed to initialize workbook: {exc}", errors=[str(exc)])

    def get_sheet_names(self) -> OperationResult:
        try:
            with self._lock(shared=True):
                if not self.file_path.exists():
                    return OperationResult(False, "Workbook does not exist.")
                wb = load_workbook(self.file_path, read_only=True)
                names = list(wb.sheetnames)
                wb.close()
                return OperationResult(True, "ok", data=names)
        except Exception as exc:
            logger.exception("get_sheet_names failed")
            return OperationResult(False, str(exc), errors=[str(exc)])

    def validate_workbook(self) -> OperationResult:
        try:
            with self._lock(shared=True):
                return self._validate_workbook_unlocked()
        except Exception as exc:
            logger.exception("validate_workbook failed")
            return OperationResult(False, str(exc), errors=[str(exc)])

    # ------------------------------------------------------------------
    # Read
    # ------------------------------------------------------------------

    def read_all(self, sheet_name: str) -> OperationResult:
        ok, msg = validate_sheet_name(sheet_name)
        if not ok:
            return OperationResult(False, msg, errors=[msg])
        try:
            with self._lock(shared=True):
                df = self._read_sheet_df(sheet_name)
                records = self._df_to_records(df)
                return OperationResult(True, "ok", data=records)
        except Exception as exc:
            logger.exception("read_all failed for %s", sheet_name)
            return OperationResult(False, str(exc), errors=[str(exc)])

    def get_by_id(self, sheet_name: str, record_id: str) -> OperationResult:
        ok, msg = validate_sheet_name(sheet_name)
        if not ok:
            return OperationResult(False, msg, errors=[msg])
        id_field = SHEET_ID_FIELDS[sheet_name]
        try:
            with self._lock(shared=True):
                df = self._read_sheet_df(sheet_name)
                if df.empty or id_field not in df.columns:
                    return OperationResult(False, "Record not found.", data=None)
                mask = df[id_field].astype(str) == str(record_id)
                matches = df.loc[mask]
                if matches.empty:
                    return OperationResult(False, "Record not found.", data=None)
                record = self._df_to_records(matches)[0]
                return OperationResult(True, "ok", data=record)
        except Exception as exc:
            logger.exception("get_by_id failed")
            return OperationResult(False, str(exc), errors=[str(exc)])

    def search(self, sheet_name: str, filters: Dict[str, Any]) -> OperationResult:
        ok, msg = validate_sheet_name(sheet_name)
        if not ok:
            return OperationResult(False, msg, errors=[msg])
        if not isinstance(filters, dict):
            return OperationResult(False, "filters must be a dict", errors=["filters must be a dict"])
        try:
            with self._lock(shared=True):
                df = self._read_sheet_df(sheet_name)
                if df.empty:
                    return OperationResult(True, "ok", data=[])
                for key, value in filters.items():
                    if key not in df.columns:
                        return OperationResult(
                            False,
                            f"Unknown filter column: {key}",
                            errors=[f"Unknown filter column: {key}"],
                        )
                    series = df[key].astype(str).str.lower()
                    target = str(value).lower()
                    # substring match for strings; exact for others when both look numeric
                    df = df.loc[series.str.contains(target, na=False, regex=False)]
                return OperationResult(True, "ok", data=self._df_to_records(df))
        except Exception as exc:
            logger.exception("search failed")
            return OperationResult(False, str(exc), errors=[str(exc)])

    def count(self, sheet_name: str) -> OperationResult:
        ok, msg = validate_sheet_name(sheet_name)
        if not ok:
            return OperationResult(False, msg, errors=[msg])
        try:
            with self._lock(shared=True):
                df = self._read_sheet_df(sheet_name)
                id_field = SHEET_ID_FIELDS[sheet_name]
                if df.empty:
                    return OperationResult(True, "ok", data=0)
                # Count non-empty ID rows only
                n = int(df[id_field].astype(str).str.strip().ne("").sum()) if id_field in df.columns else len(df)
                return OperationResult(True, "ok", data=n)
        except Exception as exc:
            logger.exception("count failed")
            return OperationResult(False, str(exc), errors=[str(exc)])

    # ------------------------------------------------------------------
    # Write
    # ------------------------------------------------------------------

    def insert(self, sheet_name: str, data: Dict[str, Any]) -> OperationResult:
        ok, msg = validate_sheet_name(sheet_name)
        if not ok:
            return OperationResult(False, msg, errors=[msg])

        valid, vmsg, normalized = validate_record(sheet_name, data, for_update=False)
        if not valid or normalized is None:
            return OperationResult(False, vmsg, errors=[vmsg])

        id_field = SHEET_ID_FIELDS[sheet_name]
        record_id = str(normalized[id_field])

        try:
            with self._lock():
                sheets = self._load_all_sheets()
                df = sheets[sheet_name]
                if not df.empty and id_field in df.columns:
                    if (df[id_field].astype(str) == record_id).any():
                        return OperationResult(
                            False,
                            f"Duplicate ID rejected: {record_id}",
                            errors=[f"Duplicate ID: {record_id}"],
                        )

                # Inventory business rules already in schema; recompute available
                if sheet_name == "Inventory":
                    qty = float(normalized["quantity"])
                    reserved = float(normalized.get("reserved_quantity") or 0)
                    if qty < 0 or reserved < 0:
                        return OperationResult(False, "Quantity cannot be negative.", errors=["negative quantity"])
                    if reserved > qty:
                        return OperationResult(
                            False,
                            "Reserved quantity cannot exceed total quantity.",
                            errors=["reserved > quantity"],
                        )
                    normalized["available_quantity"] = qty - reserved

                new_row = pd.DataFrame([normalized], columns=SHEET_COLUMNS[sheet_name])
                sheets[sheet_name] = pd.concat([df, new_row], ignore_index=True)
                self._atomic_write_sheets(sheets)
                return OperationResult(True, "Record inserted.", data=normalized)
        except Exception as exc:
            logger.exception("insert failed")
            return OperationResult(False, str(exc), errors=[str(exc)])

    def update(self, sheet_name: str, record_id: str, data: Dict[str, Any]) -> OperationResult:
        ok, msg = validate_sheet_name(sheet_name)
        if not ok:
            return OperationResult(False, msg, errors=[msg])

        valid, vmsg, partial = validate_record(sheet_name, data, for_update=True)
        if not valid or partial is None:
            return OperationResult(False, vmsg, errors=[vmsg])

        id_field = SHEET_ID_FIELDS[sheet_name]
        # Never allow changing primary key via update payload
        partial.pop(id_field, None)

        try:
            with self._lock():
                sheets = self._load_all_sheets()
                df = sheets[sheet_name]
                if df.empty or id_field not in df.columns:
                    return OperationResult(False, "Record not found.", errors=["not found"])

                mask = df[id_field].astype(str) == str(record_id)
                if not mask.any():
                    return OperationResult(False, "Record not found.", errors=["not found"])

                idx = df.index[mask][0]
                current = self._clean_row_dict(df.loc[idx].to_dict())
                merged = {**{k: current.get(k) for k in SHEET_COLUMNS[sheet_name]}, **partial}
                merged = self._coerce_none_strings(sheet_name, merged)

                # Re-validate full record after merge
                full_ok, full_msg, normalized = validate_record(sheet_name, merged, for_update=False)
                if not full_ok or normalized is None:
                    # For updates, timestamps may already exist – try with existing times
                    return OperationResult(False, full_msg, errors=[full_msg])

                if sheet_name == "Inventory":
                    qty = float(normalized["quantity"])
                    reserved = float(normalized.get("reserved_quantity") or 0)
                    if qty < 0 or reserved < 0:
                        return OperationResult(False, "Quantity cannot be negative.", errors=["negative"])
                    if reserved > qty:
                        return OperationResult(
                            False,
                            "Reserved quantity cannot exceed total quantity.",
                            errors=["reserved > quantity"],
                        )
                    normalized["available_quantity"] = qty - reserved
                    normalized["last_updated"] = datetime.now().isoformat(timespec="seconds")

                if sheet_name == "Products":
                    normalized["updated_at"] = datetime.now().isoformat(timespec="seconds")

                if sheet_name == "Purchases":
                    qty = float(normalized["quantity"])
                    price = float(normalized["unit_price"])
                    normalized["total_amount"] = round(qty * price, 2)
                    if str(normalized.get("status", "")).lower() == "pending":
                        normalized["approved_date"] = None

                if sheet_name == "Sales":
                    qty = float(normalized["quantity"])
                    price = float(normalized["unit_price"])
                    discount = float(normalized.get("discount") or 0)
                    normalized["total_amount"] = round(qty * price - discount, 2)

                sheets[sheet_name] = self._replace_row(df, idx, sheet_name, normalized)
                self._atomic_write_sheets(sheets)
                return OperationResult(True, "Record updated.", data=normalized)
        except Exception as exc:
            logger.exception("update failed")
            return OperationResult(False, str(exc), errors=[str(exc)])

    def delete(self, sheet_name: str, record_id: str) -> OperationResult:
        ok, msg = validate_sheet_name(sheet_name)
        if not ok:
            return OperationResult(False, msg, errors=[msg])

        id_field = SHEET_ID_FIELDS[sheet_name]
        try:
            with self._lock():
                sheets = self._load_all_sheets()
                df = sheets[sheet_name]
                if df.empty or id_field not in df.columns:
                    return OperationResult(False, "Record not found.", errors=["not found"])

                mask = df[id_field].astype(str) == str(record_id)
                if not mask.any():
                    return OperationResult(False, "Record not found.", errors=["not found"])

                deleted = self._df_to_records(df.loc[mask])[0]
                df = df.loc[~mask].reset_index(drop=True)
                sheets[sheet_name] = df
                self._atomic_write_sheets(sheets)
                return OperationResult(True, "Record deleted.", data=deleted)
        except Exception as exc:
            logger.exception("delete failed")
            return OperationResult(False, str(exc), errors=[str(exc)])

    def export_backup(self) -> OperationResult:
        try:
            with self._lock(shared=True):
                return self._backup_unlocked()
        except Exception as exc:
            logger.exception("export_backup failed")
            return OperationResult(False, str(exc), errors=[str(exc)])

    # ------------------------------------------------------------------
    # Multi-step helpers (rollback via snapshot)
    # ------------------------------------------------------------------

    def run_transaction(self, operations: List[Dict[str, Any]]) -> OperationResult:
        """
        Execute multiple insert/update/delete operations atomically.

        Each operation dict: {"op": "insert"|"update"|"delete", "sheet": str, ...}
        On any failure, restore the pre-transaction snapshot.
        """
        try:
            with self._lock():
                if not self.file_path.exists():
                    return OperationResult(False, "Workbook does not exist.")

                snapshot = self.file_path.read_bytes()
                sheets = self._load_all_sheets()

                results: List[Dict[str, Any]] = []
                try:
                    for step in operations:
                        op = step.get("op")
                        sheet = step.get("sheet")
                        ok, msg = validate_sheet_name(sheet or "")
                        if not ok:
                            raise RuntimeError(msg)

                        if op == "insert":
                            res = self._insert_in_memory(sheets, sheet, step["data"])
                        elif op == "update":
                            res = self._update_in_memory(
                                sheets, sheet, step["record_id"], step["data"]
                            )
                        elif op == "delete":
                            res = self._delete_in_memory(sheets, sheet, step["record_id"])
                        else:
                            raise RuntimeError(f"Unknown operation: {op}")

                        if not res.success:
                            raise RuntimeError(res.message)
                        results.append(res.to_dict())

                    self._atomic_write_sheets(sheets)
                    return OperationResult(True, "Transaction committed.", data=results)
                except Exception as inner:
                    # Rollback
                    self.file_path.write_bytes(snapshot)
                    logger.warning("Transaction rolled back: %s", inner)
                    return OperationResult(
                        False,
                        f"Transaction rolled back: {inner}",
                        errors=[str(inner)],
                    )
        except Exception as exc:
            logger.exception("run_transaction failed")
            return OperationResult(False, str(exc), errors=[str(exc)])

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _lock(self, shared: bool = False):
        """Return a FileLock context manager. `shared` is informational only."""
        # filelock is exclusive; we still use it for reads to avoid torn reads
        _ = shared
        return FileLock(str(self.lock_path), timeout=self.LOCK_TIMEOUT)

    def _create_empty_workbook(self) -> None:
        wb = Workbook()
        # Remove default sheet
        default = wb.active
        wb.remove(default)
        for sheet_name in REQUIRED_SHEETS:
            ws = wb.create_sheet(sheet_name)
            ws.append(SHEET_COLUMNS[sheet_name])
        self._atomic_save_workbook(wb)

    def _validate_workbook_unlocked(self) -> OperationResult:
        if not self.file_path.exists():
            return OperationResult(False, "Workbook file not found.", errors=["missing file"])
        try:
            wb = load_workbook(self.file_path, read_only=True)
            names = set(wb.sheetnames)
            wb.close()
        except Exception as exc:
            return OperationResult(False, f"Cannot open workbook: {exc}", errors=[str(exc)])

        missing = [s for s in REQUIRED_SHEETS if s not in names]
        if missing:
            return OperationResult(
                False,
                f"Missing sheets: {', '.join(missing)}",
                errors=missing,
            )

        # Column check
        col_errors: List[str] = []
        for sheet in REQUIRED_SHEETS:
            try:
                df = pd.read_excel(self.file_path, sheet_name=sheet, engine="openpyxl")
            except Exception as exc:
                col_errors.append(f"{sheet}: unreadable ({exc})")
                continue
            expected = SHEET_COLUMNS[sheet]
            # Allow empty sheets that only have headers – pandas may drop empty cols
            if df.empty and list(df.columns) == ["Unnamed: 0"]:
                col_errors.append(f"{sheet}: no header row")
                continue
            actual = [str(c) for c in df.columns]
            missing_cols = [c for c in expected if c not in actual]
            if missing_cols:
                # Empty just-created sheets: headers exist in openpyxl but
                # pandas may return empty DataFrame with correct columns
                if not actual and not len(df):
                    # Re-check via openpyxl headers
                    wb2 = load_workbook(self.file_path, read_only=True)
                    header = [cell.value for cell in next(wb2[sheet].iter_rows(max_row=1))]
                    wb2.close()
                    missing_cols = [c for c in expected if c not in header]
                if missing_cols:
                    col_errors.append(f"{sheet}: missing columns {missing_cols}")

        if col_errors:
            return OperationResult(False, "Schema validation failed.", errors=col_errors)
        return OperationResult(
            True,
            "Workbook is valid.",
            data={"sheets": REQUIRED_SHEETS, "path": str(self.file_path)},
        )

    def _backup_unlocked(self, suffix: str = "backup") -> OperationResult:
        if not self.file_path.exists():
            return OperationResult(False, "Nothing to backup.", errors=["missing file"])
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        dest = self.backup_dir / f"business_data_{suffix}_{ts}_{uuid.uuid4().hex[:6]}.xlsx"
        shutil.copy2(self.file_path, dest)
        return OperationResult(True, "Backup created.", data=str(dest))

    def _read_sheet_df(self, sheet_name: str) -> pd.DataFrame:
        if not self.file_path.exists():
            raise FileNotFoundError(f"Workbook not found: {self.file_path}")
        df = pd.read_excel(self.file_path, sheet_name=sheet_name, engine="openpyxl")
        # Normalize columns
        expected = SHEET_COLUMNS[sheet_name]
        for col in expected:
            if col not in df.columns:
                df[col] = None
        df = df[expected]
        # Drop fully empty rows
        id_field = SHEET_ID_FIELDS[sheet_name]
        if id_field in df.columns:
            df = df[df[id_field].notna() & (df[id_field].astype(str).str.strip() != "")]
        return df.reset_index(drop=True)

    def _load_all_sheets(self) -> Dict[str, pd.DataFrame]:
        if not self.file_path.exists():
            self._create_empty_workbook()
        sheets: Dict[str, pd.DataFrame] = {}
        for name in REQUIRED_SHEETS:
            sheets[name] = self._read_sheet_df(name)
        return sheets

    def _atomic_write_sheets(self, sheets: Dict[str, pd.DataFrame]) -> None:
        """Write all sheets to a temp file then replace the original."""
        self.file_path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(
            suffix=".xlsx",
            prefix="business_data_",
            dir=str(self.file_path.parent),
        )
        tmp_path = Path(tmp_name)
        try:
            # Close the low-level fd; pandas/openpyxl will open the path
            import os

            os.close(fd)
            with pd.ExcelWriter(tmp_path, engine="openpyxl") as writer:
                for name in REQUIRED_SHEETS:
                    df = sheets.get(name, pd.DataFrame(columns=SHEET_COLUMNS[name]))
                    # Ensure column order
                    for col in SHEET_COLUMNS[name]:
                        if col not in df.columns:
                            df[col] = None
                    df = df[SHEET_COLUMNS[name]]
                    df.to_excel(writer, sheet_name=name, index=False)
            # Atomic replace
            self._replace_file(tmp_path, self.file_path)
        except Exception:
            if tmp_path.exists():
                tmp_path.unlink(missing_ok=True)
            raise

    def _atomic_save_workbook(self, wb: Workbook) -> None:
        fd, tmp_name = tempfile.mkstemp(
            suffix=".xlsx",
            prefix="business_data_",
            dir=str(self.file_path.parent),
        )
        tmp_path = Path(tmp_name)
        try:
            import os

            os.close(fd)
            wb.save(tmp_path)
            self._replace_file(tmp_path, self.file_path)
        except Exception:
            if tmp_path.exists():
                tmp_path.unlink(missing_ok=True)
            raise

    @staticmethod
    def _replace_file(src: Path, dest: Path) -> None:
        """Replace dest with src as atomically as possible on Windows."""
        dest.parent.mkdir(parents=True, exist_ok=True)
        # On Windows, Path.replace works if dest is not locked
        src.replace(dest)

    @staticmethod
    def _replace_row(
        df: pd.DataFrame, idx: Any, sheet_name: str, normalized: Dict[str, Any]
    ) -> pd.DataFrame:
        """Replace one row without dtype conflicts (empty Excel cols become float64)."""
        out = df.copy()
        for col in SHEET_COLUMNS[sheet_name]:
            if col not in out.columns:
                out[col] = None
            out[col] = out[col].astype(object)
            out.at[idx, col] = normalized.get(col)
        return out[SHEET_COLUMNS[sheet_name]]

    @staticmethod
    def _clean_row_dict(row: Dict[str, Any]) -> Dict[str, Any]:
        """Normalize a pandas row dict (NaN → None, numpy scalars → Python)."""
        normalized: Dict[str, Any] = {}
        for k, v in row.items():
            if v is None:
                normalized[k] = None
                continue
            if isinstance(v, float) and pd.isna(v):
                normalized[k] = None
                continue
            try:
                if pd.isna(v):
                    normalized[k] = None
                    continue
            except (TypeError, ValueError):
                pass
            if hasattr(v, "item"):
                try:
                    v = v.item()
                except Exception:
                    pass
            normalized[k] = v
        return normalized

    @staticmethod
    def _coerce_none_strings(sheet_name: str, data: Dict[str, Any]) -> Dict[str, Any]:
        """Replace None with empty string for known optional string columns."""
        stringish = {
            "Products": {
                "description",
                "unit",
                "supplier_id",
                "product_name",
                "category",
                "product_id",
                "created_at",
                "updated_at",
            },
            "Suppliers": {
                "supplier_id",
                "supplier_name",
                "contact_person",
                "phone",
                "email",
                "address",
                "created_at",
            },
            "Customers": {
                "customer_id",
                "customer_name",
                "phone",
                "email",
                "address",
                "customer_type",
                "created_at",
            },
            "Inventory": {
                "inventory_id",
                "product_id",
                "warehouse_location",
                "last_updated",
            },
            "Purchases": {
                "purchase_id",
                "supplier_id",
                "product_id",
                "status",
                "request_date",
                "approved_date",
            },
            "Sales": {
                "sales_id",
                "customer_id",
                "product_id",
                "status",
                "order_date",
            },
            "Transactions": {
                "transaction_id",
                "product_id",
                "transaction_type",
                "reference_id",
                "description",
                "transaction_date",
            },
            "Agent_Logs": {
                "log_id",
                "agent_name",
                "action",
                "input_data",
                "output_data",
                "status",
                "created_at",
            },
            "Reports": {
                "report_id",
                "report_type",
                "report_title",
                "report_content",
                "created_at",
            },
        }
        fields = stringish.get(sheet_name, set())
        out = dict(data)
        for key in fields:
            if key in out and out[key] is None:
                # approved_date may legitimately be None for pending purchases
                if key == "approved_date":
                    continue
                out[key] = ""
        return out

    @classmethod
    def _df_to_records(cls, df: pd.DataFrame) -> List[Dict[str, Any]]:
        if df.empty:
            return []
        clean = df.where(pd.notnull(df), None)
        records = clean.to_dict(orient="records")
        return [cls._clean_row_dict(row) for row in records]

    def _insert_in_memory(
        self, sheets: Dict[str, pd.DataFrame], sheet_name: str, data: Dict[str, Any]
    ) -> OperationResult:
        valid, vmsg, normalized = validate_record(sheet_name, data, for_update=False)
        if not valid or normalized is None:
            return OperationResult(False, vmsg, errors=[vmsg])
        id_field = SHEET_ID_FIELDS[sheet_name]
        df = sheets[sheet_name]
        record_id = str(normalized[id_field])
        if not df.empty and id_field in df.columns:
            if (df[id_field].astype(str) == record_id).any():
                return OperationResult(False, f"Duplicate ID: {record_id}")
        if sheet_name == "Inventory":
            qty = float(normalized["quantity"])
            reserved = float(normalized.get("reserved_quantity") or 0)
            if reserved > qty or qty < 0 or reserved < 0:
                return OperationResult(False, "Invalid inventory quantities.")
            normalized["available_quantity"] = qty - reserved
        new_row = pd.DataFrame([normalized], columns=SHEET_COLUMNS[sheet_name])
        sheets[sheet_name] = pd.concat([df, new_row], ignore_index=True)
        return OperationResult(True, "ok", data=normalized)

    def _update_in_memory(
        self,
        sheets: Dict[str, pd.DataFrame],
        sheet_name: str,
        record_id: str,
        data: Dict[str, Any],
    ) -> OperationResult:
        id_field = SHEET_ID_FIELDS[sheet_name]
        df = sheets[sheet_name]
        mask = df[id_field].astype(str) == str(record_id)
        if not mask.any():
            return OperationResult(False, "Record not found.")
        idx = df.index[mask][0]
        current = self._clean_row_dict(df.loc[idx].to_dict())
        partial = dict(data)
        partial.pop(id_field, None)
        merged = {**{k: current.get(k) for k in SHEET_COLUMNS[sheet_name]}, **partial}
        merged = self._coerce_none_strings(sheet_name, merged)
        full_ok, full_msg, normalized = validate_record(sheet_name, merged, for_update=False)
        if not full_ok or normalized is None:
            return OperationResult(False, full_msg)
        if sheet_name == "Inventory":
            qty = float(normalized["quantity"])
            reserved = float(normalized.get("reserved_quantity") or 0)
            if reserved > qty or qty < 0:
                return OperationResult(False, "Invalid inventory quantities.")
            normalized["available_quantity"] = qty - reserved
        sheets[sheet_name] = self._replace_row(df, idx, sheet_name, normalized)
        return OperationResult(True, "ok", data=normalized)

    def _delete_in_memory(
        self, sheets: Dict[str, pd.DataFrame], sheet_name: str, record_id: str
    ) -> OperationResult:
        id_field = SHEET_ID_FIELDS[sheet_name]
        df = sheets[sheet_name]
        mask = df[id_field].astype(str) == str(record_id)
        if not mask.any():
            return OperationResult(False, "Record not found.")
        deleted = self._df_to_records(df.loc[mask])[0]
        sheets[sheet_name] = df.loc[~mask].reset_index(drop=True)
        return OperationResult(True, "ok", data=deleted)


def generate_id(prefix: str) -> str:
    """Generate a unique ID with a human-readable prefix."""
    ts = datetime.now().strftime("%Y%m%d%H%M%S")
    return f"{prefix}-{ts}-{uuid.uuid4().hex[:6].upper()}"
