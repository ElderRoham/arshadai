"""Sales Manager Agent – demand analysis and sales order suggestions."""

from __future__ import annotations

import logging
import time
from collections import defaultdict
from typing import Any, Dict, List, Optional

from agents.base import AgentResult, BaseAgent
from agents.llm_client import LLMClient
from agents.validator_agent import ValidatorAgent
from services.data_service import DataService

logger = logging.getLogger(__name__)


class SalesAgent(BaseAgent):
    name = "sales_manager"
    display_name = "عامل مدیر فروش"
    description = (
        "تاریخچه فروش و تقاضا را تحلیل می‌کند، فرصت فروش پیشنهاد می‌دهد "
        "و در صورت نیاز سفارش فروش ایجاد می‌کند."
    )
    capabilities = [
        "تحلیل تاریخچه فروش",
        "شناسایی محصولات پرتقاضا",
        "بررسی موجودی قابل فروش",
        "ایجاد سفارش فروش (pending)",
        "گفتگو درباره تقاضا و فروش",
    ]
    system_persona = (
        "تو عامل مدیر فروش یک کسب‌وکار ایرانی هستی. "
        "روی تقاضا، مشتریان، قیمت فروش، تخفیف و سفارش‌های فروش تمرکز کن. "
        "سفارش pending را با فروش تکمیل‌شده اشتباه نگیر و موجودی را بیش از حد قول نده."
    )

    def __init__(
        self,
        data_service: DataService,
        llm: LLMClient,
        validator: Optional[ValidatorAgent] = None,
    ):
        super().__init__(data_service, llm)
        self.validator = validator or ValidatorAgent(data_service, llm)

    def build_chat_context(self) -> dict:
        sales = self.data.get_sales_history()
        customers = self.data.get_customers()
        inventory = self.data.get_inventory()
        products = self.data.get_products(active_only=True)
        summary = self.data.get_business_summary()
        return {
            "business_summary": summary.data if summary.success else {},
            "recent_sales": (sales.data or [])[:25] if sales.success else [],
            "customers": (customers.data or [])[:15] if customers.success else [],
            "products": (products.data or [])[:20] if products.success else [],
            "inventory": (inventory.data or [])[:20] if inventory.success else [],
        }

    def fallback_chat_reply(self, user_message: str, context: dict) -> str:
        sales = context.get("recent_sales") or []
        pending = [s for s in sales if str(s.get("status", "")).lower() == "pending"]
        lines = [
            f"من {self.display_name} هستم.",
            f"سؤال شما: {user_message}",
            "",
            f"تعداد فروش‌های اخیر در context: {len(sales)}",
            f"سفارش‌های pending: {len(pending)}",
        ]
        for s in sales[:6]:
            lines.append(
                f"- {s.get('sales_id')}: محصول {s.get('product_id')} × {s.get('quantity')} "
                f"| وضعیت={s.get('status')} | مبلغ={s.get('total_amount')}"
            )
        lines.append("")
        lines.append("مدل را وصل کنید تا تحلیل تقاضای عمیق‌تری بدهید.")
        return "\n".join(lines)

    def run(self, *, apply: bool = False, user_goal: str = "") -> AgentResult:
        start = time.perf_counter()
        action = "create_sales_orders" if apply else "analyze_demand"

        sales = self.data.get_sales_history()
        products = self.data.get_products(active_only=True)
        customers = self.data.get_customers()
        inventory = self.data.get_inventory()

        if not sales.success:
            result = AgentResult(
                False,
                self.name,
                action,
                sales.message,
                errors=sales.errors,
                execution_time=time.perf_counter() - start,
            )
            self._log(action, {"apply": apply, "goal": user_goal}, result)
            return result

        sales_rows = sales.data or []
        product_rows = products.data if products.success else []
        customer_rows = customers.data if customers.success else []
        inv_rows = inventory.data if inventory.success else []

        recommendations = self._heuristic_recommendations(
            sales_rows, product_rows, customer_rows, inv_rows
        )
        analysis = self._heuristic_analysis(sales_rows, recommendations)
        used_llm = False
        raw_llm = None

        llm_result = self._llm_or_none(
            system_prompt=(
                "You are the Sales Manager Agent for a Persian SME. "
                "Return ONLY valid JSON with keys: "
                "analysis (string, Persian), "
                "recommendations (array of objects with customer_id, product_id, "
                "product_name, suggested_quantity, unit_price, discount, reason, "
                "availability_ok). "
                "Do not recommend quantities above available_quantity."
            ),
            user_prompt=(
                f"هدف کاربر: {user_goal or 'پیشنهاد فرصت فروش'}\n"
                f"فروش‌ها:\n{self._compact_json(sales_rows[:30])}\n"
                f"محصولات:\n{self._compact_json(product_rows)}\n"
                f"مشتریان:\n{self._compact_json(customer_rows)}\n"
                f"موجودی:\n{self._compact_json(inv_rows)}\n"
                f"پیشنهاد قاعده‌محور:\n{self._compact_json(recommendations)}"
            ),
        )
        if llm_result.success:
            used_llm = True
            raw_llm = {
                "content": (llm_result.data or {}).get("content"),
                "latency_ms": (llm_result.data or {}).get("latency_ms"),
            }
            parsed = (llm_result.data or {}).get("json")
            if isinstance(parsed, dict):
                if parsed.get("analysis"):
                    analysis = str(parsed["analysis"])
                recs = parsed.get("recommendations")
                if isinstance(recs, list) and recs:
                    recommendations = self._normalize_recs(recs, product_rows, inv_rows)

        valid_recommendations, validation = self.validator.validate_sales_recommendations(
            recommendations
        )
        actions_taken: List[Dict[str, Any]] = []
        if apply and valid_recommendations:
            for rec in valid_recommendations:
                # Availability check before creating
                check = self.data.check_stock_availability(
                    str(rec.get("product_id")),
                    float(rec.get("suggested_quantity") or 0),
                )
                if not check.success or not (check.data or {}).get("available"):
                    actions_taken.append(
                        {
                            "product_id": rec.get("product_id"),
                            "status": "skipped",
                            "reason": "موجودی کافی نیست",
                            "check": check.data,
                        }
                    )
                    continue
                created = self.data.create_sales_order(
                    {
                        "customer_id": rec.get("customer_id"),
                        "product_id": rec.get("product_id"),
                        "quantity": float(rec.get("suggested_quantity") or 0),
                        "unit_price": float(rec.get("unit_price") or 0),
                        "discount": float(rec.get("discount") or 0),
                        "status": "pending",
                    }
                )
                actions_taken.append(
                    {
                        "product_id": rec.get("product_id"),
                        "customer_id": rec.get("customer_id"),
                        "status": "created" if created.success else "failed",
                        "message": created.message,
                        "data": created.data,
                    }
                )

        if apply:
            for issue in validation["issues"]:
                actions_taken.append(
                    {
                        "product_id": issue.get("product_id") or issue["request_id"],
                        "status": "blocked",
                        "reason": "؛ ".join(issue["reasons"]),
                    }
                )

        elapsed = round(time.perf_counter() - start, 4)
        created_n = sum(1 for a in actions_taken if a.get("status") == "created")
        msg = (
            f"{len(valid_recommendations)} پیشنهاد فروش معتبر از "
            f"{len(recommendations)} مورد آماده شد"
            + (f" و {created_n} سفارش ثبت شد." if apply else ".")
        )
        result = AgentResult(
            not bool(validation.get("errors")),
            self.name,
            action,
            msg,
            analysis=analysis,
            recommendations=recommendations,
            actions_taken=actions_taken,
            used_llm=used_llm,
            execution_time=elapsed,
            raw_llm=raw_llm,
            validation=validation,
            errors=list(validation.get("errors") or []),
        )
        self._log(action, {"apply": apply, "goal": user_goal}, result)
        return result

    def _heuristic_analysis(
        self, sales_rows: List[Dict[str, Any]], recs: List[Dict[str, Any]]
    ) -> str:
        if not sales_rows:
            return "تاریخچه فروش خالی است؛ پیشنهاد فروش محدود است."
        by_status: Dict[str, int] = defaultdict(int)
        for s in sales_rows:
            by_status[str(s.get("status", "unknown"))] += 1
        lines = [
            f"تعداد کل سفارش‌های ثبت‌شده: {len(sales_rows)}.",
            "توزیع وضعیت: " + "، ".join(f"{k}={v}" for k, v in by_status.items()),
            f"تعداد پیشنهاد فعلی: {len(recs)}.",
        ]
        for r in recs[:5]:
            lines.append(
                f"- {r.get('product_name')} برای مشتری {r.get('customer_id')}: "
                f"{r.get('suggested_quantity')} واحد"
            )
        return "\n".join(lines)

    def _heuristic_recommendations(
        self,
        sales_rows: List[Dict[str, Any]],
        products: List[Dict[str, Any]],
        customers: List[Dict[str, Any]],
        inventory: List[Dict[str, Any]],
    ) -> List[Dict[str, Any]]:
        demand: Dict[str, float] = defaultdict(float)
        last_customer: Dict[str, str] = {}
        for s in sales_rows:
            pid = str(s.get("product_id"))
            demand[pid] += float(s.get("quantity") or 0)
            if s.get("customer_id"):
                last_customer[pid] = str(s.get("customer_id"))

        inv_map = {str(i.get("product_id")): i for i in inventory}
        product_map = {str(p.get("product_id")): p for p in products}
        default_customer = str(customers[0]["customer_id"]) if customers else ""

        # Top demanded products that still have stock
        ranked = sorted(demand.items(), key=lambda x: x[1], reverse=True)
        recs: List[Dict[str, Any]] = []
        for pid, qty_sold in ranked[:5]:
            product = product_map.get(pid)
            inv = inv_map.get(pid)
            if not product or not inv:
                continue
            available = float(inv.get("available_quantity") or 0)
            if available < 1:
                continue
            suggest = min(max(1, round(qty_sold * 0.2)), int(available))
            recs.append(
                {
                    "customer_id": last_customer.get(pid) or default_customer,
                    "product_id": pid,
                    "product_name": product.get("product_name"),
                    "suggested_quantity": suggest,
                    "unit_price": float(product.get("selling_price") or 0),
                    "discount": 0,
                    "reason": f"بر اساس فروش تجمعی {qty_sold} و موجودی {available}",
                    "availability_ok": True,
                    "available_quantity": available,
                }
            )
        return recs

    def _normalize_recs(
        self,
        recs: List[Any],
        products: List[Dict[str, Any]],
        inventory: List[Dict[str, Any]],
    ) -> List[Dict[str, Any]]:
        product_map = {str(p.get("product_id")): p for p in products}
        inv_map = {str(i.get("product_id")): i for i in inventory}
        out: List[Dict[str, Any]] = []
        for raw in recs:
            if not isinstance(raw, dict):
                continue
            pid = str(raw.get("product_id") or "")
            product = product_map.get(pid, {})
            inv = inv_map.get(pid, {})
            try:
                available = float(inv.get("available_quantity") or 0)
            except (TypeError, ValueError):
                available = 0.0
            try:
                qty = float(raw.get("suggested_quantity") or 0)
            except (TypeError, ValueError):
                qty = raw.get("suggested_quantity")
            try:
                unit_price = float(
                    raw.get("unit_price")
                    if raw.get("unit_price") is not None
                    else (product.get("selling_price") or 0)
                )
            except (TypeError, ValueError):
                unit_price = raw.get("unit_price")
            try:
                discount = float(raw.get("discount") or 0)
            except (TypeError, ValueError):
                discount = raw.get("discount")
            out.append(
                {
                    "customer_id": raw.get("customer_id") or "",
                    "product_id": pid,
                    "product_name": raw.get("product_name") or product.get("product_name"),
                    "suggested_quantity": qty,
                    "unit_price": unit_price,
                    "discount": discount,
                    "reason": raw.get("reason") or "پیشنهاد مدل",
                    "availability_ok": True,
                    "available_quantity": available,
                }
            )
        return out
