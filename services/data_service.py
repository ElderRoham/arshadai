"""
Data service layer.

All database access for the Streamlit UI and future LangGraph agents
must go through this module. Agents never touch OpenPyXL directly.
"""

from __future__ import annotations

import json
import logging
import shutil
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

from config import get_settings
from database.excel_manager import ExcelManager, OperationResult, generate_id
from database.schemas import REQUIRED_SHEETS, PurchaseStatus, SalesStatus

logger = logging.getLogger(__name__)


class DataService:
    """High-level business operations over the Excel workbook."""

    def __init__(self, excel_path: Optional[Union[str, Path]] = None):
        settings = get_settings()
        path = Path(excel_path) if excel_path else settings.excel_path
        self.manager = ExcelManager(path, backup_dir=settings.backup_path)
        self.settings = settings
        init = self.manager.initialize_workbook()
        if not init.success:
            logger.error("Workbook init failed: %s", init.message)

    # ------------------------------------------------------------------
    # Catalog reads
    # ------------------------------------------------------------------

    def get_products(self, active_only: bool = False) -> OperationResult:
        result = self.manager.read_all("Products")
        if not result.success or not active_only:
            return result
        data = [p for p in (result.data or []) if self._truthy(p.get("is_active", True))]
        return OperationResult(True, "ok", data=data)

    def get_product(self, product_id: str) -> OperationResult:
        return self.manager.get_by_id("Products", product_id)

    def get_suppliers(self, active_only: bool = False) -> OperationResult:
        result = self.manager.read_all("Suppliers")
        if not result.success or not active_only:
            return result
        data = [s for s in (result.data or []) if self._truthy(s.get("is_active", True))]
        return OperationResult(True, "ok", data=data)

    def get_customers(self) -> OperationResult:
        return self.manager.read_all("Customers")

    def get_inventory(self) -> OperationResult:
        return self.manager.read_all("Inventory")

    def get_inventory_by_product(self, product_id: str) -> OperationResult:
        result = self.manager.search("Inventory", {"product_id": product_id})
        if not result.success:
            return result
        rows = result.data or []
        if not rows:
            return OperationResult(False, "Inventory record not found for product.", data=None)
        return OperationResult(True, "ok", data=rows[0])

    def get_low_stock_products(self) -> OperationResult:
        """Products where available_quantity < minimum_stock."""
        products = self.get_products()
        inventory = self.get_inventory()
        if not products.success:
            return products
        if not inventory.success:
            return inventory

        inv_by_pid = {str(r["product_id"]): r for r in (inventory.data or [])}
        low: List[Dict[str, Any]] = []
        for product in products.data or []:
            pid = str(product["product_id"])
            inv = inv_by_pid.get(pid)
            if not inv:
                low.append(
                    {
                        **product,
                        "quantity": 0,
                        "reserved_quantity": 0,
                        "available_quantity": 0,
                        "minimum_stock": product.get("minimum_stock"),
                        "is_low_stock": True,
                    }
                )
                continue
            available = float(inv.get("available_quantity") or 0)
            minimum = float(product.get("minimum_stock") or 0)
            if available < minimum:
                low.append(
                    {
                        **product,
                        "quantity": inv.get("quantity"),
                        "reserved_quantity": inv.get("reserved_quantity"),
                        "available_quantity": available,
                        "warehouse_location": inv.get("warehouse_location"),
                        "is_low_stock": True,
                    }
                )
        return OperationResult(True, "ok", data=low)

    def get_sales_history(self, status: Optional[str] = None) -> OperationResult:
        if status:
            return self.manager.search("Sales", {"status": status})
        return self.manager.read_all("Sales")

    def get_purchase_history(self, status: Optional[str] = None) -> OperationResult:
        if status:
            return self.manager.search("Purchases", {"status": status})
        return self.manager.read_all("Purchases")

    def get_agent_logs(self) -> OperationResult:
        return self.manager.read_all("Agent_Logs")

    def get_transactions(self) -> OperationResult:
        return self.manager.read_all("Transactions")

    # ------------------------------------------------------------------
    # CRUD wrappers (Products / Suppliers / Customers)
    # ------------------------------------------------------------------

    def create_product(self, data: Dict[str, Any]) -> OperationResult:
        payload = dict(data)
        if not payload.get("product_id"):
            payload["product_id"] = generate_id("PRD")
        result = self.manager.insert("Products", payload)
        if result.success:
            # Ensure inventory row exists
            inv_check = self.get_inventory_by_product(payload["product_id"])
            if not inv_check.success:
                self.manager.insert(
                    "Inventory",
                    {
                        "inventory_id": generate_id("INV"),
                        "product_id": payload["product_id"],
                        "quantity": 0,
                        "reserved_quantity": 0,
                        "warehouse_location": "A-01",
                    },
                )
        return result

    def update_product(self, product_id: str, data: Dict[str, Any]) -> OperationResult:
        return self.manager.update("Products", product_id, data)

    def delete_product(self, product_id: str) -> OperationResult:
        return self.manager.delete("Products", product_id)

    def search_products(self, query: str) -> OperationResult:
        all_products = self.get_products()
        if not all_products.success:
            return all_products
        q = query.strip().lower()
        if not q:
            return all_products
        filtered = [
            p
            for p in (all_products.data or [])
            if q in str(p.get("product_name", "")).lower()
            or q in str(p.get("category", "")).lower()
            or q in str(p.get("product_id", "")).lower()
        ]
        return OperationResult(True, "ok", data=filtered)

    def create_supplier(self, data: Dict[str, Any]) -> OperationResult:
        payload = dict(data)
        if not payload.get("supplier_id"):
            payload["supplier_id"] = generate_id("SUP")
        return self.manager.insert("Suppliers", payload)

    def update_supplier(self, supplier_id: str, data: Dict[str, Any]) -> OperationResult:
        return self.manager.update("Suppliers", supplier_id, data)

    def delete_supplier(self, supplier_id: str) -> OperationResult:
        return self.manager.delete("Suppliers", supplier_id)

    def create_customer(self, data: Dict[str, Any]) -> OperationResult:
        payload = dict(data)
        if not payload.get("customer_id"):
            payload["customer_id"] = generate_id("CUS")
        return self.manager.insert("Customers", payload)

    def update_customer(self, customer_id: str, data: Dict[str, Any]) -> OperationResult:
        return self.manager.update("Customers", customer_id, data)

    def delete_customer(self, customer_id: str) -> OperationResult:
        return self.manager.delete("Customers", customer_id)

    # ------------------------------------------------------------------
    # Purchases & Sales – pending does NOT change inventory
    # ------------------------------------------------------------------

    def create_purchase_request(self, data: Dict[str, Any]) -> OperationResult:
        """
        Create a purchase request.

        Status defaults to `pending`. Pending requests do not modify inventory.
        """
        payload = dict(data)
        if not payload.get("purchase_id"):
            payload["purchase_id"] = generate_id("PUR")
        payload.setdefault("status", PurchaseStatus.PENDING.value)

        # Validate referenced entities
        if not self.manager.get_by_id("Suppliers", payload.get("supplier_id", "")).success:
            return OperationResult(False, "تأمین‌کننده یافت نشد.", errors=["supplier not found"])
        if not self.manager.get_by_id("Products", payload.get("product_id", "")).success:
            return OperationResult(False, "محصول یافت نشد.", errors=["product not found"])

        result = self.manager.insert("Purchases", payload)
        if result.success:
            self.log_agent_activity(
                agent_name="system",
                action="create_purchase_request",
                input_data=payload,
                output_data=result.data,
                status="success",
            )
        return result

    def create_sales_order(self, data: Dict[str, Any]) -> OperationResult:
        """
        Create a sales order.

        Status defaults to `pending`. Pending orders do not modify inventory.
        Optional availability check is informational only for pending orders.
        """
        payload = dict(data)
        if not payload.get("sales_id"):
            payload["sales_id"] = generate_id("SAL")
        payload.setdefault("status", SalesStatus.PENDING.value)

        if not self.manager.get_by_id("Customers", payload.get("customer_id", "")).success:
            return OperationResult(False, "مشتری یافت نشد.", errors=["customer not found"])
        if not self.manager.get_by_id("Products", payload.get("product_id", "")).success:
            return OperationResult(False, "محصول یافت نشد.", errors=["product not found"])

        # Availability note (does not block pending orders)
        qty = float(payload.get("quantity") or 0)
        inv = self.get_inventory_by_product(str(payload.get("product_id")))
        availability_note = None
        if inv.success and inv.data:
            available = float(inv.data.get("available_quantity") or 0)
            if available < qty:
                availability_note = (
                    f"هشدار موجودی: موجودی قابل فروش ({available}) کمتر از مقدار سفارش ({qty}) است."
                )

        result = self.manager.insert("Sales", payload)
        if result.success:
            out = dict(result.data or {})
            if availability_note:
                out["availability_warning"] = availability_note
            self.log_agent_activity(
                agent_name="system",
                action="create_sales_order",
                input_data=payload,
                output_data=out,
                status="success",
            )
            return OperationResult(True, result.message, data=out)
        return result

    def update_purchase_status(self, purchase_id: str, status: str) -> OperationResult:
        """
        Update purchase status.

        Approving or marking pending must remain distinct.
        Receiving stock (status=received) applies inventory via update_inventory.
        """
        status = str(status).lower().strip()
        allowed = {s.value for s in PurchaseStatus}
        if status not in allowed:
            return OperationResult(False, f"وضعیت نامعتبر: {status}")

        current = self.manager.get_by_id("Purchases", purchase_id)
        if not current.success:
            return current

        update_data: Dict[str, Any] = {"status": status}
        if status == PurchaseStatus.APPROVED.value:
            from datetime import datetime

            update_data["approved_date"] = datetime.now().isoformat(timespec="seconds")
        if status == PurchaseStatus.PENDING.value:
            update_data["approved_date"] = None

        result = self.manager.update("Purchases", purchase_id, update_data)

        # Only received purchases increase inventory
        if result.success and status == PurchaseStatus.RECEIVED.value:
            row = current.data or {}
            self.update_inventory(
                product_id=str(row["product_id"]),
                quantity_delta=float(row["quantity"]),
                transaction_type="in",
                reference_id=purchase_id,
                description=f"دریافت خرید {purchase_id}",
            )
        return result

    def update_sales_status(self, sales_id: str, status: str) -> OperationResult:
        """
        Update sales status.

        Completing/shipping can decrease inventory; pending must not.
        """
        status = str(status).lower().strip()
        allowed = {s.value for s in SalesStatus}
        if status not in allowed:
            return OperationResult(False, f"وضعیت نامعتبر: {status}")

        current = self.manager.get_by_id("Sales", sales_id)
        if not current.success:
            return current

        prev_status = str((current.data or {}).get("status", "")).lower()
        result = self.manager.update("Sales", sales_id, {"status": status})

        stock_statuses = {
            SalesStatus.SHIPPED.value,
            SalesStatus.COMPLETED.value,
        }
        if (
            result.success
            and status in stock_statuses
            and prev_status not in stock_statuses
        ):
            row = current.data or {}
            inv_result = self.update_inventory(
                product_id=str(row["product_id"]),
                quantity_delta=-float(row["quantity"]),
                transaction_type="out",
                reference_id=sales_id,
                description=f"خروج فروش {sales_id}",
            )
            if not inv_result.success:
                # Rollback status change
                self.manager.update("Sales", sales_id, {"status": prev_status})
                return OperationResult(
                    False,
                    f"به‌روزرسانی موجودی ناموفق بود؛ وضعیت سفارش بازگردانده شد: {inv_result.message}",
                    errors=inv_result.errors,
                )
        return result

    # ------------------------------------------------------------------
    # Inventory
    # ------------------------------------------------------------------

    def update_inventory(
        self,
        product_id: str,
        quantity_delta: float,
        *,
        reserved_delta: float = 0.0,
        transaction_type: str = "adjust",
        reference_id: str = "",
        description: str = "",
        warehouse_location: Optional[str] = None,
    ) -> OperationResult:
        """
        Adjust inventory quantities and write a transaction log.

        Business rules:
        - quantity and reserved_quantity cannot be negative
        - reserved_quantity cannot exceed quantity
        - available_quantity = quantity - reserved_quantity
        """
        inv = self.get_inventory_by_product(product_id)
        if not inv.success or not inv.data:
            return OperationResult(False, "رکورد موجودی برای این محصول یافت نشد.")

        row = dict(inv.data)
        new_qty = float(row.get("quantity") or 0) + float(quantity_delta)
        new_reserved = float(row.get("reserved_quantity") or 0) + float(reserved_delta)

        if new_qty < 0:
            return OperationResult(False, "موجودی نمی‌تواند منفی شود.", errors=["negative quantity"])
        if new_reserved < 0:
            return OperationResult(False, "مقدار رزرو نمی‌تواند منفی شود.", errors=["negative reserved"])
        if new_reserved > new_qty:
            return OperationResult(
                False,
                "مقدار رزرو نمی‌تواند از موجودی کل بیشتر باشد.",
                errors=["reserved > quantity"],
            )

        update_payload: Dict[str, Any] = {
            "quantity": new_qty,
            "reserved_quantity": new_reserved,
            "available_quantity": new_qty - new_reserved,
        }
        if warehouse_location:
            update_payload["warehouse_location"] = warehouse_location

        ops = [
            {
                "op": "update",
                "sheet": "Inventory",
                "record_id": row["inventory_id"],
                "data": update_payload,
            },
            {
                "op": "insert",
                "sheet": "Transactions",
                "data": {
                    "transaction_id": generate_id("TXN"),
                    "product_id": product_id,
                    "transaction_type": transaction_type,
                    "quantity": abs(float(quantity_delta)) if quantity_delta != 0 else abs(float(reserved_delta)),
                    "reference_id": reference_id,
                    "description": description or "inventory update",
                },
            },
        ]
        return self.manager.run_transaction(ops)

    def check_stock_availability(self, product_id: str, quantity: float) -> OperationResult:
        """Used by future Warehouse / Sales agents."""
        inv = self.get_inventory_by_product(product_id)
        if not inv.success or not inv.data:
            return OperationResult(
                False,
                "موجودی یافت نشد.",
                data={"available": False, "available_quantity": 0},
            )
        available = float(inv.data.get("available_quantity") or 0)
        ok = available >= float(quantity)
        return OperationResult(
            True,
            "موجودی کافی است." if ok else "موجودی ناکافی است.",
            data={
                "available": ok,
                "available_quantity": available,
                "requested": float(quantity),
                "product_id": product_id,
            },
        )

    # ------------------------------------------------------------------
    # Summary & agent logging
    # ------------------------------------------------------------------

    def get_business_summary(self) -> OperationResult:
        products = self.get_products()
        customers = self.get_customers()
        suppliers = self.get_suppliers()
        inventory = self.get_inventory()
        purchases = self.get_purchase_history()
        sales = self.get_sales_history()
        low_stock = self.get_low_stock_products()

        def _safe_len(res: OperationResult) -> int:
            return len(res.data or []) if res.success else 0

        total_inventory_qty = 0.0
        if inventory.success:
            total_inventory_qty = sum(float(r.get("quantity") or 0) for r in inventory.data or [])

        pending_purchases = 0
        if purchases.success:
            pending_purchases = sum(
                1
                for r in (purchases.data or [])
                if str(r.get("status", "")).lower() == PurchaseStatus.PENDING.value
            )

        pending_sales = 0
        if sales.success:
            pending_sales = sum(
                1
                for r in (sales.data or [])
                if str(r.get("status", "")).lower() == SalesStatus.PENDING.value
            )

        summary = {
            "total_products": _safe_len(products),
            "total_customers": _safe_len(customers),
            "total_suppliers": _safe_len(suppliers),
            "total_inventory_quantity": total_inventory_qty,
            "pending_purchase_requests": pending_purchases,
            "pending_sales_orders": pending_sales,
            "low_stock_count": _safe_len(low_stock),
            "low_stock_products": low_stock.data if low_stock.success else [],
        }
        return OperationResult(True, "ok", data=summary)

    def log_agent_activity(
        self,
        agent_name: str,
        action: str,
        input_data: Any = "",
        output_data: Any = "",
        status: str = "success",
        execution_time: Optional[float] = None,
    ) -> OperationResult:
        """Persist an agent / system activity log entry."""
        def _serialize(value: Any) -> str:
            if value is None:
                return ""
            if isinstance(value, str):
                return value
            try:
                return json.dumps(value, ensure_ascii=False, default=str)
            except Exception:
                return str(value)

        payload = {
            "log_id": generate_id("LOG"),
            "agent_name": agent_name,
            "action": action,
            "input_data": _serialize(input_data),
            "output_data": _serialize(output_data),
            "status": status,
            "execution_time": float(execution_time or 0.0),
        }
        return self.manager.insert("Agent_Logs", payload)

    # ------------------------------------------------------------------
    # Excel management (upload / download / validate)
    # ------------------------------------------------------------------

    def get_sheet_names(self) -> OperationResult:
        return self.manager.get_sheet_names()

    def get_sheet_row_counts(self) -> OperationResult:
        counts: Dict[str, int] = {}
        for sheet in REQUIRED_SHEETS:
            res = self.manager.count(sheet)
            counts[sheet] = int(res.data or 0) if res.success else -1
        return OperationResult(True, "ok", data=counts)

    def export_backup(self) -> OperationResult:
        return self.manager.export_backup()

    def validate_workbook(self) -> OperationResult:
        return self.manager.validate_workbook()

    def get_excel_bytes(self) -> OperationResult:
        path = self.manager.file_path
        if not path.exists():
            return OperationResult(False, "فایل اکسل وجود ندارد.")
        return OperationResult(True, "ok", data=path.read_bytes())

    def import_workbook(self, uploaded_bytes: bytes, temp_name: str = "upload_candidate.xlsx") -> OperationResult:
        """
        Validate an uploaded workbook before replacing the current one.
        Never overwrite with an invalid file.
        """
        settings = self.settings
        candidate = settings.excel_path.parent / temp_name
        try:
            candidate.write_bytes(uploaded_bytes)
            probe = ExcelManager(candidate, backup_dir=settings.backup_path)
            validation = probe.validate_workbook()
            if not validation.success:
                candidate.unlink(missing_ok=True)
                return OperationResult(
                    False,
                    f"فایل آپلود شده نامعتبر است و جایگزین نشد: {validation.message}",
                    errors=validation.errors,
                )

            # Backup current then replace
            backup = self.manager.export_backup()
            shutil.copy2(candidate, self.manager.file_path)
            candidate.unlink(missing_ok=True)
            return OperationResult(
                True,
                "فایل اکسل با موفقیت جایگزین شد.",
                data={"backup": backup.data if backup.success else None},
            )
        except Exception as exc:
            candidate.unlink(missing_ok=True)
            logger.exception("import_workbook failed")
            return OperationResult(False, str(exc), errors=[str(exc)])

    def reload(self) -> OperationResult:
        """Re-validate workbook after external changes."""
        return self.manager.validate_workbook()

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _truthy(value: Any) -> bool:
        if isinstance(value, bool):
            return value
        if value is None:
            return False
        return str(value).strip().lower() in {"1", "true", "yes", "y", "بله"}


def timed_log(service: DataService, agent_name: str, action: str):
    """Context-manager style helper for Phase 2 agents."""

    class _Timer:
        def __enter__(self):
            self.start = time.perf_counter()
            self.input_data = None
            self.output_data = None
            self.status = "success"
            return self

        def __exit__(self, exc_type, exc, tb):
            elapsed = time.perf_counter() - self.start
            status = "error" if exc_type else self.status
            service.log_agent_activity(
                agent_name=agent_name,
                action=action,
                input_data=self.input_data,
                output_data=self.output_data if not exc else str(exc),
                status=status,
                execution_time=round(elapsed, 4),
            )
            return False

    return _Timer()
