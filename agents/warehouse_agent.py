"""Warehouse Manager Agent – stock checks and movement validation."""

from __future__ import annotations

import logging
import time
from typing import Any, Dict, List, Optional

from agents.base import AgentResult, BaseAgent

logger = logging.getLogger(__name__)


class WarehouseAgent(BaseAgent):
    name = "warehouse_manager"
    display_name = "عامل مدیر انبار"
    description = (
        "موجودی را بررسی می‌کند، اعتبار حرکت کالا را می‌سنجد "
        "و از خروج نامعتبر جلوگیری می‌کند."
    )
    capabilities = [
        "بررسی موجودی محصول",
        "اعتبارسنجی خروج/ورود",
        "گزارش رزرو و موجودی قابل فروش",
        "جلوگیری از موجودی منفی",
        "گفتگو درباره وضعیت انبار",
    ]
    system_persona = (
        "تو عامل مدیر انبار یک کسب‌وکار ایرانی هستی. "
        "روی موجودی، رزرو، موجودی قابل فروش، مکان انبار و ریسک کسری تمرکز کن. "
        "هرگز اجازه موجودی منفی نده و pending را حرکت قطعی فرض نکن."
    )

    def build_chat_context(self) -> dict:
        inventory = self.data.get_inventory()
        low = self.data.get_low_stock_products()
        pending_sales = self.data.get_sales_history(status="pending")
        pending_purchases = self.data.get_purchase_history(status="pending")
        summary = self.data.get_business_summary()
        return {
            "business_summary": summary.data if summary.success else {},
            "inventory": (inventory.data or [])[:30] if inventory.success else [],
            "low_stock_products": (low.data or [])[:20] if low.success else [],
            "pending_sales": (pending_sales.data or [])[:15] if pending_sales.success else [],
            "pending_purchases": (
                (pending_purchases.data or [])[:15] if pending_purchases.success else []
            ),
        }

    def fallback_chat_reply(self, user_message: str, context: dict) -> str:
        inv = context.get("inventory") or []
        low = context.get("low_stock_products") or []
        total_qty = sum(float(r.get("quantity") or 0) for r in inv)
        total_available = sum(float(r.get("available_quantity") or 0) for r in inv)
        lines = [
            f"من {self.display_name} هستم.",
            f"سؤال شما: {user_message}",
            "",
            f"رکوردهای موجودی: {len(inv)}",
            f"جمع موجودی: {total_qty:,.0f} | قابل فروش: {total_available:,.0f}",
            f"کم‌موجودی: {len(low)}",
        ]
        for item in low[:8]:
            lines.append(
                f"- {item.get('product_name')}: موجود={item.get('available_quantity')} "
                f"< حداقل {item.get('minimum_stock')}"
            )
        lines.append("")
        lines.append("برای گفتگوی هوشمندتر، مدل را وصل کنید.")
        return "\n".join(lines)

    def run(
        self,
        *,
        apply: bool = False,
        user_goal: str = "",
        product_id: Optional[str] = None,
        quantity: float = 0,
        movement: str = "check",
    ) -> AgentResult:
        """
        movement:
          - check: full warehouse health report
          - out / in / adjust: validate (and optionally apply) a stock movement
        """
        start = time.perf_counter()
        action = f"warehouse_{movement}" + ("_apply" if apply else "_analyze")

        inventory = self.data.get_inventory()
        products = self.data.get_products()
        low = self.data.get_low_stock_products()
        pending_sales = self.data.get_sales_history(status="pending")
        pending_purchases = self.data.get_purchase_history(status="pending")

        if not inventory.success:
            result = AgentResult(
                False,
                self.name,
                action,
                inventory.message,
                errors=inventory.errors,
                execution_time=time.perf_counter() - start,
            )
            self._log(action, {"apply": apply, "goal": user_goal}, result)
            return result

        inv_rows = inventory.data or []
        product_map = {
            str(p.get("product_id")): p for p in (products.data or []) if products.success
        }
        recommendations: List[Dict[str, Any]] = []
        actions_taken: List[Dict[str, Any]] = []

        # Specific movement validation
        if movement in {"in", "out", "adjust"} and product_id:
            qty = float(quantity or 0)
            delta = qty if movement in {"in", "adjust"} else -abs(qty)
            if movement == "out":
                delta = -abs(qty)
            check = self.data.check_stock_availability(product_id, abs(qty) if movement == "out" else 0)
            ok_to_apply = True
            reason = "حرکت مجاز است"
            if movement == "out":
                available = float((check.data or {}).get("available_quantity") or 0)
                if abs(qty) > available:
                    ok_to_apply = False
                    reason = f"موجودی ناکافی: قابل فروش={available}, درخواستی={qty}"
            recommendations.append(
                {
                    "product_id": product_id,
                    "movement": movement,
                    "quantity": qty,
                    "allowed": ok_to_apply,
                    "reason": reason,
                    "availability": check.data,
                }
            )
            if apply and ok_to_apply and qty != 0:
                moved = self.data.update_inventory(
                    product_id=product_id,
                    quantity_delta=delta if movement != "adjust" else qty,
                    transaction_type=movement,
                    description=user_goal or f"حرکت انبار توسط عامل: {movement}",
                )
                actions_taken.append(
                    {
                        "status": "applied" if moved.success else "failed",
                        "message": moved.message,
                        "data": moved.data,
                    }
                )
            elif apply and not ok_to_apply:
                actions_taken.append({"status": "blocked", "reason": reason})

        # Health recommendations
        for item in low.data or []:
            recommendations.append(
                {
                    "type": "low_stock",
                    "product_id": item.get("product_id"),
                    "product_name": item.get("product_name"),
                    "available_quantity": item.get("available_quantity"),
                    "minimum_stock": item.get("minimum_stock"),
                    "reason": "زیر حداقل موجودی",
                }
            )

        # Flag pending sales that exceed stock
        for sale in pending_sales.data or []:
            pid = str(sale.get("product_id"))
            need = float(sale.get("quantity") or 0)
            check = self.data.check_stock_availability(pid, need)
            if check.success and not (check.data or {}).get("available"):
                recommendations.append(
                    {
                        "type": "pending_sale_risk",
                        "sales_id": sale.get("sales_id"),
                        "product_id": pid,
                        "requested": need,
                        "available_quantity": (check.data or {}).get("available_quantity"),
                        "reason": "سفارش در انتظار بیش از موجودی قابل فروش است",
                    }
                )

        analysis = self._build_analysis(
            inv_rows,
            product_map,
            low.data or [],
            pending_sales.data or [],
            pending_purchases.data or [],
            recommendations,
        )
        used_llm = False
        raw_llm = None

        llm_result = self._llm_or_none(
            system_prompt=(
                "You are the Warehouse Manager Agent for a Persian SME. "
                "Return ONLY valid JSON with keys: analysis (Persian string), "
                "recommendations (array of objects describing stock risks and actions). "
                "Never allow negative stock. Pending purchases/sales must not be treated "
                "as completed inventory movements."
            ),
            user_prompt=(
                f"هدف کاربر: {user_goal or 'گزارش سلامت انبار'}\n"
                f"موجودی:\n{self._compact_json(inv_rows)}\n"
                f"کمبودها:\n{self._compact_json(low.data or [])}\n"
                f"فروش‌های pending:\n{self._compact_json(pending_sales.data or [])}\n"
                f"خریدهای pending:\n{self._compact_json(pending_purchases.data or [])}\n"
                f"یافته‌های قاعده‌محور:\n{self._compact_json(recommendations[:30])}"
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
                    # Keep structural checks + append LLM notes
                    for r in recs:
                        if isinstance(r, dict):
                            recommendations.append({**r, "source": "llm"})

        elapsed = round(time.perf_counter() - start, 4)
        result = AgentResult(
            True,
            self.name,
            action,
            f"بررسی انبار انجام شد؛ {len(recommendations)} مورد شناسایی شد.",
            analysis=analysis,
            recommendations=recommendations,
            actions_taken=actions_taken,
            used_llm=used_llm,
            execution_time=elapsed,
            raw_llm=raw_llm,
        )
        self._log(
            action,
            {
                "apply": apply,
                "goal": user_goal,
                "product_id": product_id,
                "quantity": quantity,
                "movement": movement,
            },
            result,
        )
        return result

    def _build_analysis(
        self,
        inv_rows: List[Dict[str, Any]],
        product_map: Dict[str, Dict[str, Any]],
        low_items: List[Dict[str, Any]],
        pending_sales: List[Dict[str, Any]],
        pending_purchases: List[Dict[str, Any]],
        recommendations: List[Dict[str, Any]],
    ) -> str:
        total_qty = sum(float(r.get("quantity") or 0) for r in inv_rows)
        total_reserved = sum(float(r.get("reserved_quantity") or 0) for r in inv_rows)
        total_available = sum(float(r.get("available_quantity") or 0) for r in inv_rows)
        lines = [
            f"تعداد رکورد موجودی: {len(inv_rows)} / محصولات شناخته‌شده: {len(product_map)}",
            f"جمع موجودی: {total_qty:,.0f} | رزرو: {total_reserved:,.0f} | قابل فروش: {total_available:,.0f}",
            f"محصولات کم‌موجودی: {len(low_items)}",
            f"سفارش فروش pending: {len(pending_sales)} | درخواست خرید pending: {len(pending_purchases)}",
            "توجه: وضعیت pending به‌صورت خودکار موجودی را تغییر نمی‌دهد.",
        ]
        risks = [r for r in recommendations if r.get("type") == "pending_sale_risk"]
        if risks:
            lines.append(f"هشدار: {len(risks)} سفارش فروش در انتظار با ریسک کسری موجودی.")
        return "\n".join(lines)
