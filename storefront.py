"""Iran HP storefront, server configurator, quote cart, and product advisor."""

from __future__ import annotations

import json
from pathlib import Path
import re
from typing import Any, Dict, List, Optional
from uuid import uuid4

import streamlit as st

from agents.llm_client import LLMClient
from config import get_settings
from database.excel_manager import OperationResult
from services.iran_hp_catalog import (
    USD_RATE_URL,
    adjust_default_prices_for_usd,
    compatible_parts,
    is_configurable_server,
    load_iran_hp_catalog,
    load_usd_market_rate,
)
from services.order_delivery import (
    build_order_message,
    normalize_iranian_mobile,
    send_telegram_order,
)


ASSET_DIR = Path(__file__).resolve().parent / "assets"
FALLBACK_IMAGES = {
    "server": ASSET_DIR / "server-rack.svg",
    "tower": ASSET_DIR / "server-tower.svg",
    "dl360-gen10": ASSET_DIR / "server-dl360-gen10.jpg",
    "dl380-gen10": ASSET_DIR / "server-dl380-gen10.jpg",
    "dl560-gen10": ASSET_DIR / "server-dl560-gen10.webp",
    "parts": ASSET_DIR / "server-components.svg",
}
SECTION_LABELS = {
    "server": "سرور و شاسی",
    "cpu": "پردازنده",
    "memory": "حافظه RAM",
    "storage": "ذخیره‌سازی",
    "controller": "کنترلر RAID",
    "accessory": "متعلقات",
}
PART_LABELS = {
    "cpu": "پردازنده",
    "memory": "حافظه RAM",
    "storage": "دیسک",
    "controller": "کنترلر RAID",
}
PAGE_SIZE = 12

STORE_MOTION_STYLES = """
<style>
@keyframes iran-hp-card-enter {
    from { opacity: 0; transform: translateY(12px); }
    to { opacity: 1; transform: translateY(0); }
}
@keyframes iran-hp-advisor-pulse {
    0%, 100% { box-shadow: 0 0 0 0 rgba(8, 121, 107, 0.3); }
    50% { box-shadow: 0 0 0 8px rgba(8, 121, 107, 0); }
}
.st-key-iran-hp-hero {
    border-radius: 1.5rem;
    background: linear-gradient(125deg, rgba(8, 121, 107, 0.09), rgba(20, 49, 66, 0.04));
    box-shadow: 0 14px 36px rgba(20, 49, 66, 0.08);
    animation: iran-hp-card-enter 650ms ease both;
    transition: transform 220ms ease, box-shadow 220ms ease;
}
.st-key-iran-hp-hero:hover {
    transform: translateY(-2px);
    box-shadow: 0 18px 42px rgba(20, 49, 66, 0.12);
}
.st-key-iran-hp-hero-visual {
    padding: 0.75rem;
    border-radius: 1rem;
    background: rgba(255, 255, 255, 0.78);
}
.st-key-iran_hp_advisor_messages {
    animation: iran-hp-card-enter 300ms ease both;
    background: transparent;
    border: 0;
    box-shadow: none;
    padding: 0;
}
.st-key-iran_hp_advisor_popover {
    position: fixed !important;
    left: 1.25rem !important;
    right: auto !important;
    bottom: 1.25rem !important;
    z-index: 1000;
    width: 3.5rem !important;
}
.st-key-iran_hp_advisor_popover [data-testid="stPopoverButton"] {
    box-sizing: border-box;
    display: flex;
    align-items: center;
    justify-content: center;
    width: 3.5rem;
    height: 3.5rem;
    min-height: 3.5rem;
    padding: 0;
    border-radius: 50%;
}
.st-key-iran_hp_advisor_popover [data-testid="stPopoverButton"] [data-testid="stMarkdownContainer"] {
    position: absolute;
    width: 1px;
    height: 1px;
    overflow: hidden;
    clip-path: inset(50%);
    white-space: nowrap;
}
.st-key-iran_hp_advisor_popover [data-testid="stPopoverButton"] > div[aria-hidden="true"] {
    display: none;
}
.st-key-iran_hp_advisor_popover [data-testid="stPopoverButton"] [data-testid="stIconMaterial"] {
    font-size: 1.4rem;
}
.st-key-iran_hp_advisor_popover button {
    border-radius: 999px;
    animation: iran-hp-advisor-pulse 2.4s ease-in-out infinite;
}
@media (max-width: 640px) {
    .st-key-iran_hp_advisor_popover {
        left: 0.75rem !important;
        bottom: 0.75rem !important;
    }
}
@media (prefers-reduced-motion: reduce) {
    .st-key-iran-hp-hero,
    .st-key-iran-hp-hero:hover,
    .st-key-iran-hp-hero-visual,
    .st-key-iran_hp_advisor_messages,
    .st-key-iran_hp_advisor_popover button {
        animation: none;
        transition: none;
    }
}
</style>
"""


