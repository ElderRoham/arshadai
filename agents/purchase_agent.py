"""Purchase Manager Agent – replenishment analysis and purchase requests."""

from __future__ import annotations

import logging
import math
import time
from typing import Any, Dict, List, Optional

from agents.base import AgentResult, BaseAgent
from agents.llm_client import LLMClient
from agents.validator_agent import ValidatorAgent
from services.data_service import DataService

logger = logging.getLogger(__name__)


class PurchaseAgent(BaseAgent):
    name = "purchase_manager"
    display_name = "عامل مدیر خرید"
    description = (
        "موجودی و فروش را تحلیل می‌کند، نیاز به تأمین را تشخیص می‌دهد "
        "و درخواست خرید پیشنهاد یا ایجاد می‌کند."
    )
    capabilities = [
        "تحلیل کمبود موجودی",
        "پیشنهاد مقدار خرید",
        "ایجاد درخواست خرید (pending)",
        "استفاده از مدل LLM مشترک",
        "گفتگو درباره تأمین و خرید",
    ]
    system_persona = (
        "تو عامل مدیر خرید یک کسب‌وکار ایرانی هستی. "
        "روی کمبود موجودی، تأمین‌کنندگان، قیمت خرید و درخواست‌های خرید تمرکز کن. "
        "درخواست pending را با خرید تأیید/دریافت‌شده اشتباه نگیر."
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
        low = self.data.get_low_stock_products()
        purchases = self.data.get_purchase_history()
        suppliers = self.data.get_suppliers(active_only=True)
        summary = self.data.get_business_summary()
        return {
            "business_summary": summary.data if summary.success else {},
            "low_stock_products": (low.data or [])[:20] if low.success else [],
            "recent_purchases": (purchases.data or [])[:20] if purchases.success else [],
            "suppliers": (suppliers.data or [])[:15] if suppliers.success else [],
        }

    def fallback_chat_reply(self, user_message: str, context: dict) -> str:
        low = context.get("low_stock_products") or []
        lines = [
            f"من {self.display_name} هستم.",
            f"سؤال شما: {user_message}",
            "",
            f"تعداد محصولات کم‌موجودی: {len(low)}",
        ]
        for item in low[:8]:
            lines.append(
                f"- {item.get('product_name')} ({item.get('product_id')}): "
                f"قابل فروش={item.get('available_quantity')} / حداقل={item.get('minimum_stock')} "
                f"/ تأمین‌کننده={item.get('supplier_id')}"
            )
        if not low:
            lines.append("فعلاً کمبود فوری دیده نمی‌شود.")
        lines.append("")
        lines.append("برای پاسخ عمیق‌تر مدل را وصل کنید؛ یا از تب اجرا برای پیشنهاد خرید استفاده کنید.")
        return "\n".join(lines)

    def run(self, *, apply: bool = False, user_goal: str = "") -> AgentResult:
        start = time.perf_counter()
        action = "create_purchase_requests" if apply else "analyze_replenishment"

        low = self.data.get_low_stock_products()
        sales = self.data.get_sales_history()
        suppliers = self.data.get_suppliers(active_only=True)

        if not low.success:
            result = AgentResult(
                False,
                self.name,
                action,
                low.message,
                errors=low.errors,
                execution_time=time.perf_counter() - start,
            )
            self._log(action, {"apply": apply, "goal": user_goal}, result)
            return result

        low_items = low.data or []
        sales_rows = sales.data if sales.success else []
        supplier_rows = suppliers.data if suppliers.success else []

        # Heuristic baseline
        recommendations = self._heuristic_recommendations(low_items, sales_rows)
        analysis = self._heuristic_analysis(low_items, recommendations)
        used_llm = False
        raw_llm = None

        llm_result = self._llm_or_none(
            system_prompt=(
                "You are the Purchase Manager Agent for a Persian SME. "
                "Return ONLY valid JSON with keys: "
                "analysis (string, Persian), "
                "recommendations (array of objects with product_id, product_name, "
                "suggested_quantity, supplier_id, unit_price, reason). "
                "Prefer existing supplier_id from context. Quantities must be positive."
            ),
            user_prompt=(
                f"هدف کاربر: {user_goal or 'تأمین کمبود موجودی'}\n"
                f"محصولات کم‌موجودی:\n{self._compact_json(low_items)}\n"
                f"نمونه فروش اخیر:\n{self._compact_json(sales_rows[:20])}\n"
                f"تأمین‌کنندگان:\n{self._compact_json(supplier_rows)}\n"
                f"پیشنهاد قاعده‌محور فعلی:\n{self._compact_json(recommendations)}"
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
                    recommendations = self._normalize_recs(recs, low_items)

        valid_recommendations, validation = self.validator.validate_purchase_recommendations(
            recommendations,
            eligible_products=low_items,
        )
        actions_taken: List[Dict[str, Any]] = []
        if apply and valid_recommendations:
            for rec in valid_recommendations:
                payload = {
                    "supplier_id": rec.get("supplier_id") or "",
                    "product_id": rec.get("product_id"),
                    "quantity": float(rec.get("suggested_quantity") or 0),
                    "unit_price": float(rec.get("unit_price") or 0),
                    "status": "pending",
                }
                if not payload["product_id"] or payload["quantity"] <= 0:
                    continue
                if not payload["supplier_id"]:
                    # skip incomplete
                    actions_taken.append(
                        {
                            "product_id": payload["product_id"],
                            "status": "skipped",
                            "reason": "supplier_id خالی است",
                        }
                    )
                    continue
                created = self.data.create_purchase_request(payload)
                actions_taken.append(
                    {
                        "product_id": payload["product_id"],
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
        msg = (
            f"{len(valid_recommendations)} پیشنهاد خرید معتبر از "
            f"{len(recommendations)} مورد آماده شد"
            + (f" و {sum(1 for a in actions_taken if a.get('status') == 'created')} درخواست ثبت شد." if apply else ".")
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

    def _heuristic_analysis(self, low_items: List[Dict], recs: List[Dict]) -> str:
        if not low_items:
            return "هیچ محصول کم‌موجودی یافت نشد. نیاز فوری به خرید نیست."
        lines = [
            f"تعداد محصولات زیر حداقل موجودی: {len(low_items)}.",
            "پیشنهاد بر اساس فاصله تا حداقل موجودی و میانگین فروش اخیر محاسبه شده است.",
        ]
        for r in recs[:5]:
            lines.append(
                f"- {r.get('product_name')} ({r.get('product_id')}): "
                f"مقدار پیشنهادی {r.get('suggested_quantity')} – {r.get('reason')}"
            )
        return "\n".join(lines)

    def _heuristic_recommendations(
        self, low_items: List[Dict[str, Any]], sales_rows: List[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:
        demand: Dict[str, float] = {}
        for sale in sales_rows:
            pid = str(sale.get("product_id"))
            demand[pid] = demand.get(pid, 0.0) + float(sale.get("quantity") or 0)

        recs: List[Dict[str, Any]] = []
        for item in low_items:
            pid = str(item.get("product_id"))
            available = float(item.get("available_quantity") or 0)
            minimum = float(item.get("minimum_stock") or 0)
            gap = max(minimum - available, 0)
            recent_demand = demand.get(pid, 0.0)
            suggested = max(gap, math.ceil(recent_demand * 0.5), 1)
            # Round up to a small buffer
            suggested = int(math.ceil(suggested * 1.2))
            recs.append(
                {
                    "product_id": pid,
                    "product_name": item.get("product_name"),
                    "suggested_quantity": suggested,
                    "supplier_id": item.get("supplier_id") or "",
                    "unit_price": float(item.get("purchase_price") or 0),
                    "reason": f"کمبود نسبت به حداقل ({gap}) + بافر تقاضا",
                    "available_quantity": available,
                    "minimum_stock": minimum,
                }
            )
        return recs

    def _normalize_recs(
        self, recs: List[Any], low_items: List[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:
        by_id = {str(i.get("product_id")): i for i in low_items}
        out: List[Dict[str, Any]] = []
        for raw in recs:
            if not isinstance(raw, dict):
                continue
            pid = str(raw.get("product_id") or "")
            base = by_id.get(pid, {})
            try:
                qty = float(raw.get("suggested_quantity") or 0)
            except (TypeError, ValueError):
                qty = raw.get("suggested_quantity")
            try:
                unit_price = float(
                    raw.get("unit_price")
                    if raw.get("unit_price") is not None
                    else (base.get("purchase_price") or 0)
                )
            except (TypeError, ValueError):
                unit_price = raw.get("unit_price")
            out.append(
                {
                    "product_id": pid,
                    "product_name": raw.get("product_name") or base.get("product_name"),
                    "suggested_quantity": qty,
                    "supplier_id": raw.get("supplier_id") or base.get("supplier_id") or "",
                    "unit_price": unit_price,
                    "reason": raw.get("reason") or "پیشنهاد مدل",
                    "available_quantity": base.get("available_quantity"),
                    "minimum_stock": base.get("minimum_stock"),
                }
            )
        return out or self._heuristic_recommendations(low_items, [])
