"""Iran HP Persian RTL storefront and business-management dashboard."""

from __future__ import annotations

import json
import hmac
import logging
from typing import Any, Dict, List, Optional

import pandas as pd
import plotly.express as px
import streamlit as st

from agents.orchestrator import AgentOrchestrator
from config import get_settings
from services.data_service import DataService
from storefront import render_store
from utils.logging_setup import setup_logging

setup_logging()
logger = logging.getLogger(__name__)
settings = get_settings()

st.set_page_config(
    page_title="Iran HP | فروشگاه سرور",
    page_icon="🖥️",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ---------------------------------------------------------------------------
# RTL + styling
# ---------------------------------------------------------------------------

RTL_CSS = """
<style>
html, body, .stApp, [data-testid="stAppViewContainer"] {
    font-family: "Segoe UI", Tahoma, sans-serif;
    direction: rtl;
}

.stMarkdown, .stText, input, textarea, label, p {
    direction: rtl;
    text-align: right;
}

.hero-title {
    font-size: 1.9rem;
    font-weight: 700;
    color: #172B3A;
    margin-bottom: 0.25rem;
}

.hero-sub {
    color: #526574;
    margin-bottom: 1.5rem;
}

.store-kicker {
    color: #08796B;
    font-size: 0.82rem;
    font-weight: 700;
    letter-spacing: 0.04rem;
}

.alert-box {
    background: #FFF4F2;
    border-right: 4px solid #C45151;
    padding: 0.85rem 1rem;
    border-radius: 12px;
    margin: 0.5rem 0 1rem;
    color: #702D2D;
}

.empty-state {
    background: #FFFFFF;
    border: 1px dashed #AABBC5;
    border-radius: 12px;
    padding: 2rem;
    text-align: center;
    color: #526574;
}

.agents-top-strip {
    margin: 0 0 1.25rem 0;
}
.agents-top-title {
    font-size: 1.05rem;
    font-weight: 700;
    color: #172B3A;
    margin: 0 0 0.65rem 0;
}
.agent-card {
    background: #FFFFFF;
    border: 1px solid #DCE5EA;
    border-radius: 16px;
    padding: 1.1rem 1.2rem;
    margin-bottom: 0.8rem;
    box-shadow: 0 8px 20px rgba(20, 49, 66, 0.06);
    border-top: 4px solid #08796B;
    min-height: 150px;
}
.agent-card.top {
    min-height: 132px;
    padding: 0.95rem 1rem;
    transition: transform 0.15s ease, box-shadow 0.15s ease;
}
.agent-card.top:hover {
    transform: translateY(-2px);
    box-shadow: 0 12px 24px rgba(20, 49, 66, 0.12);
}
.agent-card h3 {
    margin: 0 0 0.35rem 0;
    color: #172B3A;
    font-size: 1.05rem;
}
.agent-card.top p {
    font-size: 0.86rem;
    line-height: 1.45;
    color: #526574;
    margin: 0.45rem 0 0.55rem;
}
.agent-badge {
    display: inline-block;
    padding: 0.15rem 0.55rem;
    border-radius: 999px;
    font-size: 0.78rem;
    margin-left: 0.25rem;
    background: #EAF0F3;
    color: #263D4C;
}
.agent-badge.ok { background: #DDF4EB; color: #205B46; }
.agent-badge.warn { background: #FFF2D6; color: #704D12; }
.agent-badge.err { background: #FCE4E1; color: #702D2D; }
.status-dot {
    display: inline-block;
    width: 10px;
    height: 10px;
    border-radius: 50%;
    margin-left: 6px;
}
.status-dot.connected { background: #25885E; }
.status-dot.disconnected { background: #C45151; }
.status-dot.unknown, .status-dot.error { background: #A66B18; }
</style>
"""

st.markdown(RTL_CSS, unsafe_allow_html=True)


# ---------------------------------------------------------------------------
# Session helpers
# ---------------------------------------------------------------------------

def get_service() -> DataService:
    if "data_service" not in st.session_state:
        st.session_state.data_service = DataService()
    return st.session_state.data_service


def refresh_service() -> DataService:
    st.session_state.data_service = DataService()
    if "orchestrator" in st.session_state:
        del st.session_state["orchestrator"]
    return st.session_state.data_service


def get_orchestrator() -> AgentOrchestrator:
    if "orchestrator" not in st.session_state:
        # Ensure .env defaults are reloaded for a fresh session
        from config import reload_settings

        reload_settings()
        st.session_state.orchestrator = AgentOrchestrator(get_service())
    return st.session_state.orchestrator


def show_result(result, success_toast: Optional[str] = None) -> bool:
    if result.success:
        if success_toast:
            st.success(success_toast)
        return True
    st.error(result.message or "خطا در انجام عملیات")
    if result.errors:
        st.caption(" | ".join(str(e) for e in result.errors))
    return False


def records_to_df(records: Optional[List[Dict[str, Any]]]) -> pd.DataFrame:
    if not records:
        return pd.DataFrame()
    return pd.DataFrame(records)


def fmt_number(value: Any) -> str:
    try:
        return f"{float(value):,.0f}"
    except (TypeError, ValueError):
        return str(value)


# ---------------------------------------------------------------------------
# Sidebar navigation
# ---------------------------------------------------------------------------

PAGES = {
    "store": "فروشگاه Iran HP",
    "hpe": "کانفیگ سرور HPE",
    "agents": "عامل‌های هوشمند",
    "overview": "نمای کلی کسب‌وکار",
    "products": "محصولات",
    "inventory": "موجودی انبار",
    "purchases": "خریدها",
    "sales": "فروش‌ها",
    "partners": "تأمین‌کنندگان و مشتریان",
    "agent_logs": "لاگ عامل‌ها",
    "excel": "مدیریت اکسل",
}

NAV_GROUPS = {
    "shopping": {
        "label": "خرید و پیشنهاد",
        "pages": ["store", "hpe"],
    },
    "management": {
        "label": "مدیریت کسب‌وکار",
        "pages": [
            "overview",
            "agents",
            "products",
            "inventory",
            "purchases",
            "sales",
            "partners",
            "agent_logs",
            "excel",
        ],
    },
}
PAGE_GROUP = {
    page_id: group_id
    for group_id, group in NAV_GROUPS.items()
    for page_id in group["pages"]
}

if "nav_page" not in st.session_state:
    st.session_state.nav_page = "store"
st.session_state.setdefault("manager_authenticated", False)

# Apply navigation requested by top agent cards BEFORE the radio widget exists
if "pending_nav_page" in st.session_state:
    pending = st.session_state.pop("pending_nav_page")
    if pending in PAGES:
        st.session_state.nav_page = pending
        st.session_state.nav_group = PAGE_GROUP[pending]

nav_group_id = st.session_state.get("nav_group")
if nav_group_id not in NAV_GROUPS:
    nav_group_id = PAGE_GROUP.get(st.session_state.nav_page, "shopping")
    st.session_state.nav_group = nav_group_id
if st.session_state.nav_page not in NAV_GROUPS[nav_group_id]["pages"]:
    st.session_state.nav_page = NAV_GROUPS[nav_group_id]["pages"][0]

with st.sidebar:
    st.markdown("### Iran HP")
    st.caption("فروش سرور، کانفیگ و پشتیبانی")
    selected_group = st.segmented_control(
        "بخش اصلی",
        options=list(NAV_GROUPS),
        format_func=lambda key: NAV_GROUPS[key]["label"],
        key="nav_group",
        required=True,
    )
    nav_group = selected_group if selected_group in NAV_GROUPS else "shopping"
    group_pages = NAV_GROUPS[nav_group]["pages"]
    if st.session_state.nav_page not in group_pages:
        st.session_state.nav_page = group_pages[0]
    page = st.radio(
        "صفحهٔ موردنظر",
        options=group_pages,
        format_func=lambda k: PAGES[k],
        key="nav_page",
    )
    if nav_group == "shopping":
        st.caption("کاتالوگ زنده، استعلام کالا و پیشنهاد انتخاب سرور")
    else:
        st.caption("مدیریت داده‌های کسب‌وکار و گزارش‌های عملیاتی")


def logout_manager() -> None:
    st.session_state.manager_authenticated = False
    st.session_state.nav_group = "shopping"
    st.session_state.nav_page = "store"


if nav_group == "management":
    if st.session_state.manager_authenticated:
        with st.sidebar:
            st.divider()
            st.button(
                "خروج از مدیریت",
                key="manager_logout",
                icon=":material/logout:",
                width="stretch",
                on_click=logout_manager,
            )
            if st.button(
                "بارگذاری مجدد داده",
                key="manager_reload_data",
                width="stretch",
            ):
                refresh_service()
                st.success("داده بارگذاری شد.")
                st.rerun()
            st.caption(f"فایل: `{settings.excel_file}`")
    else:
        with st.sidebar:
            st.caption("برای دسترسی به بخش‌های داخلی، ابتدا وارد مدیریت شوید.")

if nav_group == "management" and not st.session_state.manager_authenticated:
    st.title("ورود به مدیریت")
    management_password = settings.management_password.get_secret_value()
    if not management_password:
        st.error(
            "بخش مدیریت قفل است. ابتدا مقدار MANAGEMENT_PASSWORD را در "
            "تنظیمات secrets محیط اجرا وارد کنید."
        )
    else:
        with st.form("manager_login_form", clear_on_submit=True):
            username = st.text_input(
                "شناسهٔ مدیر",
                value=settings.management_username,
                autocomplete="username",
            )
            password = st.text_input(
                "رمز مدیریت",
                type="password",
                autocomplete="current-password",
            )
            submitted = st.form_submit_button(
                "ورود",
                type="primary",
                icon=":material/login:",
            )
        if submitted:
            username_matches = hmac.compare_digest(
                username.encode("utf-8"),
                settings.management_username.encode("utf-8"),
            )
            password_matches = hmac.compare_digest(
                password.encode("utf-8"),
                management_password.encode("utf-8"),
            )
            if username_matches and password_matches:
                st.session_state.manager_authenticated = True
                st.rerun()
            else:
                st.error("شناسه یا رمز مدیریت نادرست است.")
    st.stop()


service = get_service()
orchestrator = get_orchestrator()

if page == "hpe":
    render_store(orchestrator.llm, initial_section="پیکربندی")
    st.stop()


def render_top_agent_cards() -> None:
    """Show the smart agents as a prominent strip at the top of the app."""
    agents = orchestrator.list_agents()
    llm_status = orchestrator.llm.status_payload()
    status = llm_status.get("status", "unknown")
    status_fa = {
        "connected": "متصل",
        "disconnected": "قطع",
        "error": "خطا",
        "unknown": "تست‌نشده",
    }.get(status, status)
    badge_class = {
        "connected": "ok",
        "disconnected": "err",
        "error": "err",
        "unknown": "warn",
    }.get(status, "warn")

    st.markdown('<div class="agents-top-strip">', unsafe_allow_html=True)
    head_l, head_r = st.columns([2.2, 1.3])
    with head_l:
        st.markdown(
            '<div class="agents-top-title">عامل‌های هوشمند سامانه</div>',
            unsafe_allow_html=True,
        )
    with head_r:
        st.markdown(
            f'<div style="text-align:left;padding-top:0.15rem">'
            f'<span class="status-dot {status}"></span>'
            f'<span class="agent-badge {badge_class}">وضعیت: {status_fa}</span> '
            f'<span class="agent-badge">{llm_status.get("model")}</span>'
            f"</div>",
            unsafe_allow_html=True,
        )

    cols = st.columns(max(1, min(len(agents), 4)))
    for idx, agent in enumerate(agents):
        color = agent.get("color", "#2b6cb0")
        agent_mode = (
            "پایش قاعده‌محور"
            if agent["id"] == "validator_agent"
            else "LLM مشترک"
        )
        with cols[idx]:
            st.markdown(
                f"""
                <div class="agent-card top" style="border-top-color:{color}">
                  <h3>{agent.get('display_name')}</h3>
                  <div class="agent-badge">آماده</div>
                  <div class="agent-badge">{agent_mode}</div>
                  <p>{agent.get('description')}</p>
                </div>
                """,
                unsafe_allow_html=True,
            )
            b1, b2 = st.columns(2)
            if b1.button("گفتگو", key=f"top_chat_{agent['id']}", width="stretch"):
                st.session_state.pending_nav_page = "agents"
                st.session_state.pending_chat_agent = agent["display_name"]
                st.session_state["agents_default_tab"] = "chat"
                st.rerun()
            if b2.button("اجرا", key=f"top_run_{agent['id']}", width="stretch"):
                st.session_state.pending_nav_page = "agents"
                st.session_state.pending_chat_agent = agent["display_name"]
                st.session_state["agents_default_tab"] = "run"
                st.session_state["run_agent_preselect"] = agent["display_name"]
                st.rerun()
    st.markdown("</div>", unsafe_allow_html=True)
    st.divider()


# ---------------------------------------------------------------------------
# Pages
# ---------------------------------------------------------------------------

def page_overview() -> None:
    st.markdown(f'<div class="hero-title">{settings.app_name}</div>', unsafe_allow_html=True)
    st.markdown(
        '<div class="hero-sub">داشبورد مدیریتی با عامل‌های خرید، فروش، انبار و پایش کیفیت</div>',
        unsafe_allow_html=True,
    )

    summary = service.get_business_summary()
    if not show_result(summary):
        return
    data = summary.data or {}

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("کل محصولات", data.get("total_products", 0))
    c2.metric("کل مشتریان", data.get("total_customers", 0))
    c3.metric("کل تأمین‌کنندگان", data.get("total_suppliers", 0))
    c4.metric("موجودی کل (تعداد)", fmt_number(data.get("total_inventory_quantity", 0)))

    c5, c6, c7 = st.columns(3)
    c5.metric("درخواست خرید در انتظار", data.get("pending_purchase_requests", 0))
    c6.metric("سفارش فروش در انتظار", data.get("pending_sales_orders", 0))
    c7.metric("محصولات کم‌موجودی", data.get("low_stock_count", 0))

    st.subheader("هشدار موجودی پایین")
    low = data.get("low_stock_products") or []
    if not low:
        st.markdown('<div class="empty-state">در حال حاضر محصول کم‌موجودی وجود ندارد.</div>', unsafe_allow_html=True)
    else:
        st.markdown(
            f'<div class="alert-box">{len(low)} محصول زیر حداقل موجودی هستند.</div>',
            unsafe_allow_html=True,
        )
        df = records_to_df(low)
        cols = [
            c
            for c in [
                "product_id",
                "product_name",
                "available_quantity",
                "minimum_stock",
                "quantity",
                "reserved_quantity",
            ]
            if c in df.columns
        ]
        st.dataframe(
            df[cols],
            alt="محصولات زیر حداقل موجودی همراه با تعداد قابل‌فروش و رزروشده",
            width="stretch",
            hide_index=True,
        )

    # Charts
    left, right = st.columns(2)
    sales = service.get_sales_history()
    purchases = service.get_purchase_history()

    with left:
        st.subheader("وضعیت سفارش‌های فروش")
        if sales.success and sales.data:
            sdf = records_to_df(sales.data)
            fig = px.pie(sdf, names="status", title="توزیع وضعیت فروش", hole=0.35)
            fig.update_layout(font_family="Calibri")
            st.plotly_chart(
                fig,
                alt="وضعیت سفارش‌های فروش به تفکیک مرحله",
                width="stretch",
            )
        else:
            st.info("داده‌ای برای نمودار فروش نیست.")

    with right:
        st.subheader("وضعیت درخواست‌های خرید")
        if purchases.success and purchases.data:
            pdf = records_to_df(purchases.data)
            fig = px.pie(pdf, names="status", title="توزیع وضعیت خرید", hole=0.35)
            fig.update_layout(font_family="Calibri")
            st.plotly_chart(
                fig,
                alt="وضعیت درخواست‌های خرید به تفکیک مرحله",
                width="stretch",
            )
        else:
            st.info("داده‌ای برای نمودار خرید نیست.")


def page_products() -> None:
    st.header("مدیریت محصولات")
    tab_list, tab_add, tab_edit = st.tabs(["فهرست و جستجو", "افزودن محصول", "ویرایش / حذف"])

    with tab_list:
        q = st.text_input("جستجو (نام، دسته، شناسه)", key="product_search")
        result = service.search_products(q) if q else service.get_products()
        if show_result(result):
            df = records_to_df(result.data)
            if df.empty:
                st.markdown('<div class="empty-state">محصولی ثبت نشده است.</div>', unsafe_allow_html=True)
            else:
                st.dataframe(
                    df,
                    alt="فهرست محصولات ثبت‌شده و مشخصات کاتالوگ",
                    width="stretch",
                    hide_index=True,
                )

    with tab_add:
        with st.form("add_product"):
            col1, col2 = st.columns(2)
            with col1:
                product_name = st.text_input("نام محصول *")
                category = st.text_input("دسته‌بندی *")
                unit = st.text_input("واحد", value="عدد")
                supplier_id = st.text_input("شناسه تأمین‌کننده")
            with col2:
                purchase_price = st.number_input("قیمت خرید", min_value=0.0, value=0.0, step=1000.0)
                selling_price = st.number_input("قیمت فروش", min_value=0.0, value=0.0, step=1000.0)
                minimum_stock = st.number_input("حداقل موجودی", min_value=0.0, value=10.0, step=1.0)
                description = st.text_area("توضیحات")
            submitted = st.form_submit_button("ثبت محصول")
            if submitted:
                if not product_name.strip() or not category.strip():
                    st.error("نام محصول و دسته‌بندی الزامی است.")
                else:
                    res = service.create_product(
                        {
                            "product_name": product_name,
                            "category": category,
                            "unit": unit,
                            "purchase_price": purchase_price,
                            "selling_price": selling_price,
                            "minimum_stock": minimum_stock,
                            "supplier_id": supplier_id,
                            "description": description,
                        }
                    )
                    if show_result(res, "محصول با موفقیت ثبت شد."):
                        st.rerun()

    with tab_edit:
        products = service.get_products()
        if not products.success or not products.data:
            st.info("محصولی برای ویرایش وجود ندارد.")
            return
        options = {
            f"{p['product_id']} – {p['product_name']}": p for p in products.data
        }
        selected = st.selectbox("انتخاب محصول", list(options.keys()))
        product = options[selected]
        with st.form("edit_product"):
            product_name = st.text_input("نام محصول", value=str(product.get("product_name") or ""))
            category = st.text_input("دسته‌بندی", value=str(product.get("category") or ""))
            unit = st.text_input("واحد", value=str(product.get("unit") or "عدد"))
            purchase_price = st.number_input(
                "قیمت خرید",
                min_value=0.0,
                value=float(product.get("purchase_price") or 0),
                step=1000.0,
            )
            selling_price = st.number_input(
                "قیمت فروش",
                min_value=0.0,
                value=float(product.get("selling_price") or 0),
                step=1000.0,
            )
            minimum_stock = st.number_input(
                "حداقل موجودی",
                min_value=0.0,
                value=float(product.get("minimum_stock") or 0),
                step=1.0,
            )
            description = st.text_area("توضیحات", value=str(product.get("description") or ""))
            col_a, col_b = st.columns(2)
            save = col_a.form_submit_button("ذخیره تغییرات")
            delete = col_b.form_submit_button("حذف محصول")
            if save:
                res = service.update_product(
                    str(product["product_id"]),
                    {
                        "product_name": product_name,
                        "category": category,
                        "unit": unit,
                        "purchase_price": purchase_price,
                        "selling_price": selling_price,
                        "minimum_stock": minimum_stock,
                        "description": description,
                    },
                )
                if show_result(res, "محصول به‌روزرسانی شد."):
                    st.rerun()
            if delete:
                res = service.delete_product(str(product["product_id"]))
                if show_result(res, "محصول حذف شد."):
                    st.rerun()


def page_inventory() -> None:
    st.header("موجودی انبار")
    inv = service.get_inventory()
    products = service.get_products()
    product_map = {
        str(p["product_id"]): p.get("product_name", "") for p in (products.data or [])
    }

    q = st.text_input("جستجو بر اساس شناسه یا نام محصول", key="inv_search")
    if show_result(inv):
        rows = inv.data or []
        enriched = []
        for r in rows:
            item = dict(r)
            item["product_name"] = product_map.get(str(r.get("product_id")), "")
            enriched.append(item)
        df = records_to_df(enriched)
        if q.strip() and not df.empty:
            qq = q.strip().lower()
            mask = (
                df["product_id"].astype(str).str.lower().str.contains(qq, na=False)
                | df["product_name"].astype(str).str.lower().str.contains(qq, na=False)
            )
            df = df.loc[mask]
        if df.empty:
            st.markdown('<div class="empty-state">رکورد موجودی یافت نشد.</div>', unsafe_allow_html=True)
        else:
            show_cols = [
                c
                for c in [
                    "inventory_id",
                    "product_id",
                    "product_name",
                    "quantity",
                    "reserved_quantity",
                    "available_quantity",
                    "warehouse_location",
                    "last_updated",
                ]
                if c in df.columns
            ]
            st.dataframe(
                df[show_cols],
                alt="وضعیت موجودی محصولات، رزروها و محل انبار",
                width="stretch",
                hide_index=True,
            )

    st.subheader("هشدار کم‌موجودی")
    low = service.get_low_stock_products()
    if show_result(low):
        if not low.data:
            st.success("همه محصولات در سطح امن موجودی هستند.")
        else:
            st.warning(f"{len(low.data)} محصول نیاز به تأمین دارند.")
            st.dataframe(
                records_to_df(low.data),
                alt="محصولات نیازمند تأمین بر اساس حداقل موجودی",
                width="stretch",
                hide_index=True,
            )

    st.subheader("تعدیل دستی موجودی")
    with st.form("adjust_inventory"):
        pid = st.text_input("شناسه محصول")
        delta = st.number_input("تغییر موجودی (+/-)", value=0.0, step=1.0)
        reserved_delta = st.number_input("تغییر رزرو (+/-)", value=0.0, step=1.0)
        note = st.text_input("توضیح", value="تعدیل دستی از داشبورد")
        if st.form_submit_button("اعمال"):
            if not pid.strip():
                st.error("شناسه محصول الزامی است.")
            else:
                res = service.update_inventory(
                    product_id=pid.strip(),
                    quantity_delta=delta,
                    reserved_delta=reserved_delta,
                    transaction_type="adjust",
                    description=note,
                )
                if show_result(res, "موجودی به‌روزرسانی شد."):
                    st.rerun()


def page_purchases() -> None:
    st.header("درخواست‌های خرید")
    status_filter = st.selectbox(
        "فیلتر وضعیت",
        ["همه", "pending", "approved", "rejected", "received", "cancelled"],
        format_func=lambda x: {
            "همه": "همه",
            "pending": "در انتظار",
            "approved": "تأیید شده",
            "rejected": "رد شده",
            "received": "دریافت شده",
            "cancelled": "لغو شده",
        }.get(x, x),
    )
    result = (
        service.get_purchase_history()
        if status_filter == "همه"
        else service.get_purchase_history(status=status_filter)
    )
    if show_result(result):
        df = records_to_df(result.data)
        if df.empty:
            st.markdown('<div class="empty-state">درخواست خریدی وجود ندارد.</div>', unsafe_allow_html=True)
        else:
            st.dataframe(
                df,
                alt="درخواست‌های خرید با وضعیت، تعداد و مبالغ ثبت‌شده",
                width="stretch",
                hide_index=True,
            )

    st.subheader("ثبت درخواست خرید جدید")
    st.caption("درخواست‌های در انتظار (pending) موجودی انبار را تغییر نمی‌دهند.")
    with st.form("add_purchase"):
        c1, c2 = st.columns(2)
        with c1:
            supplier_id = st.text_input("شناسه تأمین‌کننده *")
            product_id = st.text_input("شناسه محصول *")
        with c2:
            quantity = st.number_input("تعداد *", min_value=0.1, value=1.0, step=1.0)
            unit_price = st.number_input("قیمت واحد *", min_value=0.0, value=0.0, step=1000.0)
        if st.form_submit_button("ثبت درخواست"):
            res = service.create_purchase_request(
                {
                    "supplier_id": supplier_id.strip(),
                    "product_id": product_id.strip(),
                    "quantity": quantity,
                    "unit_price": unit_price,
                    "status": "pending",
                }
            )
            if show_result(res, "درخواست خرید ثبت شد."):
                st.rerun()

    st.subheader("تغییر وضعیت خرید")
    with st.form("purchase_status"):
        purchase_id = st.text_input("شناسه خرید")
        new_status = st.selectbox(
            "وضعیت جدید",
            ["pending", "approved", "rejected", "received", "cancelled"],
        )
        if st.form_submit_button("اعمال وضعیت"):
            res = service.update_purchase_status(purchase_id.strip(), new_status)
            if show_result(res, "وضعیت خرید به‌روزرسانی شد."):
                st.rerun()


def page_sales() -> None:
    st.header("سفارش‌های فروش")
    status_filter = st.selectbox(
        "فیلتر وضعیت",
        ["همه", "pending", "confirmed", "shipped", "completed", "cancelled"],
        format_func=lambda x: {
            "همه": "همه",
            "pending": "در انتظار",
            "confirmed": "تأیید شده",
            "shipped": "ارسال شده",
            "completed": "تکمیل شده",
            "cancelled": "لغو شده",
        }.get(x, x),
        key="sales_status_filter",
    )
    result = (
        service.get_sales_history()
        if status_filter == "همه"
        else service.get_sales_history(status=status_filter)
    )
    if show_result(result):
        df = records_to_df(result.data)
        if df.empty:
            st.markdown('<div class="empty-state">سفارش فروشی وجود ندارد.</div>', unsafe_allow_html=True)
        else:
            st.dataframe(
                df,
                alt="سفارش‌های فروش و وضعیت هر سفارش",
                width="stretch",
                hide_index=True,
            )

    st.subheader("ثبت سفارش فروش جدید")
    st.caption("سفارش‌های در انتظار موجودی را کم نمی‌کنند؛ کاهش موجودی فقط پس از ارسال/تکمیل است.")
    with st.form("add_sale"):
        c1, c2 = st.columns(2)
        with c1:
            customer_id = st.text_input("شناسه مشتری *")
            product_id = st.text_input("شناسه محصول *")
        with c2:
            quantity = st.number_input("تعداد *", min_value=0.1, value=1.0, step=1.0)
            unit_price = st.number_input("قیمت واحد *", min_value=0.0, value=0.0, step=1000.0)
            discount = st.number_input("تخفیف", min_value=0.0, value=0.0, step=1000.0)
        if st.form_submit_button("ثبت سفارش"):
            res = service.create_sales_order(
                {
                    "customer_id": customer_id.strip(),
                    "product_id": product_id.strip(),
                    "quantity": quantity,
                    "unit_price": unit_price,
                    "discount": discount,
                    "status": "pending",
                }
            )
            if show_result(res, "سفارش فروش ثبت شد."):
                if res.data and res.data.get("availability_warning"):
                    st.warning(res.data["availability_warning"])
                st.rerun()

    st.subheader("تغییر وضعیت فروش")
    with st.form("sales_status"):
        sales_id = st.text_input("شناسه فروش")
        new_status = st.selectbox(
            "وضعیت جدید",
            ["pending", "confirmed", "shipped", "completed", "cancelled"],
        )
        if st.form_submit_button("اعمال وضعیت"):
            res = service.update_sales_status(sales_id.strip(), new_status)
            if show_result(res, "وضعیت فروش به‌روزرسانی شد."):
                st.rerun()


def page_partners() -> None:
    st.header("تأمین‌کنندگان و مشتریان")
    tab_s, tab_c = st.tabs(["تأمین‌کنندگان", "مشتریان"])

    with tab_s:
        suppliers = service.get_suppliers()
        if show_result(suppliers):
            df = records_to_df(suppliers.data)
            if df.empty:
                st.markdown('<div class="empty-state">تأمین‌کننده‌ای ثبت نشده.</div>', unsafe_allow_html=True)
            else:
                st.dataframe(
                    df,
                    alt="اطلاعات تماس و مشخصات تأمین‌کنندگان",
                    width="stretch",
                    hide_index=True,
                )

        with st.expander("افزودن تأمین‌کننده"):
            with st.form("add_supplier"):
                name = st.text_input("نام تأمین‌کننده *")
                contact = st.text_input("فرد رابط")
                phone = st.text_input("تلفن")
                email = st.text_input("ایمیل")
                address = st.text_input("آدرس")
                if st.form_submit_button("ثبت"):
                    res = service.create_supplier(
                        {
                            "supplier_name": name,
                            "contact_person": contact,
                            "phone": phone,
                            "email": email,
                            "address": address,
                        }
                    )
                    if show_result(res, "تأمین‌کننده ثبت شد."):
                        st.rerun()

        with st.expander("ویرایش / حذف تأمین‌کننده"):
            if suppliers.success and suppliers.data:
                options = {
                    f"{s['supplier_id']} – {s['supplier_name']}": s for s in suppliers.data
                }
                key = st.selectbox("انتخاب", list(options.keys()), key="sup_edit_sel")
                row = options[key]
                with st.form("edit_supplier"):
                    name = st.text_input("نام", value=str(row.get("supplier_name") or ""))
                    contact = st.text_input("فرد رابط", value=str(row.get("contact_person") or ""))
                    phone = st.text_input("تلفن", value=str(row.get("phone") or ""))
                    email = st.text_input("ایمیل", value=str(row.get("email") or ""))
                    address = st.text_input("آدرس", value=str(row.get("address") or ""))
                    c1, c2 = st.columns(2)
                    if c1.form_submit_button("ذخیره"):
                        res = service.update_supplier(
                            str(row["supplier_id"]),
                            {
                                "supplier_name": name,
                                "contact_person": contact,
                                "phone": phone,
                                "email": email,
                                "address": address,
                            },
                        )
                        if show_result(res, "به‌روزرسانی شد."):
                            st.rerun()
                    if c2.form_submit_button("حذف"):
                        res = service.delete_supplier(str(row["supplier_id"]))
                        if show_result(res, "حذف شد."):
                            st.rerun()

    with tab_c:
        customers = service.get_customers()
        if show_result(customers):
            df = records_to_df(customers.data)
            if df.empty:
                st.markdown('<div class="empty-state">مشتری‌ای ثبت نشده.</div>', unsafe_allow_html=True)
            else:
                st.dataframe(
                    df,
                    alt="اطلاعات تماس و مشخصات مشتریان",
                    width="stretch",
                    hide_index=True,
                )

        with st.expander("افزودن مشتری"):
            with st.form("add_customer"):
                name = st.text_input("نام مشتری *")
                phone = st.text_input("تلفن")
                email = st.text_input("ایمیل")
                address = st.text_input("آدرس")
                ctype = st.selectbox("نوع مشتری", ["retail", "wholesale", "online"])
                if st.form_submit_button("ثبت"):
                    res = service.create_customer(
                        {
                            "customer_name": name,
                            "phone": phone,
                            "email": email,
                            "address": address,
                            "customer_type": ctype,
                        }
                    )
                    if show_result(res, "مشتری ثبت شد."):
                        st.rerun()

        with st.expander("ویرایش / حذف مشتری"):
            if customers.success and customers.data:
                options = {
                    f"{c['customer_id']} – {c['customer_name']}": c for c in customers.data
                }
                key = st.selectbox("انتخاب", list(options.keys()), key="cus_edit_sel")
                row = options[key]
                with st.form("edit_customer"):
                    name = st.text_input("نام", value=str(row.get("customer_name") or ""))
                    phone = st.text_input("تلفن", value=str(row.get("phone") or ""))
                    email = st.text_input("ایمیل", value=str(row.get("email") or ""))
                    address = st.text_input("آدرس", value=str(row.get("address") or ""))
                    ctype = st.selectbox(
                        "نوع",
                        ["retail", "wholesale", "online"],
                        index=["retail", "wholesale", "online"].index(
                            str(row.get("customer_type") or "retail")
                        )
                        if str(row.get("customer_type") or "retail")
                        in ["retail", "wholesale", "online"]
                        else 0,
                    )
                    c1, c2 = st.columns(2)
                    if c1.form_submit_button("ذخیره"):
                        res = service.update_customer(
                            str(row["customer_id"]),
                            {
                                "customer_name": name,
                                "phone": phone,
                                "email": email,
                                "address": address,
                                "customer_type": ctype,
                            },
                        )
                        if show_result(res, "به‌روزرسانی شد."):
                            st.rerun()
                    if c2.form_submit_button("حذف"):
                        res = service.delete_customer(str(row["customer_id"]))
                        if show_result(res, "حذف شد."):
                            st.rerun()


def _render_agent_result(result_dict: Dict[str, Any]) -> None:
    st.write(result_dict.get("message", ""))
    if result_dict.get("agent_name") == "validator_agent":
        st.caption("این عامل کنترل‌های قطعی و قاعده‌محور اجرا می‌کند.")
    elif result_dict.get("used_llm"):
        st.caption("این اجرا از مدل LLM استفاده کرده است.")
    else:
        st.caption("این اجرا با منطق قاعده‌محور انجام شد (مدل در دسترس نبود یا پاسخ JSON نداد).")
    if result_dict.get("analysis"):
        st.markdown("**تحلیل**")
        st.write(result_dict["analysis"])
    if result_dict.get("recommendations"):
        st.markdown("**پیشنهادها**")
        st.dataframe(
            records_to_df(result_dict["recommendations"]),
            alt="پیشنهادهای عامل برای خرید، فروش یا وضعیت انبار",
            width="stretch",
            hide_index=True,
        )
    if result_dict.get("actions_taken"):
        st.markdown("**اقدامات انجام‌شده**")
        st.dataframe(
            records_to_df(result_dict["actions_taken"]),
            alt="اقداماتی که عامل در این اجرا انجام داده یا رد کرده",
            width="stretch",
            hide_index=True,
        )
    validation = result_dict.get("validation") or {}
    if validation:
        st.subheader("نتیجهٔ اعتبارسنجی")
        st.caption(
            f"بررسی‌شده: {validation.get('checked', 0)} | "
            f"معتبر: {validation.get('valid', 0)} | "
            f"مسدود: {validation.get('blocked', 0)}"
        )
        if validation.get("errors"):
            st.error("؛ ".join(str(error) for error in validation["errors"]))
        if validation.get("issues"):
            st.warning(
                "موارد نامعتبر برای جلوگیری از تغییر ناامن مسدود شدند.",
                title="نیازمند بررسی مدیر",
            )
            st.dataframe(
                records_to_df(validation["issues"]),
                alt="دلایل رد اعتبارسنجی پیشنهادها و درخواست‌های خرید و فروش",
                width="stretch",
                hide_index=True,
            )
    if result_dict.get("raw_llm"):
        with st.expander("پاسخ خام مدل"):
            st.code(json.dumps(result_dict["raw_llm"], ensure_ascii=False, indent=2), language="json")
    st.caption(f"زمان اجرا: {result_dict.get('execution_time', 0)} ثانیه")


def page_agents() -> None:
    st.header("عامل‌های هوشمند")
    st.caption(
        "این عامل‌ها فقط برای مدیریت داخلی کسب‌وکار هستند و در اختیار مشتری فروشگاه نیستند."
    )

    # Apply agent preselect from top cards before chat/run widgets exist
    if "pending_chat_agent" in st.session_state:
        chosen = st.session_state.pop("pending_chat_agent")
        st.session_state.chat_agent_select = chosen
        st.session_state.run_agent_select = chosen

    llm_status = orchestrator.llm.status_payload()
    status = llm_status.get("status", "unknown")
    status_fa = {
        "connected": "متصل",
        "disconnected": "قطع",
        "error": "خطا",
        "unknown": "تست‌نشده",
    }.get(status, status)
    badge_class = {
        "connected": "ok",
        "disconnected": "err",
        "error": "err",
        "unknown": "warn",
    }.get(status, "warn")

    st.markdown(
        f'<span class="status-dot {status}"></span>'
        f'<span class="agent-badge {badge_class}">وضعیت مدل: {status_fa}</span> '
        f'<span class="agent-badge">endpoint: {llm_status.get("base_url")}</span> '
        f'<span class="agent-badge">model: {llm_status.get("model")}</span>',
        unsafe_allow_html=True,
    )

    tab_chat, tab_view, tab_connect, tab_run = st.tabs(
        ["گفتگو با عامل", "مشاهده عامل‌ها", "اتصال به مدل", "اجرای عامل / پایپ‌لاین"]
    )

    with tab_chat:
        st.subheader("گفتگوی زنده با عامل‌ها")
        st.caption(
            "پیام بفرستید و جواب بگیرید. اگر مدل وصل باشد پاسخ از LLM می‌آید؛ "
            "در غیر این صورت پاسخ قاعده‌محور بر اساس داده Excel است."
        )
        agent_labels = {a["display_name"]: a["id"] for a in orchestrator.list_agents()}
        chat_label = st.selectbox(
            "طرف گفتگو",
            list(agent_labels.keys()),
            key="chat_agent_select",
        )
        chat_agent_id = agent_labels[chat_label]

        history_key = f"chat_history_{chat_agent_id}"
        if history_key not in st.session_state:
            st.session_state[history_key] = []

        # Quick prompts
        st.markdown("**پیشنهاد سریع:**")
        quick_cols = st.columns(3)
        quick_prompts = {
            "purchase_manager": [
                "کدام محصولات نیاز به خرید دارند؟",
                "برای کمبودها چه تأمین‌کننده‌ای پیشنهاد می‌کنی؟",
                "وضعیت درخواست‌های خرید pending چیست؟",
            ],
            "sales_manager": [
                "کدام محصولات پرتقاضا هستند؟",
                "چند سفارش فروش در انتظار داریم؟",
                "یک فرصت فروش خوب پیشنهاد بده.",
            ],
            "warehouse_manager": [
                "وضعیت کلی انبار چطور است؟",
                "کدام کالاها کم‌موجودی هستند؟",
                "آیا سفارش‌های pending ریسک کسری دارند؟",
            ],
            "validator_agent": [
                "کدام درخواست‌های معلق معتبر هستند؟",
                "چرا یک سفارش فروش برای تأیید مسدود شده است؟",
                "چه کنترل‌هایی پیش از ثبت پیشنهادهای خرید و فروش انجام می‌شود؟",
            ],
        }
        for i, prompt in enumerate(quick_prompts.get(chat_agent_id, [])[:3]):
            if quick_cols[i].button(
                prompt,
                key=f"quick_{chat_agent_id}_{i}",
                width="stretch",
            ):
                st.session_state["pending_chat_prompt"] = prompt

        # Render history
        for msg in st.session_state[history_key]:
            with st.chat_message(msg["role"]):
                st.markdown(msg["content"])
                if msg.get("meta"):
                    st.caption(msg["meta"])

        pending = st.session_state.pop("pending_chat_prompt", None)
        user_text = st.chat_input(f"پیام برای {chat_label}…")
        if pending and not user_text:
            user_text = pending

        if user_text:
            st.session_state[history_key].append({"role": "user", "content": user_text})
            with st.chat_message("user"):
                st.markdown(user_text)

            history_for_model = [
                {"role": m["role"], "content": m["content"]}
                for m in st.session_state[history_key]
                if m["role"] in {"user", "assistant"}
            ][:-1]  # exclude the message just appended; chat() adds it

            with st.chat_message("assistant"):
                with st.spinner("عامل در حال پاسخ…"):
                    reply = orchestrator.chat_with_agent(
                        chat_agent_id,
                        user_text,
                        history=history_for_model,
                    )
                if reply.success:
                    st.markdown(reply.reply)
                    meta = (
                        f"{'مدل LLM' if reply.used_llm else 'حالت بدون مدل'} "
                        f"| {reply.execution_time}s"
                    )
                    st.caption(meta)
                    st.session_state[history_key].append(
                        {
                            "role": "assistant",
                            "content": reply.reply,
                            "meta": meta,
                        }
                    )
                else:
                    st.error(reply.reply or "خطا در گفتگو")
                    if reply.errors:
                        st.caption(" | ".join(reply.errors))

        clear_c1, clear_c2 = st.columns([1, 3])
        if clear_c1.button("پاک کردن گفتگو", key=f"clear_chat_{chat_agent_id}"):
            st.session_state[history_key] = []
            st.rerun()

    with tab_view:
        st.caption("جزئیات و قابلیت‌های هر عامل (کارت‌های خلاصه همیشه بالای برنامه هستند).")
        agents = orchestrator.list_agents()
        for agent in agents:
            color = agent.get("color", "#2b6cb0")
            caps = "، ".join(agent.get("capabilities") or [])
            with st.expander(agent.get("display_name", ""), expanded=False):
                st.markdown(
                    f"""
                    <div class="agent-card" style="border-top-color:{color}">
                      <div class="agent-badge">id: {agent.get('id')}</div>
                      <p style="color:#4a5568;margin-top:0.7rem">{agent.get('description')}</p>
                      <p style="color:#2d3748"><b>قابلیت‌ها:</b> {caps}</p>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
        st.info(
            "همه عامل‌ها فقط از طریق DataService به Excel دسترسی دارند و یک LLMClient مشترک دارند."
        )

    with tab_connect:
        st.subheader("تنظیمات اتصال 9Router")
        st.caption("مقادیر پیش‌فرض از `.env` خوانده می‌شوند؛ اینجا برای جلسه جاری قابل تغییرند.")
        cfg = orchestrator.llm.config
        with st.form("llm_connect_form"):
            base_url = st.text_input("LLM Base URL", value=cfg.base_url)
            api_key = st.text_input(
                "API Key (کلید 9Router؛ مقدار your_api_key کار نمی‌کند)",
                value=cfg.api_key,
                type="password",
            )
            model = st.text_input("Model", value=cfg.model)
            temperature = st.slider("Temperature", 0.0, 1.5, float(cfg.temperature), 0.05)
            c1, c2, c3 = st.columns(3)
            save_test = c1.form_submit_button("ذخیره و تست اتصال", width="stretch")
            only_save = c2.form_submit_button("فقط ذخیره", width="stretch")
            list_models = c3.form_submit_button("دریافت فهرست مدل‌ها", width="stretch")

        if save_test or only_save:
            if save_test:
                result = orchestrator.connect_llm(
                    base_url=base_url,
                    api_key=api_key,
                    model=model,
                    temperature=temperature,
                )
                if result["success"]:
                    st.success(result["message"])
                    if result.get("data"):
                        st.json(result["data"])
                else:
                    st.error(result["message"])
                    st.warning(
                        "حتی بدون اتصال مدل، عامل‌ها با منطق قاعده‌محور قابل اجرا هستند."
                    )
            else:
                orchestrator.llm.update_config(
                    base_url=base_url,
                    api_key=api_key,
                    model=model,
                    temperature=temperature,
                )
                st.success("تنظیمات در session ذخیره شد.")

        if list_models:
            orchestrator.llm.update_config(base_url=base_url, api_key=api_key, model=model)
            models = orchestrator.list_models()
            if models["success"]:
                st.success("فهرست مدل‌ها دریافت شد.")
                st.write(models["models"] or ["(لیست خالی)"])
            else:
                st.error(models["message"])

        if st.button("تست مجدد اتصال"):
            probe = orchestrator.test_llm()
            if probe["success"]:
                st.success(probe["message"])
                st.json(probe.get("data") or {})
            else:
                st.error(probe["message"])

    with tab_run:
        st.subheader("اجرای عامل")
        agent_ids = {a["display_name"]: a["id"] for a in orchestrator.list_agents()}
        run_options = list(agent_ids.keys())
        preselect = st.session_state.pop("run_agent_preselect", None)
        if preselect in run_options:
            st.session_state["run_agent_select"] = preselect
        selected_label = st.selectbox(
            "انتخاب عامل",
            run_options,
            key="run_agent_select",
        )
        selected_id = agent_ids[selected_label]
        user_goal = st.text_area(
            "هدف / دستور (اختیاری)",
            value="وضعیت فعلی کسب‌وکار را تحلیل کن و پیشنهاد بده.",
            height=80,
        )
        apply_label = (
            "تأیید درخواست‌های معتبر خرید و فروش"
            if selected_id == "validator_agent"
            else "اعمال پیشنهادها روی داده (ایجاد درخواست خرید/فروش یا حرکت انبار)"
        )
        apply_changes = st.checkbox(apply_label, value=False)
        if selected_id == "validator_agent":
            st.caption(
                "بدون انتخاب، فقط گزارش ساخته می‌شود. در حالت اعمال، خرید معتبر به «تأییدشده» "
                "و فروش معتبر به «تأییدشده» می‌رود؛ دریافت خرید یا خروج کالا انجام نمی‌شود."
            )
        else:
            st.caption("اگر تیک نباشد، فقط تحلیل و پیشنهاد نمایش داده می‌شود (dry-run).")

        wh_cols = st.columns(3)
        product_id = ""
        quantity = 0.0
        movement = "check"
        if selected_id == "warehouse_manager":
            with wh_cols[0]:
                movement = st.selectbox("نوع حرکت", ["check", "in", "out", "adjust"])
            with wh_cols[1]:
                product_id = st.text_input("شناسه محصول (برای حرکت)", value="")
            with wh_cols[2]:
                quantity = st.number_input("مقدار", min_value=0.0, value=0.0, step=1.0)

        c_run, c_pipe = st.columns(2)
        run_clicked = c_run.button(
            "▶ اجرای عامل انتخاب‌شده",
            width="stretch",
            type="primary",
        )
        pipe_clicked = c_pipe.button(
            "⛓ اجرای پایپ‌لاین هر سه عامل",
            width="stretch",
        )

        if run_clicked:
            with st.spinner("عامل در حال اجرا..."):
                kwargs: Dict[str, Any] = {}
                if selected_id == "warehouse_manager":
                    kwargs = {
                        "product_id": product_id or None,
                        "quantity": quantity,
                        "movement": movement,
                    }
                result = orchestrator.run_agent(
                    selected_id,
                    apply=apply_changes,
                    user_goal=user_goal,
                    **kwargs,
                )
            if result.success:
                st.success(result.message)
            else:
                st.error(result.message)
            _render_agent_result(result.to_dict())
            st.session_state["last_agent_result"] = result.to_dict()

        if pipe_clicked:
            with st.spinner("پایپ‌لاین انبار → خرید → فروش..."):
                pipeline = orchestrator.run_pipeline(apply=apply_changes, user_goal=user_goal)
            if pipeline.get("success"):
                st.success(
                    f"پایپ‌لاین تمام شد (engine={pipeline.get('engine')}, "
                    f"{pipeline.get('execution_time')}s)"
                )
            else:
                st.warning("پایپ‌لاین با خطا/هشدار تمام شد.")
                if pipeline.get("errors"):
                    st.write(pipeline["errors"])
            for step_name, step_data in (pipeline.get("steps") or {}).items():
                with st.expander(f"مرحله: {step_name}", expanded=(step_name == "warehouse")):
                    if isinstance(step_data, dict):
                        _render_agent_result(step_data)
                    else:
                        st.write(step_data)
            st.session_state["last_pipeline_result"] = pipeline

        if st.session_state.get("last_agent_result") and not run_clicked and not pipe_clicked:
            with st.expander("آخرین نتیجه عامل در این جلسه"):
                _render_agent_result(st.session_state["last_agent_result"])


def page_agent_logs() -> None:
    st.header("لاگ اجرای عامل‌ها")
    st.caption("لاگ‌های سیستم و عامل‌های هوشمند در این بخش نمایش داده می‌شوند.")
    logs = service.get_agent_logs()
    if show_result(logs):
        df = records_to_df(logs.data)
        if df.empty:
            st.markdown(
                '<div class="empty-state">هنوز لاگی ثبت نشده است. پس از اجرای seed یا عملیات سیستم، اینجا نمایش داده می‌شود.</div>',
                unsafe_allow_html=True,
            )
        else:
            # Newest first if created_at exists
            if "created_at" in df.columns:
                df = df.sort_values("created_at", ascending=False)
            st.dataframe(
                df,
                alt="گزارش اجرای عامل‌ها، وضعیت و زمان پردازش",
                width="stretch",
                hide_index=True,
            )


def page_excel() -> None:
    st.header("مدیریت فایل اکسل")

    names = service.get_sheet_names()
    counts = service.get_sheet_row_counts()

    col1, col2 = st.columns(2)
    with col1:
        st.subheader("صفحات موجود")
        if names.success:
            st.write(", ".join(names.data or []))
        else:
            st.error(names.message)
    with col2:
        st.subheader("تعداد ردیف‌ها")
        if counts.success:
            st.dataframe(
                pd.DataFrame(
                    [{"worksheet": k, "rows": v} for k, v in (counts.data or {}).items()]
                ),
                alt="تعداد ردیف‌های هر صفحه از ورک‌بوک اکسل",
                width="stretch",
                hide_index=True,
            )

    st.subheader("اعتبارسنجی")
    if st.button("اعتبارسنجی ورک‌بوک فعلی"):
        res = service.validate_workbook()
        if res.success:
            st.success(res.message)
        else:
            st.error(res.message)
            if res.errors:
                st.write(res.errors)

    st.subheader("دانلود")
    excel_bytes = service.get_excel_bytes()
    if excel_bytes.success:
        st.download_button(
            "دانلود فایل اکسل فعلی",
            data=excel_bytes.data,
            file_name="business_data.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
    else:
        st.warning(excel_bytes.message)

    if st.button("ایجاد نسخه پشتیبان"):
        backup = service.export_backup()
        show_result(backup, f"پشتیبان ایجاد شد: {backup.data}")

    st.subheader("آپلود ورک‌بوک")
    st.caption("فایل نامعتبر هرگز جایگزین فایل فعلی نمی‌شود.")
    uploaded = st.file_uploader("انتخاب فایل .xlsx", type=["xlsx"])
    if uploaded is not None and st.button("اعتبارسنجی و جایگزینی"):
        res = service.import_workbook(uploaded.getvalue())
        if show_result(res, "فایل با موفقیت جایگزین شد."):
            refresh_service()
            st.rerun()

    if st.button("بارگذاری مجدد داده از دیسک"):
        refresh_service()
        st.success("بارگذاری مجدد انجام شد.")
        st.rerun()


# ---------------------------------------------------------------------------
# Router
# ---------------------------------------------------------------------------

PAGE_FUNCS = {
    "overview": page_overview,
    "agents": page_agents,
    "products": page_products,
    "inventory": page_inventory,
    "purchases": page_purchases,
    "sales": page_sales,
    "partners": page_partners,
    "agent_logs": page_agent_logs,
    "excel": page_excel,
}

if page == "store":
    render_store(orchestrator.llm)
else:
    render_top_agent_cards()
    PAGE_FUNCS[page]()