def _product_motion_styles(products: List[Dict[str, Any]]) -> str:
    card_selectors = ",\n".join(
        f".st-key-product-card-{re.sub(r'[^A-Za-z0-9_-]', '-', str(item['id']))}"
        for item in products
    )
    if not card_selectors:
        return ""
    return f"""
    <style>
    {card_selectors} {{
        animation: iran-hp-card-enter 420ms ease both;
        transition: transform 180ms ease, box-shadow 180ms ease;
    }}
    {card_selectors}:hover,
    {card_selectors}:focus-within {{
        transform: translateY(-4px);
        box-shadow: 0 14px 28px rgba(20, 49, 66, 0.12);
    }}
    @media (prefers-reduced-motion: reduce) {{
        {card_selectors},
        {card_selectors}:hover,
        {card_selectors}:focus-within {{
            animation: none;
            transition: none;
        }}
    }}
    </style>
    """


def product_price_label(product: Dict[str, Any]) -> str:
    low = int(product.get("price_min") or 0)
    high = int(product.get("price_max") or 0)
    currency = product.get("currency") or "تومان"
    if low <= 0:
        return "استعلام قیمت"
    if high > low:
        return f"از {low:,.0f} تا {high:,.0f} {currency}"
    return f"{low:,.0f} {currency}"


def _fallback_image(product: Dict[str, Any]) -> Path:
    if product.get("product_type") == "server":
        name = str(product.get("name") or "").casefold()
        if "gen10" in name:
            if "dl360" in name:
                return FALLBACK_IMAGES["dl360-gen10"]
            if "dl560" in name:
                return FALLBACK_IMAGES["dl560-gen10"]
            if "dl380" in name:
                return FALLBACK_IMAGES["dl380-gen10"]
        return FALLBACK_IMAGES["tower"] if "ml350" in name else FALLBACK_IMAGES["server"]
    return FALLBACK_IMAGES["parts"]


def _render_product_gallery(
    products: List[Dict[str, Any]],
    section_key: str,
) -> None:
    if not products:
        st.info("با این فیلترها محصولی پیدا نشد.")
        return

    grid = st.grid("auto", min_column_width=230, gap="small")
    for product in products:
        product_id = str(product["id"])
        with grid.cell():
            with st.container(
                border=True,
                height="stretch",
                key=f"product-card-{product_id}",
            ):
                image_source = product.get("image_url") or str(_fallback_image(product))
                st.image(
                    image_source,
                    alt=str(product.get("image_alt") or product["name"]),
                    width="stretch",
                )
                kind = str(product.get("product_type") or "")
                generation = product.get("generation")
                generation_label = (
                    f"نسل {generation} · " if kind == "server" and generation else ""
                )
                st.caption(
                    f"{generation_label}{SECTION_LABELS.get(kind, 'تجهیزات')} · "
                    f"کد سایت: {product.get('sku') or product_id}"
                )
                st.markdown(f"**{product['name']}**")
                if product.get("description"):
                    st.caption(product["description"])
                if product.get("availability_confirmed", True):
                    stock_label = (
                        "موجود در سایت"
                        if product.get("in_stock")
                        else "ناموجود در سایت"
                    )
                else:
                    stock_label = "موجودی تأیید نشده"
                st.badge(
                    stock_label,
                    icon=(
                        ":material/check_circle:"
                        if product.get("availability_confirmed", True)
                        and product.get("in_stock")
                        else ":material/info:"
                    ),
                    color=(
                        "green"
                        if product.get("availability_confirmed", True)
                        and product.get("in_stock")
                        else "orange"
                    ),
                )
                st.markdown(f"**{product_price_label(product)}**")
                if product.get("price_is_estimate"):
                    estimate_basis = {
                        "current_usd": "تعدیل‌شده با نرخ دلار آزاد",
                        "last_known": "آخرین قیمت مشاهده‌شده",
                        "similar_generation": "مقایسه با سرورهای هم‌نسل",
                        "nearest_generation": "مقایسه با نزدیک‌ترین نسل موجود",
                        "catalog_range": "برآورد از سرورهای قیمت‌دار کاتالوگ",
                        "sample_snapshot": "نمونهٔ ثابت",
                    }.get(
                        str(product.get("price_estimate_basis")),
                        "نمونهٔ تخمینی",
                    )
                    st.caption(f"قیمت {estimate_basis} است و باید تأیید شود.")
                if kind == "server" and is_configurable_server(product):
                    if st.button(
                        "انتخاب و پیکربندی",
                        key=f"configure_server_{product_id}_{section_key}",
                        icon=":material/tune:",
                        type="primary",
                        width="stretch",
                    ):
                        st.session_state.config_server_id = product_id
                        st.session_state.pending_store_section = "پیکربندی"
                        st.rerun()
                else:
                    if st.button(
                        "افزودن به سبد استعلام",
                        key=f"add_product_{product_id}_{section_key}",
                        icon=":material/add_shopping_cart:",
                        width="stretch",
                    ):
                        st.session_state.setdefault("iran_hp_cart", []).append(
                            {
                                "cart_id": uuid4().hex,
                                "server_id": None,
                                "items": [
                                    {"product_id": product_id, "quantity": 1}
                                ],
                            }
                        )
                        st.session_state.pending_store_section = "سبد خرید"
                        st.rerun()


