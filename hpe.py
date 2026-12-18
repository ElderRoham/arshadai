from dataclasses import dataclass

import streamlit as st


@dataclass(frozen=True)
class Server:
    model: str
    chassis: str
    ram: int
    price: int
    stock: int


BULLETIN = {"DL360": "15033", "DL380": "15034", "ML350": "15035"}


DEMO = (
    Server("DL360", "رک 1U", 64, 280, 3),
    Server("DL380", "رک 2U", 128, 420, 2),
    Server("ML350", "ایستاده", 64, 250, 1),
)


def review(server, budget, ram, count):
    if server.stock < count:
        return "انبار", "موجودی کافی نیست"
    if server.ram < ram:
        return "پشتیبانی", "رم نصب‌شده کافی نیست"
    if server.price * count > budget:
        return "فروش", "جمع قیمت از بودجه بیشتر است"
    return None


def advise(options, budget, ram, count):
    trace = []
    for server in sorted(options, key=lambda item: item.price)[:3]:
        trace.extend([
            f"فروش ← {server.model} • جمع {server.price * count:,} میلیون تومان",
            f"انبار ← {server.stock} دستگاه موجود",
            f"پشتیبانی ← {server.chassis} با {server.ram} گیگابایت رم نصب‌شده",
        ])
        issue = review(server, budget, ram, count)
        if not issue:
            trace.append("منتقد ← تأیید شرایط درخواست")
            return server, trace
        owner, reason = issue
        trace.append(f"منتقد ← بازگشت به {owner}؛ {reason}")
    return None, trace


def showroom():
    st.markdown("""
    <div style="background:linear-gradient(115deg,#00685f,#081a33 65%);padding:36px;
    border-radius:22px;color:white">
    <b style="color:#65f5ca;letter-spacing:3px">ARSHAD AI  /  PROLIANT</b>
    <div style="font-size:32px;font-weight:800;margin:14px 0">انتخاب سرور HPE ProLiant</div>
    بودجه و نیازتان را وارد کنید یا مدل دلخواهتان را انتخاب کنید.</div>
    """, unsafe_allow_html=True)
    source = st.radio("کاتالوگ", ["بولتن HPE • Gen9", "مشاور آموزشی • Gen11"], horizontal=True)
    if source.endswith("Gen9"):
        st.caption("Worldwide QuickSpecs • شناسه‌ها مربوط به سند هستند. قیمت، موجودی و پارت‌نامبر نیاز به استعلام دارند.")
        for column, (model, document) in zip(st.columns(3), BULLETIN.items()):
            with column.container(border=True):
                st.markdown(f"### {model} Gen9")
                st.caption(f"QuickSpecs • {document}")
                request = (f"HPE ProLiant {model} Gen9 | QuickSpecs {document}\n"
                           "لطفاً پارت‌نامبر، مشخصات پردازنده، رم، دیسک، قیمت و موجودی را اعلام کنید.")
                st.download_button("دانلود استعلام", request, f"{model}-Gen9.txt", key=f"gen9_{model}")
        return
    st.caption("نسخه آموزشی آفلاین • رم، قیمت و موجودی نمونه‌اند. همه قیمت‌ها به میلیون تومان است.")
    for column, server in zip(st.columns(3), DEMO):
        with column.container(border=True):
            st.markdown(f"### {server.model} Gen11")
            st.write(f"{server.chassis}  ·  رم {server.ram} گیگابایت")
            st.metric(f"موجودی: {server.stock} دستگاه", f"{server.price:,} میلیون تومان")
            if st.button("انتخاب مدل", key=server.model, use_container_width=True):
                st.session_state.hpe_choice = server.model
    choice = st.selectbox("انتخاب سرور", ["پیشنهاد خودکار", *[server.model for server in DEMO]],
                          key="hpe_choice")
    funds, memory, units = st.columns(3)
    budget = funds.number_input("بودجه کل (میلیون تومان)", 1, value=450)
    ram = memory.selectbox("حداقل رم هر دستگاه (GB)", [32, 64, 128, 256], index=1)
    count = units.number_input("تعداد دستگاه", 1, value=1)
    options = [server for server in DEMO if choice in ("پیشنهاد خودکار", server.model)]
    selected, trace = advise(options, budget, ram, count)
    if selected:
        summary = (f"HPE ProLiant {selected.model} Gen11 • {selected.chassis} • "
                   f"رم {selected.ram} گیگابایت • تعداد {count} • "
                   f"جمع نمونه {selected.price * count:,} میلیون تومان")
        st.success(summary)
        st.download_button("دانلود استعلام نمونه", summary, "HPE.txt")
    else:
        st.warning("گزینه مناسب پیدا نشد؛ بررسی انسانی لازم است. درخواستی ارسال نشده است.")
    with st.expander("روند بررسی فروش، انبار، پشتیبانی و منتقد"):
        for event in trace:
            st.write(event)
