from html import escape

import streamlit as st


def render_store(service):
    st.markdown("""
    <style>
    .rack{background:linear-gradient(120deg,#104d59,#091c36 75%);padding:32px;
    border-radius:20px;color:white;overflow:hidden}
    .rack b{color:#62efd0;letter-spacing:3px}
    .rack strong{display:block;font-size:clamp(23px,3vw,38px);margin:10px 0}
    .rack i{float:left;width:32%;margin:8px 0;transform:skewY(-5deg)}
    .rack em{display:block;height:32px;margin:5px;border:4px solid #496079;
    border-radius:5px;background:linear-gradient(90deg,#40ecc2 4%,transparent 4%),
    repeating-linear-gradient(90deg,#081529 0 9%,#34475e 9% 10%)}
    .item{background:#fff;color:#102942;padding:20px;border-radius:14px;
    border:1px solid #d9e5eb;border-top:4px solid #009b83}
    .item strong{display:block;font-size:20px;min-height:64px;margin:12px 0}
    .item small{color:#496279}.item b{color:#007460;font-size:19px}
    @media(max-width:600px){.rack i{display:none}}
    </style>
    <div class="rack"><i><em></em><em></em><em></em></i><b>ARSHAD AI</b>
    <strong>سرور و تجهیزات مرکز داده</strong>
    قیمت و موجودی را مقایسه کنید و فهرست استعلام بسازید.</div>
    """, unsafe_allow_html=True)
    products = service.get_products(active_only=True)
    inventory = service.get_inventory()
    if not products.success or not inventory.success:
        st.error("دریافت اطلاعات کالا یا موجودی ناموفق بود.")
        return
    stock = {row["product_id"]: float(row.get("available_quantity") or 0)
             for row in inventory.data or []}
    catalog = {row["product_id"]: row for row in products.data or []}
    basket = st.session_state.setdefault("quote_items", set())
    basket.intersection_update(catalog)
    search, group, sort = st.columns([2, 1, 1])
    query = search.text_input("جست‌وجو", placeholder="نام یا کد کالا").strip().casefold()
    categories = sorted({row["category"] for row in catalog.values() if row.get("category")})
    category = group.selectbox("دسته‌بندی", ["همه", *categories])
    order = sort.selectbox("مرتب‌سازی", ["موجودها در ابتدا", "ارزان‌ترین", "گران‌ترین"])
    available = st.checkbox("فقط کالاهای موجود")
    items = [key for key, row in catalog.items()
             if query in f"{key} {row['product_name']}".casefold()
             and (category == "همه" or category == row.get("category"))
             and (not available or stock.get(key, 0) > 0)]

    def price(key):
        return float(catalog[key].get("selling_price") or 0)

    if order == "موجودها در ابتدا":
        items.sort(key=lambda key: stock.get(key, 0) <= 0)
    else:
        items.sort(key=lambda key: (price(key) <= 0, price(key) * (-1 if order == "گران‌ترین" else 1)))

    with st.expander(f"فهرست استعلام • {len(basket)} کالا"):
        lines = []
        for key in sorted(basket):
            line = f"{key} — {catalog[key]['product_name']}"
            lines.append(line)
            name, remove = st.columns([4, 1])
            name.text(line)
            if remove.button("حذف", key=f"remove_{key}"):
                basket.remove(key)
                st.rerun()
        if lines:
            st.download_button("دانلود درخواست استعلام", "لطفاً قیمت و زمان تحویل را اعلام کنید:\n" +
                               "\n".join(lines), "arshad-quote.txt", "text/plain")
        else:
            st.caption("برای شروع، کالاهای موردنظر را از فهرست زیر انتخاب کنید.")
    if not items:
        st.info("کالایی با این مشخصات پیدا نشد.")
    for index, key in enumerate(items):
        if index % 3 == 0:
            columns = st.columns(3)
        row = catalog[key]
        quantity = stock.get(key, 0)
        status = f"موجود • {quantity:g}" if quantity > 0 else "ناموجود"
        amount = f"{price(key):,.0f}" if price(key) > 0 else "استعلام قیمت"
        with columns[index % 3]:
            st.markdown(f"""<div class="item">
                <small>{escape(str(row.get('category') or 'تجهیزات'))} / {escape(str(key))}</small>
                <strong>{escape(str(row['product_name']))}</strong>
                <small>{status}</small><br><b>{amount}</b></div>""", unsafe_allow_html=True)
            if st.button("انتخاب شده" if key in basket else "افزودن به استعلام",
                         key=f"quote_{key}", disabled=key in basket, use_container_width=True):
                basket.add(key)
                st.rerun()