def _render_catalog(
    catalog: List[Dict[str, Any]],
    *,
    product_type: Optional[str],
    section_key: str,
) -> None:
    products = [
        item
        for item in catalog
        if product_type is None or item.get("product_type") == product_type
    ]
    is_server_catalog = product_type == "server"
    generation = "همه نسل‌ها"
    if is_server_catalog:
        generation_options = ["همه نسل‌ها"] + [
            f"نسل {number}"
            for number in sorted(
                {
                    int(item["generation"])
                    for item in products
                    if item.get("generation") in {8, 9, 10, 11, 12}
                }
            )
        ]
        generation_key = f"catalog_generation_{section_key}"
        if st.session_state.get(generation_key) not in generation_options:
            st.session_state[generation_key] = generation_options[0]
        generation = st.segmented_control(
            "نسل سرور",
            generation_options,
            key=generation_key,
            selection_mode="single",
            required=True,
            width="stretch",
        )
        search_col, stock_col, sort_col = st.columns(
            [2, 1, 1.3],
            vertical_alignment="bottom",
        )
        category = "همه دسته‌ها"
    else:
        category_order = [
            "پردازنده",
            "حافظه RAM",
            "ذخیره‌سازی",
            "کنترلر RAID",
            "متعلقات",
        ]
        available_categories = {
            SECTION_LABELS.get(str(item.get("product_type")), "تجهیزات")
            for item in products
        }
        category_values = ["همه قطعات"] + [
            label for label in category_order if label in available_categories
        ]
        category_key = f"catalog_category_{section_key}"
        if st.session_state.get(category_key) not in category_values:
            st.session_state[category_key] = category_values[0]
        category = st.pills(
            "دستهٔ قطعات",
            category_values,
            key=category_key,
            selection_mode="single",
            required=True,
            width="stretch",
            wrap=True,
        )
        search_col, stock_col, sort_col = st.columns(
            [2, 1, 1.3],
            vertical_alignment="bottom",
        )
        if category is None:
            category = category_values[0]

    query = search_col.text_input(
        "جست‌وجو در کاتالوگ",
        placeholder="مثلاً DL380، Xeon یا DDR4",
        key=f"catalog_search_{section_key}",
    ).strip().casefold()
    available_only = stock_col.toggle(
        "فقط موجودها",
        key=f"catalog_stock_{section_key}",
    )
    order = sort_col.selectbox(
        "مرتب‌سازی",
        ["موجودها در ابتدا", "ارزان‌ترین", "گران‌ترین"],
        key=f"catalog_sort_{section_key}",
    )

    filtered: List[Dict[str, Any]] = []
    for item in products:
        searchable = " ".join(
            [
                str(item.get("name") or ""),
                str(item.get("sku") or ""),
                " ".join(item.get("categories") or []),
            ]
        ).casefold()
        item_generation = item.get("generation")
        if query and query not in searchable:
            continue
        if (
            is_server_catalog
            and generation != "همه نسل‌ها"
            and generation != f"نسل {item_generation}"
        ):
            continue
        if (
            category not in {"همه دسته‌ها", "همه قطعات"}
            and category != SECTION_LABELS.get(str(item.get("product_type")))
        ):
            continue
        if available_only and not item.get("in_stock"):
            continue
        filtered.append(item)

    if order == "موجودها در ابتدا":
        filtered.sort(key=lambda item: (not item.get("in_stock"), item["name"]))
    elif order == "ارزان‌ترین":
        filtered.sort(
            key=lambda item: (
                int(item.get("price_min") or 0) <= 0,
                int(item.get("price_min") or 0),
            )
        )
    else:
        filtered.sort(
            key=lambda item: (
                int(item.get("price_min") or 0) <= 0,
                -int(item.get("price_min") or 0),
            )
        )

    page_count = max(1, (len(filtered) + PAGE_SIZE - 1) // PAGE_SIZE)
    filter_signature = (query, category, generation, available_only, order)
    signature_key = f"catalog_filter_signature_{section_key}"
    page_key = f"catalog_page_{section_key}"
    if st.session_state.get(signature_key) != filter_signature:
        st.session_state[signature_key] = filter_signature
        st.session_state[page_key] = 1
    page_number = st.number_input(
        "صفحه نتایج",
        min_value=1,
        max_value=page_count,
        step=1,
        key=page_key,
    )
    start = (int(page_number) - 1) * PAGE_SIZE
    page_products = filtered[start : start + PAGE_SIZE]
    st.caption(f"نمایش صفحهٔ {int(page_number)} از {page_count}")
    _render_product_gallery(
        page_products,
        section_key,
    )


def _select_part(
    label: str,
    items: List[Dict[str, Any]],
    *,
    key: str,
) -> str:
    by_id = {str(item["id"]): item for item in items}

    def format_option(product_id: str) -> str:
        if not product_id:
            return "فعلاً انتخاب نمی‌کنم"
        product = by_id[product_id]
        stock = "موجود" if product.get("in_stock") else "ناموجود"
        return (
            f"{product['name']} · {product_price_label(product)} · {stock}"
        )

    return st.selectbox(
        label,
        options=["", *by_id],
        format_func=format_option,
        key=key,
    )


def _render_configurator(
    catalog: List[Dict[str, Any]],
) -> None:
    servers = [item for item in catalog if is_configurable_server(item)]
    if not servers:
        st.warning("مدل سرور قابل پیکربندی در کاتالوگ فعلی پیدا نشد.")
        return

    server_by_id = {str(item["id"]): item for item in servers}
    server_ids = list(server_by_id)
    selected_server_id = str(st.session_state.get("config_server_id") or "")
    if selected_server_id not in server_by_id:
        selected_server_id = server_ids[0]
        st.session_state.config_server_id = selected_server_id
    selected_server_id = st.selectbox(
        "مدل سرور",
        options=server_ids,
        format_func=lambda product_id: server_by_id[product_id]["name"],
        key="config_server_id",
    )
    server = server_by_id[selected_server_id]
    parts = compatible_parts(server, catalog)

    image_col, details_col = st.columns([0.85, 1.15], vertical_alignment="center")
    with image_col:
        st.image(
            server.get("image_url") or str(_fallback_image(server)),
            alt=str(server.get("image_alt") or server["name"]),
            width="stretch",
        )
    with details_col:
        st.subheader(server["name"])
        price_title = (
            "برآورد نمونه"
            if server.get("price_is_estimate")
            else "قیمت روز سایت"
        )
        st.write(f"{price_title}: **{product_price_label(server)}**")
        if server.get("price_is_estimate"):
            st.caption("این مبلغ تخمینی است؛ قیمت قطعی را از تیم فروش بپرسید.")
        else:
            st.caption(
                "قیمت سرور در سایت ممکن است به کانفیگ‌های آماده وابسته باشد؛ "
                "مبلغ نهایی پس از بررسی فروش اعلام می‌شود."
            )
    st.markdown("#### انتخاب قطعات سازگار")
    st.caption(
        "گزینه‌ها بر اساس نسل پردازنده، نوع حافظه و فرم‌فاکتور درج‌شده در کاتالوگ محدود شده‌اند. "
        "اگر مشخصات کافی نباشد، قطعهٔ حدسی نمایش داده نمی‌شود."
    )
    family_match = re.search(r"\bDL\s*(\d{3})", str(server.get("name") or ""), re.I)
    model_number = int(family_match.group(1)) if family_match else None
    max_cpus = 4 if model_number in {560, 580} else 2

    with st.form(f"server_config_form_{selected_server_id}"):
        cpu_id = _select_part(
            "پردازنده",
            parts["cpu"],
            key=f"config_cpu_{selected_server_id}",
        )
        cpu_count = st.number_input(
            "تعداد پردازنده در هر سرور",
            min_value=1,
            max_value=max_cpus,
            value=1,
            step=1,
            key=f"config_cpu_count_{selected_server_id}",
        )
        memory_id = _select_part(
            "حافظه RAM",
            parts["memory"],
            key=f"config_memory_{selected_server_id}",
        )
        memory_count = st.number_input(
            "تعداد ماژول RAM در هر سرور",
            min_value=1,
            value=1,
            step=1,
            key=f"config_memory_count_{selected_server_id}",
        )
        storage_id = _select_part(
            "دیسک",
            parts["storage"],
            key=f"config_storage_{selected_server_id}",
        )
        storage_count = st.number_input(
            "تعداد دیسک در هر سرور",
            min_value=1,
            value=1,
            step=1,
            key=f"config_storage_count_{selected_server_id}",
        )
        controller_id = _select_part(
            "کنترلر RAID",
            parts["controller"],
            key=f"config_controller_{selected_server_id}",
        )
        server_count = st.number_input(
            "تعداد سرور",
            min_value=1,
            value=1,
            step=1,
            key=f"config_server_count_{selected_server_id}",
        )
        submitted = st.form_submit_button(
            "افزودن کانفیگ به سبد",
            type="primary",
            icon=":material/add_shopping_cart:",
            width="stretch",
        )

    for kind, choices in parts.items():
        if not choices:
            st.caption(
                f"برای «{PART_LABELS[kind]}» قطعهٔ سازگاری که از اطلاعات سایت قابل‌تأیید باشد پیدا نشد."
            )

    if not submitted:
        return

    selected_parts = [
        (cpu_id, int(cpu_count)),
        (memory_id, int(memory_count)),
        (storage_id, int(storage_count)),
        (controller_id, 1),
    ]
    items = [
        {
            "product_id": selected_server_id,
            "quantity": int(server_count),
            "per_server": 1,
        }
    ]
    for product_id, per_server in selected_parts:
        if product_id:
            items.append(
                {
                    "product_id": product_id,
                    "quantity": per_server * int(server_count),
                    "per_server": per_server,
                }
            )
    st.session_state.setdefault("iran_hp_cart", []).append(
        {
            "cart_id": uuid4().hex,
            "server_id": selected_server_id,
            "server_count": int(server_count),
            "items": items,
        }
    )
    st.session_state.pending_store_section = "سبد خرید"
    st.rerun()


def _render_cart(
    catalog_by_id: Dict[str, Dict[str, Any]],
) -> None:
    cart = st.session_state.setdefault("iran_hp_cart", [])
    if not cart:
        st.info("سبد استعلام خالی است. از بخش سرورها یک مدل انتخاب یا قطعه‌ای اضافه کنید.")
        return

    st.caption("این مرحله درخواست استعلام است؛ پرداخت یا رزرو موجودی انجام نمی‌شود.")
    for entry in list(cart):
        cart_id = str(entry.get("cart_id") or "")
        server = catalog_by_id.get(str(entry.get("server_id") or ""))
        title = server["name"] if server else "درخواست قطعات"
        with st.container(border=True):
            title_col, remove_col = st.columns([5, 1], vertical_alignment="center")
            title_col.markdown(f"#### {title}")
            if remove_col.button(
                "حذف",
                key=f"remove_cart_{cart_id}",
                icon=":material/delete:",
            ):
                st.session_state.iran_hp_cart = [
                    item
                    for item in cart
                    if str(item.get("cart_id") or "") != cart_id
                ]
                st.rerun()
            for item in entry.get("items", []):
                product = catalog_by_id.get(str(item.get("product_id")))
                if not product:
                    continue
                quantity = int(item.get("quantity") or 1)
                per_server = item.get("per_server")
                quantity_label = (
                    f"{int(per_server)} در هر سرور · جمع {quantity}"
                    if per_server is not None and server
                    else f"تعداد {quantity}"
                )
                st.write(
                    f"- {product['name']} · {quantity_label} · "
                    f"{product_price_label(product)}"
                )
            st.caption(
                "قیمت‌های سایت ممکن است بازه‌ای باشند؛ مبلغ نهایی و سازگاری نهایی را فروش تأیید می‌کند."
            )

    st.markdown("#### دریافت استعلام در تلگرام")
    st.write(
        "پس از ثبت شماره و تأیید ارسال، شماره تماس و فهرست کانفیگ به مقصد فروش "
        "که در تنظیمات تلگرام مشخص شده ارسال می‌شود."
    )
    settings = get_settings()
    if not settings.telegram_bot_token.get_secret_value() or not settings.telegram_chat_id:
        st.warning(
            "ارسال هنوز فعال نیست. TELEGRAM_BOT_TOKEN و TELEGRAM_CHAT_ID را "
            "در فایل محیطی یا تنظیمات استقرار قرار دهید."
        )
    with st.form("iran_hp_checkout_form", clear_on_submit=False):
        phone = st.text_input(
            "شماره موبایل برای پیگیری",
            placeholder="09xxxxxxxxx",
            max_chars=20,
            required=True,
        )
        consent = st.checkbox(
            "موافقم شماره موبایل و کانفیگ انتخاب‌شده برای پیگیری به تیم فروش در تلگرام ارسال شود.",
        )
        submitted = st.form_submit_button(
            "ثبت درخواست استعلام",
            type="primary",
            icon=":material/send:",
            width="stretch",
        )

    if submitted:
        normalized_phone = normalize_iranian_mobile(phone)
        if not normalized_phone:
            st.error("شماره موبایل معتبر ایران وارد کنید؛ نمونه: 09123456789.")
        elif not consent:
            st.error("برای ارسال شماره و کانفیگ، تأیید شما لازم است.")
        else:
            message = build_order_message(normalized_phone, cart, catalog_by_id)
            result = send_telegram_order(
                bot_token=settings.telegram_bot_token.get_secret_value(),
                chat_id=settings.telegram_chat_id,
                message=message,
            )
            if result.success:
                st.session_state.iran_hp_cart = []
                st.success(result.message)
            else:
                st.error(result.message)
                if result.errors:
                    st.caption(" · ".join(str(error) for error in result.errors))


def _offline_advice(question: str, selected_server: Optional[Dict[str, Any]]) -> str:
    lowered = question.casefold()
    if any(word in lowered for word in ("مجازی", "ماشین مجازی", "virtual")):
        advice = (
            "برای مجازی‌سازی، تعداد هستهٔ پردازنده، ظرفیت و امکان ارتقای RAM، "
            "و افزونگی ذخیره‌سازی را با تعداد ماشین‌های هم‌زمان تطبیق دهید."
        )
    elif any(word in lowered for word in ("دیتابیس", "پایگاه داده", "database")):
        advice = (
            "برای پایگاه داده، الگوی خواندن/نوشتن، IOPS، ظرفیت RAM و سطح RAID "
            "مهم‌اند؛ ظرفیت دیسک به‌تنهایی معیار کافی نیست."
        )
    elif any(word in lowered for word in ("فایل", "بکاپ", "ذخیره", "storage")):
        advice = (
            "برای فایل‌سرور و بکاپ، ظرفیت خالص موردنیاز، RAID، تعداد دیسک و "
            "برنامهٔ بازیابی را مشخص کنید؛ برای سازگاری، مدل SFF/LFF را ملاک بگیرید."
        )
    elif any(word in lowered for word in ("هوش مصنوعی", "گرافیک", "gpu", "ai")):
        advice = (
            "برای بار GPU، توان پاور، فضای اسلات، خنک‌سازی و پشتیبانی شاسی باید "
            "مستقل تأیید شود؛ کاتالوگ فعلی مشخصات کارت گرافیک سازگار را کامل نمی‌کند."
        )
    else:
        advice = (
            "برای پیشنهاد دقیق، نوع کاربری، تعداد کاربران یا ماشین‌های هم‌زمان، "
            "بودجه و میزان رشد مورد انتظار را بگویید."
        )
    if selected_server:
        price_label = (
            "برآورد نمونهٔ غیرقطعی"
            if selected_server.get("price_is_estimate")
            else "قیمت روز سایت"
        )
        advice += (
            f"\n\nمدل انتخاب‌شده: {selected_server['name']} "
            f"({price_label}: {product_price_label(selected_server)})."
        )
    return advice


def _advisor_context(
    catalog: List[Dict[str, Any]],
    selected_server: Optional[Dict[str, Any]],
) -> str:
    if selected_server:
        parts = compatible_parts(selected_server, catalog)
        candidate_items = [
            item
            for group in parts.values()
            for item in group[:8]
        ]
        selected = {
            "server": {
                "name": selected_server["name"],
                "price": product_price_label(selected_server),
                "in_stock": selected_server["in_stock"],
                "price_is_estimate": selected_server.get(
                    "price_is_estimate", False
                ),
            },
            "compatible_catalog_options": [
                {
                    "name": item["name"],
                    "category": item["product_type"],
                    "price": product_price_label(item),
                    "in_stock": item["in_stock"],
                    "price_is_estimate": item.get("price_is_estimate", False),
                }
                for item in candidate_items
            ],
        }
    else:
        selected = {
            "available_servers": [
                {
                    "name": item["name"],
                    "price": product_price_label(item),
                    "in_stock": item["in_stock"],
                    "price_is_estimate": item.get("price_is_estimate", False),
                }
                for item in catalog
                if is_configurable_server(item)
            ][:12]
        }
    return json.dumps(selected, ensure_ascii=False)


def _render_advisor(
    catalog: List[Dict[str, Any]],
    selected_server: Optional[Dict[str, Any]],
    llm_client: Optional[LLMClient],
) -> None:
    advisor = st.bottom.popover(
        "گفتگو با مشاور",
        type="primary",
        icon=":material/smart_toy:",
        key="iran_hp_advisor_popover",
        width="content",
    )
    with advisor:
        with st.container(width=320):
            st.caption("برای انتخاب سرور، سازگاری قطعات یا قیمت روز سؤال کنید.")
            messages = st.session_state.setdefault("iran_hp_advisor_messages", [])
            if not messages:
                messages.append(
                    {
                        "role": "assistant",
                        "content": "برای چه کاری سرور می‌خواهید؟ "
                        "مثلاً مجازی‌سازی، دیتابیس، فایل‌سرور یا وب‌سایت.",
                    }
                )
            message_history = st.container(
                height=140,
                key="iran_hp_advisor_messages",
            )

            with st.form("iran_hp_advisor_form", clear_on_submit=True, border=False):
                question = st.text_input(
                    "شرح نیاز شما",
                    placeholder="کاربری، بودجه یا سؤال درباره قطعات",
                    max_chars=600,
                )
                submitted = st.form_submit_button(
                    "ارسال پیام",
                    icon=":material/send:",
                    width="stretch",
                )

            if submitted:
                question = question.strip()
                if not question:
                    st.error("سؤال یا نوع کاربری را بنویسید.")
                else:
                    messages.append({"role": "user", "content": question})
                    context = _advisor_context(catalog, selected_server)
                    reply = ""
                    if llm_client:
                        prompt_messages = [
                            {
                                "role": "system",
                                "content": (
                                    "شما مشاور فنی فروشگاه ایران HP هستید و به فارسی پاسخ می‌دهید. "
                                    "در اولین پاسخ دربارهٔ کاربرد، بودجه و تعداد کاربران سؤال کنید. "
                                    "فقط قیمت‌ها و قطعات سازگار موجود در context را نام ببرید؛ "
                                    "اگر price_is_estimate برابر true بود، قیمت را نمونه و غیرقطعی اعلام کنید. "
                                    "سازگاری، مشخصات یا موجودی را حدس نزنید. "
                                    "اگر داده کافی نیست، این محدودیت را واضح بگویید و تأیید کارشناس بخواهید. "
                                    f"دادهٔ زندهٔ کاتالوگ: {context}"
                                ),
                            },
                            *messages[-8:],
                        ]
                        with st.spinner("در حال بررسی نیاز و قطعات سازگار..."):
                            result: OperationResult = llm_client.chat(
                                prompt_messages,
                                temperature=0.25,
                                max_tokens=500,
                            )
                        if result.success:
                            reply = str((result.data or {}).get("content") or "").strip()
                    if not reply:
                        reply = _offline_advice(question, selected_server)
                    messages.append({"role": "assistant", "content": reply})

            with message_history:
                for message in messages[-12:]:
                    with st.chat_message(message["role"]):
                        st.markdown(message["content"])


def render_store(
    llm_client: Optional[LLMClient] = None,
    *,
    initial_section: str = "سرورها",
) -> None:
    st.html(STORE_MOTION_STYLES)
    st.caption("IRAN HP  /  SERVER CONFIGURATOR")
    with st.container(border=True, key="iran-hp-hero"):
        hero_left, hero_right = st.columns([1.2, 0.8], vertical_alignment="center")
        with hero_left:
            st.title("سرور مناسب را پیدا کنید؛ کانفیگ را خودتان ببندید")
            st.write(
                "مدل سرور را انتخاب کنید، قطعات سازگار را ببینید و درخواست قیمت روز را "
                "برای پیگیری به تیم فروش بفرستید."
            )
            st.caption(
                "قیمت‌های سایت و نرخ دلار آزاد جداگانه نمایش داده می‌شوند؛ "
                "برآوردهای نمونه با برچسب مشخص شده‌اند."
            )
        with hero_right.container(key="iran-hp-hero-visual"):
            st.image(
                str(ASSET_DIR / "server-dl560-gen10.webp"),
                alt="سرور HPE ProLiant DL560 Gen10",
                width="stretch",
            )

    catalog_snapshot = load_iran_hp_catalog()
    usd_market_rate = load_usd_market_rate()
    catalog = catalog_snapshot.products
    if (
        not catalog_snapshot.is_live
        and usd_market_rate.is_live
        and any(
            item.get("price_estimate_basis") == "sample_snapshot"
            for item in catalog
        )
    ):
        catalog = adjust_default_prices_for_usd(
            catalog,
            usd_market_rate.rate_toman,
        )

    catalog_by_id = {str(item["id"]): item for item in catalog}
    st.html(_product_motion_styles(catalog))
    servers = [item for item in catalog if item.get("product_type") == "server"]
    parts = [item for item in catalog if item.get("product_type") != "server"]
    cart = st.session_state.setdefault("iran_hp_cart", [])
    with st.container(border=True):
        catalog_col, rate_col = st.columns(2)
        with catalog_col:
            if catalog_snapshot.is_live:
                estimated_count = sum(
                    bool(item.get("price_is_estimate"))
                    for item in catalog
                )
                st.metric(
                    "قیمت محصولات",
                    (
                        f"قیمت سایت + {estimated_count} برآورد"
                        if estimated_count
                        else "دریافت‌شده از سایت"
                    ),
                )
                st.caption(
                    f"منبع: Iran HP · آخرین دریافت: {catalog_snapshot.refreshed_at}"
                )
                if estimated_count:
                    st.caption(
                        "قیمت مدل‌های بدون نرخ مستقیم از مدل‌های هم‌نسل یا نزدیک برآورد شده‌اند."
                    )
            else:
                st.metric("قیمت محصولات", "نمونه / تخمینی")
                st.caption(
                    f"{catalog_snapshot.notice} "
                    "قیمت و موجودی نهایی را با فروش تأیید کنید."
                )
                if any(
                    item.get("price_estimate_basis") == "current_usd"
                    for item in catalog
                ):
                    st.caption(
                        "مبالغ نمونه با نرخ دلار آزاد امروز تعدیل شده‌اند؛ "
                        "این محاسبه قیمت قطعی نیست."
                    )
        with rate_col:
            st.metric(
                "نرخ فروش دلار آزاد",
                f"{usd_market_rate.rate_toman:,.0f} تومان",
            )
            if usd_market_rate.is_live:
                st.caption(
                    f"منبع: [الان‌چند]({USD_RATE_URL}) · "
                    f"دریافت: {usd_market_rate.refreshed_at}"
                )
            else:
                st.caption(
                    f"نرخ نمونهٔ ثابت ({usd_market_rate.refreshed_at}). "
                    f"{usd_market_rate.notice}"
                )

    section_key = (
        "store_section_config"
        if initial_section == "پیکربندی"
        else "store_section_main"
    )
    if section_key not in st.session_state:
        st.session_state[section_key] = initial_section
    pending_section = st.session_state.pop("pending_store_section", None)
    if pending_section:
        st.session_state[section_key] = pending_section
    section = st.segmented_control(
        "بخش فروشگاه",
        ["سرورها", "قطعات", "پیکربندی", "سبد خرید"],
        key=section_key,
        selection_mode="single",
        label_visibility="collapsed",
    )

    if section == "سرورها":
        st.subheader("سرورها بر اساس نسل")
        st.caption(
            "نسل سرور را انتخاب کنید؛ برای ساخت کانفیگ کامل، "
            "گزینهٔ «انتخاب و پیکربندی» را بزنید."
        )
        _render_catalog(servers, product_type="server", section_key=section_key)
    elif section == "قطعات":
        st.subheader("فروش قطعات سرور")
        _render_catalog(parts, product_type=None, section_key=section_key)
    elif section == "پیکربندی":
        st.subheader("کانفیگ‌ساز سرور")
        _render_configurator(catalog)
    elif section == "سبد خرید":
        st.subheader(f"سبد استعلام ({len(cart)} درخواست)")
        _render_cart(catalog_by_id)

    if st.button(
        "به‌روزرسانی کاتالوگ و قیمت‌ها",
        key=f"refresh_catalog_{section_key}",
        icon=":material/refresh:",
    ):
        load_iran_hp_catalog.clear()
        load_usd_market_rate.clear()
        st.rerun()

    selected_server = catalog_by_id.get(
        str(st.session_state.get("config_server_id") or "")
    )
    _render_advisor(catalog, selected_server, llm_client)
