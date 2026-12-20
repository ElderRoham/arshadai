"""Telegram delivery for customer-approved server quote requests."""

from __future__ import annotations

import logging
import re
from typing import Any, Dict, List

import httpx

from database.excel_manager import OperationResult

logger = logging.getLogger(__name__)


_DIGIT_TRANSLATION = str.maketrans(
    "۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩",
    "01234567890123456789",
)


def normalize_iranian_mobile(value: str) -> str:
    """Normalize Iranian mobile input to 09xxxxxxxxx or return an empty string."""
    digits = re.sub(r"\D", "", str(value or "").translate(_DIGIT_TRANSLATION))
    if digits.startswith("0098"):
        digits = "0" + digits[4:]
    elif digits.startswith("98") and len(digits) == 12:
        digits = "0" + digits[2:]
    elif len(digits) == 10 and digits.startswith("9"):
        digits = "0" + digits
    return digits if re.fullmatch(r"09\d{9}", digits) else ""


def _price_label(product: Dict[str, Any]) -> str:
    low = int(product.get("price_min") or 0)
    high = int(product.get("price_max") or 0)
    currency = product.get("currency") or "تومان"
    if low <= 0:
        return "استعلام قیمت"
    if high > low:
        return f"{low:,.0f} تا {high:,.0f} {currency}"
    return f"{low:,.0f} {currency}"


def build_order_message(
    phone: str,
    cart: List[Dict[str, Any]],
    catalog_by_id: Dict[str, Dict[str, Any]],
) -> str:
    lines = [
        "درخواست کانفیگ و استعلام قیمت — Iran HP",
        f"شماره تماس مشتری: {phone}",
        "",
    ]
    estimate_included = False
    for index, entry in enumerate(cart, start=1):
        lines.append(f"درخواست {index}:")
        for item in entry.get("items", []):
            product = catalog_by_id.get(str(item.get("product_id")))
            if not product:
                continue
            quantity = int(item.get("quantity") or 1)
            price_label = (
                "برآورد نمونه"
                if product.get("price_is_estimate")
                else "قیمت سایت"
            )
            estimate_included = estimate_included or bool(
                product.get("price_is_estimate")
            )
            lines.append(
                f"• {product['name']} — تعداد: {quantity} — "
                f"{price_label}: {_price_label(product)}"
            )
        if entry.get("server_id"):
            lines.append("  (کانفیگ بر اساس قطعات انتخاب‌شده؛ تأیید نهایی با فروش)")
        lines.append("")
    if estimate_included:
        lines.append(
            "توجه: قیمت‌های برآوردی بر اساس مدل‌های هم‌نسل/نزدیک یا آخرین کاتالوگ‌اند؛ "
            "قیمت و موجودی نهایی نیازمند تأیید فروش است."
        )
    lines.append("قیمت و موجودی نهایی نیازمند تأیید فروش است.")
    return "\n".join(lines)


def send_telegram_order(
    *,
    bot_token: str,
    chat_id: str,
    message: str,
) -> OperationResult:
    if not bot_token or not chat_id:
        return OperationResult(
            False,
            "ارسال تلگرام پیکربندی نشده است؛ TELEGRAM_BOT_TOKEN و TELEGRAM_CHAT_ID را تنظیم کنید.",
            errors=["telegram configuration missing"],
        )
    if len(message) > 4096:
        return OperationResult(
            False,
            "متن درخواست از محدودیت تلگرام بیشتر است؛ تعداد اقلام را کم کنید.",
            errors=["telegram message exceeds 4096 characters"],
        )

    try:
        with httpx.Client(timeout=15.0) as client:
            response = client.post(
                f"https://api.telegram.org/bot{bot_token}/sendMessage",
                json={"chat_id": chat_id, "text": message},
            )
            response.raise_for_status()
            payload = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("Telegram order delivery failed: %s", type(exc).__name__)
        return OperationResult(
            False,
            "ارسال درخواست به تلگرام ناموفق بود؛ تنظیمات اتصال را بررسی کنید.",
            errors=[type(exc).__name__],
        )

    if not isinstance(payload, dict) or not payload.get("ok"):
        description = (
            str(payload.get("description") or "پاسخ نامعتبر از تلگرام")
            if isinstance(payload, dict)
            else "پاسخ نامعتبر از تلگرام"
        )
        logger.warning("Telegram rejected order request: %s", description[:160])
        return OperationResult(
            False,
            "تلگرام درخواست را نپذیرفت؛ مقصد و دسترسی ربات را بررسی کنید.",
            errors=[description],
        )
    return OperationResult(True, "درخواست برای تیم فروش ارسال شد.")
