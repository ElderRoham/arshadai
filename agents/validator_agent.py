"""Deterministic quality checks and approval workflow for business agents."""

from __future__ import annotations

import logging
import math
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple

from agents.base import AgentResult, BaseAgent
from database.excel_manager import OperationResult
from services.data_service import DataService

logger = logging.getLogger(__name__)


class ValidatorAgent(BaseAgent):
    name = "validator_agent"
    display_name = "عامل پایش کیفیت"
    description = (
        "پیشنهادهای خرید و فروش عامل‌ها را با داده‌های واقعی کنترل می‌کند، "
        "موارد نامعتبر را پیش از ثبت مسدود می‌کند و درخواست‌های معلق را بازبینی می‌کند."
    )
    capabilities = [
        "اعتبارسنجی پیشنهادهای عامل خرید و فروش",
        "جلوگیری از ثبت محصول، مشتری یا تأمین‌کننده نامعتبر",
        "کنترل تعداد، قیمت، تخفیف و موجودی",
        "بازبینی درخواست‌های خرید و سفارش‌های فروش معلق",
        "تأیید موارد معتبر با اجازه مدیر",
        "ثبت هشدارها و موارد مسدودشده در گزارش عامل‌ها",
    ]
    system_persona = (
        "تو عامل پایش کیفیت عملیات کسب‌وکار هستی. درباره کنترل‌های قطعی و یافته‌های "
        "ثبت‌شده توضیح بده؛ هیچ داده یا تأییدی را حدس نزن."
    )

    def validate_purchase_recommendations(
        self,
        recommendations: Sequence[Dict[str, Any]],
        eligible_products: Optional[Sequence[Dict[str, Any]]] = None,
    ) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
        products = self.data.get_products(active_only=True)
        suppliers = self.data.get_suppliers(active_only=True)
        product_map = {
            str(item.get("product_id")): item
            for item in (products.data or [])
            if products.success
        }
        supplier_ids = {
            str(item.get("supplier_id"))
            for item in (suppliers.data or [])
            if suppliers.success
        }
        eligible_ids = (
            {str(item.get("product_id")) for item in eligible_products}
            if eligible_products is not None
            else None
        )
        global_errors = []
        if not products.success:
            global_errors.append(f"خواندن محصولات ناموفق بود: {products.message}")
        if not suppliers.success:
            global_errors.append(f"خواندن تأمین‌کنندگان ناموفق بود: {suppliers.message}")

        valid: List[Dict[str, Any]] = []
        issues: List[Dict[str, Any]] = []
        seen_products = set()
        for index, recommendation in enumerate(recommendations):
            item = dict(recommendation)
            product_id = str(item.get("product_id") or "")
            supplier_id = str(item.get("supplier_id") or "")
            quantity = self._number(
                item.get("suggested_quantity", item.get("quantity"))
            )
            unit_price = self._number(item.get("unit_price"))
            reasons = list(global_errors)

            if "purchase_id" in item and not str(item.get("purchase_id") or "").strip():
                reasons.append("شناسه درخواست خرید الزامی است.")
            if not product_id or product_id not in product_map:
                reasons.append("محصول وجود ندارد یا فعال نیست.")
            if eligible_ids is not None and product_id not in eligible_ids:
                reasons.append("محصول در فهرست اقلام نیازمند تأمین این اجرا نیست.")
            if product_id in seen_products:
                reasons.append("برای این محصول بیش از یک پیشنهاد خرید تکراری وجود دارد.")
            seen_products.add(product_id)
            if not supplier_id or supplier_id not in supplier_ids:
                reasons.append("تأمین‌کننده وجود ندارد یا فعال نیست.")
            if quantity is None or quantity <= 0:
                reasons.append("تعداد پیشنهادی باید عددی بزرگ‌تر از صفر باشد.")
            if unit_price is None or unit_price < 0:
                reasons.append("قیمت واحد باید عددی نامنفی باشد.")

            if reasons:
                issues.append(
                    {
                        "request_id": str(item.get("purchase_id") or index + 1),
                        "request_type": "purchase",
                        "product_id": product_id,
                        "reasons": reasons,
                    }
                )
                continue

            item["product_id"] = product_id
            item["supplier_id"] = supplier_id
            item["suggested_quantity"] = quantity
            item["unit_price"] = unit_price
            item["product_name"] = (
                item.get("product_name")
                or product_map[product_id].get("product_name")
            )
            valid.append(item)

        report = self._report(len(recommendations), issues, global_errors)
        self._log_validation("validate_purchase_proposals", recommendations, report)
        return valid, report

    def validate_sales_recommendations(
        self,
        recommendations: Sequence[Dict[str, Any]],
    ) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
        products = self.data.get_products(active_only=True)
        customers = self.data.get_customers()
        inventory = self.data.get_inventory()
        sales = self.data.get_sales_history()
        results = {
            "products": products,
            "customers": customers,
            "inventory": inventory,
            "sales": sales,
        }
        global_errors = [
            f"خواندن {name} ناموفق بود: {result.message}"
            for name, result in results.items()
            if not result.success
        ]
        product_map = {
            str(item.get("product_id")): item
            for item in (products.data or [])
            if products.success
        }
        customer_ids = {
            str(item.get("customer_id"))
            for item in (customers.data or [])
            if customers.success
        }
        inventory_map = {
            str(item.get("product_id")): item
            for item in (inventory.data or [])
            if inventory.success
        }

        candidate_ids = {
            str(item.get("sales_id"))
            for item in recommendations
            if item.get("sales_id")
        }
        committed: Dict[str, float] = {}
        uncertain_products = set()
        if sales.success:
            for row in sales.data or []:
                product_id = str(row.get("product_id") or "")
                status = str(row.get("status") or "").lower()
                if status not in {"pending", "confirmed"}:
                    continue
                if str(row.get("sales_id") or "") in candidate_ids:
                    continue
                quantity = self._number(row.get("quantity"))
                if not product_id or quantity is None or quantity <= 0:
                    if product_id:
                        uncertain_products.add(product_id)
                    continue
                committed[product_id] = committed.get(product_id, 0.0) + quantity

        valid_candidates: List[Dict[str, Any]] = []
        issues: List[Dict[str, Any]] = []
        requested_by_product: Dict[str, float] = {}
        for index, recommendation in enumerate(recommendations):
            item = dict(recommendation)
            product_id = str(item.get("product_id") or "")
            customer_id = str(item.get("customer_id") or "")
            quantity = self._number(
                item.get("suggested_quantity", item.get("quantity"))
            )
            unit_price = self._number(item.get("unit_price"))
            discount = self._number(item.get("discount", 0))
            reasons = list(global_errors)

            if "sales_id" in item and not str(item.get("sales_id") or "").strip():
                reasons.append("شناسه سفارش فروش الزامی است.")
            if not product_id or product_id not in product_map:
                reasons.append("محصول وجود ندارد یا فعال نیست.")
            if not customer_id or customer_id not in customer_ids:
                reasons.append("مشتری در اطلاعات کسب‌وکار یافت نشد.")
            if quantity is None or quantity <= 0:
                reasons.append("تعداد سفارش باید عددی بزرگ‌تر از صفر باشد.")
            if unit_price is None or unit_price < 0:
                reasons.append("قیمت واحد باید عددی نامنفی باشد.")
            if discount is None or discount < 0:
                reasons.append("تخفیف باید عددی نامنفی باشد.")
            if (
                quantity is not None
                and unit_price is not None
                and discount is not None
                and discount > quantity * unit_price
            ):
                reasons.append("تخفیف از مبلغ ناخالص سفارش بیشتر است.")

            inv = inventory_map.get(product_id)
            if not inv:
                reasons.append("رکورد موجودی محصول یافت نشد.")
            if product_id in uncertain_products:
                reasons.append("تعهد فروش قبلی مقدار معتبر ندارد؛ موجودی قابل تأیید نیست.")

            if reasons:
                issues.append(
                    {
                        "request_id": str(item.get("sales_id") or index + 1),
                        "request_type": "sales",
                        "product_id": product_id,
                        "reasons": reasons,
                    }
                )
                continue

            item["product_id"] = product_id
            item["customer_id"] = customer_id
            item["suggested_quantity"] = quantity
            item["unit_price"] = unit_price
            item["discount"] = discount
            item["product_name"] = (
                item.get("product_name")
                or product_map[product_id].get("product_name")
            )
            valid_candidates.append(item)
            requested_by_product[product_id] = (
                requested_by_product.get(product_id, 0.0) + quantity
            )

        eligible: List[Dict[str, Any]] = []
        for item in valid_candidates:
            product_id = str(item["product_id"])
            inv = inventory_map[product_id]
            available = self._number(inv.get("available_quantity"))
            if available is None:
                quantity = self._number(inv.get("quantity"))
                reserved = self._number(inv.get("reserved_quantity", 0))
                if quantity is not None and reserved is not None:
                    available = quantity - reserved
            total_commitment = (
                committed.get(product_id, 0.0)
                + requested_by_product.get(product_id, 0.0)
            )
            reasons = []
            if available is None or available < 0:
                reasons.append("موجودی قابل فروش معتبر نیست.")
            elif total_commitment > available:
                reasons.append(
                    "مجموع سفارش‌های معلق/تأییدشده و این پیشنهادها "
                    "از موجودی قابل فروش بیشتر است."
                )

            if reasons:
                issues.append(
                    {
                        "request_id": str(item.get("sales_id") or item.get("product_id")),
                        "request_type": "sales",
                        "product_id": product_id,
                        "reasons": reasons,
                    }
                )
            else:
                eligible.append(item)

        report = self._report(len(recommendations), issues, global_errors)
        self._log_validation("validate_sales_proposals", recommendations, report)
        return eligible, report

    def run(self, *, apply: bool = False, user_goal: str = "") -> AgentResult:
        start = time.perf_counter()
        purchases = self.data.get_purchase_history(status="pending")
        sales = self.data.get_sales_history(status="pending")
        if not purchases.success or not sales.success:
            errors = []
            if not purchases.success:
                errors.extend(purchases.errors or [purchases.message])
            if not sales.success:
                errors.extend(sales.errors or [sales.message])
            result = AgentResult(
                False,
                self.name,
                "review_pending_requests",
                "خواندن درخواست‌های معلق ناموفق بود؛ هیچ تغییری اعمال نشد.",
                execution_time=round(time.perf_counter() - start, 4),
                errors=errors,
            )
            self._log("review_pending_requests", {"apply": apply}, result)
            return result

        pending_purchases = purchases.data or []
        pending_sales = sales.data or []
        purchase_candidates = [
            {
                **row,
                "suggested_quantity": row.get("quantity"),
            }
            for row in pending_purchases
        ]
        valid_purchases, purchase_report = self.validate_purchase_recommendations(
            purchase_candidates
        )
        valid_purchase_ids = {
            str(item.get("purchase_id")) for item in valid_purchases
        }

        valid_sales, sales_report = self.validate_sales_recommendations(pending_sales)
        valid_sales_ids = {str(item.get("sales_id")) for item in valid_sales}

        recommendations: List[Dict[str, Any]] = []
        for row in pending_purchases:
            request_id = str(row.get("purchase_id") or "")
            reasons = self._reasons_for(purchase_report, request_id)
            recommendations.append(
                {
                    **row,
                    "request_type": "purchase",
                    "review_status": "ready" if request_id in valid_purchase_ids else "blocked",
                    "validation_issues": reasons,
                }
            )
        for row in pending_sales:
            request_id = str(row.get("sales_id") or "")
            reasons = self._reasons_for(sales_report, request_id)
            recommendations.append(
                {
                    **row,
                    "request_type": "sales",
                    "review_status": "ready" if request_id in valid_sales_ids else "blocked",
                    "validation_issues": reasons,
                }
            )

        actions_taken: List[Dict[str, Any]] = []
        errors: List[str] = []
        if apply:
            for purchase_id in sorted(valid_purchase_ids):
                updated = self.data.update_purchase_status(purchase_id, "approved")
                actions_taken.append(
                    {
                        "request_type": "purchase",
                        "request_id": purchase_id,
                        "status": "approved" if updated.success else "failed",
                        "message": updated.message,
                    }
                )
                if not updated.success:
                    errors.extend(updated.errors or [updated.message])
            for sales_id in sorted(valid_sales_ids):
                updated = self.data.update_sales_status(sales_id, "confirmed")
                actions_taken.append(
                    {
                        "request_type": "sales",
                        "request_id": sales_id,
                        "status": "confirmed" if updated.success else "failed",
                        "message": updated.message,
                    }
                )
                if not updated.success:
                    errors.extend(updated.errors or [updated.message])

        issues = purchase_report["issues"] + sales_report["issues"]
        errors.extend(purchase_report.get("errors", []))
        errors.extend(sales_report.get("errors", []))
        report = {
            "passed": not issues and not errors,
            "checked": purchase_report["checked"] + sales_report["checked"],
            "valid": len(valid_purchase_ids) + len(valid_sales_ids),
            "blocked": len(issues),
            "issues": issues,
            "errors": errors,
        }
        if apply:
            for action in actions_taken:
                if action["status"] in {"approved", "confirmed"}:
                    for item in recommendations:
                        if str(item.get("purchase_id") or item.get("sales_id")) == action["request_id"]:
                            item["review_status"] = action["status"]
                            break

        analysis = (
            f"درخواست‌های بررسی‌شده: {report['checked']}؛ "
            f"معتبر: {report['valid']}؛ مسدود: {report['blocked']}."
        )
        if issues:
            analysis += " موارد مسدودشده همراه علت در جدول بررسی نمایش داده می‌شوند."
        if apply:
            analysis += " فقط درخواست‌های معتبر برای تأیید به‌روزرسانی شدند."
        result = AgentResult(
            success=not errors,
            agent_name=self.name,
            action="approve_valid_requests" if apply else "review_pending_requests",
            message=analysis,
            analysis=analysis,
            recommendations=recommendations,
            actions_taken=actions_taken,
            execution_time=round(time.perf_counter() - start, 4),
            errors=errors,
            validation=report,
        )
        self._log(result.action, {"apply": apply, "goal": user_goal}, result)
        return result

    @staticmethod
    def _number(value: Any) -> Optional[float]:
        try:
            number = float(value)
        except (TypeError, ValueError):
            return None
        return number if math.isfinite(number) else None

    @staticmethod
    def _report(
        checked: int,
        issues: List[Dict[str, Any]],
        global_errors: List[str],
    ) -> Dict[str, Any]:
        return {
            "passed": not issues and not global_errors,
            "checked": checked,
            "valid": checked - len(issues),
            "blocked": len(issues),
            "issues": issues,
            "errors": global_errors,
        }

    @staticmethod
    def _reasons_for(report: Dict[str, Any], request_id: str) -> List[str]:
        for issue in report.get("issues", []):
            if issue.get("request_id") == request_id:
                return list(issue.get("reasons") or [])
        return []

    def _log_validation(
        self,
        action: str,
        recommendations: Sequence[Dict[str, Any]],
        report: Dict[str, Any],
    ) -> None:
        outcome: OperationResult = self.data.log_agent_activity(
            agent_name=self.name,
            action=action,
            input_data={"checked": len(recommendations)},
            output_data=report,
            status="warning" if report.get("issues") or report.get("errors") else "success",
        )
        if not outcome.success:
            logger.error("Could not persist validator report for %s: %s", action, outcome.message)
