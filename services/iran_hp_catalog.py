"""Live catalog and conservative HPE part-compatibility helpers."""

from __future__ import annotations

import html
import re
from datetime import datetime
from typing import Any, Dict, List, NamedTuple, Optional
from urllib.parse import urlparse

import httpx
import streamlit as st


SITE_URL = "https://iranhpserver.com"
STORE_API_URL = f"{SITE_URL}/wp-json/wc/store/v1/products"
USD_RATE_URL = "https://alanchand.com/currencies-price/usd"
USD_RATE_SNAPSHOT_TOMAN = 292_750
USD_RATE_SNAPSHOT_DATE = "2026-12-20"
CATALOG_CATEGORY_TYPES = {
    2321: "server",
    2318: "cpu",
    2320: "memory",
    2330: "storage",
    2325: "controller",
    2329: "accessory",
}


class IranHPCatalogError(RuntimeError):
    """Raised when Iran HP's public product catalog cannot be read."""


class IranHPCatalogSnapshot(NamedTuple):
    products: List[Dict[str, Any]]
    refreshed_at: str
    is_live: bool
    notice: str


class USDMarketRate(NamedTuple):
    rate_toman: int
    refreshed_at: str
    is_live: bool
    notice: str


@st.cache_resource(max_entries=1, show_spinner=False)
def _last_good_catalog_state() -> Dict[str, Any]:
    return {}


def _plain_text(value: Any) -> str:
    text = html.unescape(re.sub(r"<[^>]*>", " ", str(value or "")))
    return re.sub(r"\s+", " ", text).strip()


def _site_url(value: Any) -> str:
    url = str(value or "").strip()
    parsed = urlparse(url)
    if parsed.scheme != "https" or parsed.hostname not in {
        "iranhpserver.com",
        "www.iranhpserver.com",
    }:
        return ""
    return url


def _generation(text: str) -> Optional[int]:
    match = re.search(r"\b(?:gen(?:eration)?\s*|g)\s*(8|9|10|11|12)\b", text, re.I)
    return int(match.group(1)) if match else None


def normalize_product(raw: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Convert one WooCommerce Store API product into the storefront shape."""
    categories = raw.get("categories") or []
    category_ids = {
        int(item["id"])
        for item in categories
        if isinstance(item, dict) and str(item.get("id", "")).isdigit()
    }
    product_type = next(
        (
            kind
            for category_id, kind in CATALOG_CATEGORY_TYPES.items()
            if category_id in category_ids
        ),
        None,
    )
    if product_type is None:
        return None

    price_data = raw.get("prices") or {}
    price_range = price_data.get("price_range") or {}
    price = _amount(price_data.get("price"))
    price_min = _amount(price_range.get("min_amount")) or price
    price_max = _amount(price_range.get("max_amount")) or price
    images = raw.get("images") or []
    first_image = images[0] if images and isinstance(images[0], dict) else {}
    name = _plain_text(raw.get("name"))
    slug = str(raw.get("slug") or "")
    category_text = " ".join(
        f"{item.get('name', '')} {item.get('slug', '')}"
        for item in categories
        if isinstance(item, dict)
    )
    generation = _generation(f"{name} {slug} {category_text}")
    attributes = raw.get("attributes") or []
    variation_options = [
        term.get("name", "")
        for attribute in attributes
        if isinstance(attribute, dict) and attribute.get("has_variations")
        for term in attribute.get("terms", [])
        if isinstance(term, dict) and term.get("name")
    ]

    return {
        "id": str(raw.get("id") or ""),
        "sku": str(raw.get("sku") or ""),
        "name": name,
        "slug": slug,
        "product_type": product_type,
        "category_ids": category_ids,
        "categories": [
            str(item.get("name") or "")
            for item in categories
            if isinstance(item, dict) and item.get("name")
        ],
        "generation": generation,
        "description": _plain_text(raw.get("short_description"))[:320],
        "price": price,
        "price_min": price_min,
        "price_max": price_max,
        "currency": str(price_data.get("currency_suffix") or " تومان").strip(),
        "in_stock": bool(raw.get("is_in_stock")),
        "availability_confirmed": True,
        "price_is_estimate": False,
        "image_url": _site_url(first_image.get("src")),
        "image_alt": _plain_text(first_image.get("alt")) or name,
        "product_url": _site_url(raw.get("permalink")),
        "variation_options": variation_options,
    }


def _amount(value: Any) -> int:
    try:
        return int(str(value or "0").replace(",", ""))
    except (TypeError, ValueError):
        return 0


def _default_catalog() -> List[Dict[str, Any]]:
    """Return a dated, clearly marked snapshot for when the live shop is offline."""
    snapshot = [
        {
            "id": "sample-dl380-gen10-8sff",
            "sku": "نمونه-سرور-۱۰",
            "name": "HPE ProLiant DL380 Gen10 8SFF",
            "slug": "proliant-dl380-gen10-8sff-new",
            "product_type": "server",
            "category_ids": {2321},
            "categories": ["سرور HP"],
            "generation": 10,
            "description": "قیمت نمونهٔ ثبت‌شده از کاتالوگ Iran HP",
            "price": 184_500_000,
            "price_min": 184_500_000,
            "price_max": 699_500_000,
            "currency": "تومان",
            "in_stock": False,
            "availability_confirmed": False,
            "price_is_estimate": True,
            "image_url": "",
            "image_alt": "سرور HPE ProLiant DL380 Gen10",
            "product_url": (
                f"{SITE_URL}/product/proliant-dl380-g10-8sff-new/"
            ),
            "variation_options": [],
        },
        {
            "id": "sample-xeon-gold-5218r",
            "sku": "نمونه-پردازنده",
            "name": "پردازنده Intel Xeon Gold 5218R",
            "slug": "intel-xeon-gold-5218r",
            "product_type": "cpu",
            "category_ids": {2318},
            "categories": ["پردازنده سرور"],
            "generation": 10,
            "description": "قیمت نمونهٔ ثبت‌شده از کاتالوگ Iran HP",
            "price": 43_000_000,
            "price_min": 43_000_000,
            "price_max": 43_000_000,
            "currency": "تومان",
            "in_stock": False,
            "availability_confirmed": False,
            "price_is_estimate": True,
            "image_url": "",
            "image_alt": "پردازنده Intel Xeon Gold 5218R",
            "product_url": f"{SITE_URL}/product/intel-xeon-gold-5218r/",
            "variation_options": [],
        },
        {
            "id": "sample-ram-64gb-ddr4",
            "sku": "نمونه-رم",
            "name": "رم سرور HPE 64GB 2933MHz PC4 DDR4",
            "slug": "hp-64gb-2933mhz-pc4-server-ram",
            "product_type": "memory",
            "category_ids": {2320},
            "categories": ["رم سرور"],
            "generation": 10,
            "description": "قیمت نمونهٔ ثبت‌شده از کاتالوگ Iran HP",
            "price": 12_000_000,
            "price_min": 12_000_000,
            "price_max": 12_000_000,
            "currency": "تومان",
            "in_stock": False,
            "availability_confirmed": False,
            "price_is_estimate": True,
            "image_url": "",
            "image_alt": "رم سرور HPE 64GB DDR4",
            "product_url": (
                f"{SITE_URL}/product/hp-64gb-2933mhz-pc4-server-ram/"
            ),
            "variation_options": [],
        },
        {
            "id": "sample-sas-2tb-sff",
            "sku": "نمونه-هارد",
            "name": "هارد سرور HP SAS 2TB 2.5 اینچی",
            "slug": "hp-server-hdd-sas-2tb",
            "product_type": "storage",
            "category_ids": {2330},
            "categories": ["هارد سرور"],
            "generation": None,
            "description": "قیمت نمونه؛ موجودی زنده در دسترس نیست",
            "price": 2_900_000,
            "price_min": 2_900_000,
            "price_max": 2_900_000,
            "currency": "تومان",
            "in_stock": False,
            "availability_confirmed": False,
            "price_is_estimate": True,
            "image_url": "",
            "image_alt": "هارد سرور HP SAS 2TB",
            "product_url": f"{SITE_URL}/product/hp-server-hdd-sas-2tb/",
            "variation_options": [],
        },
        {
            "id": "sample-nvme-16tb",
            "sku": "نمونه-ssd",
            "name": "حافظه SSD 1.6TB NVMe New",
            "slug": "ssd-1-6tb-nvme-new",
            "product_type": "storage",
            "category_ids": {2330},
            "categories": ["هارد سرور"],
            "generation": None,
            "description": "قیمت نمونهٔ ثبت‌شده از کاتالوگ Iran HP",
            "price": 41_000_000,
            "price_min": 41_000_000,
            "price_max": 41_000_000,
            "currency": "تومان",
            "in_stock": False,
            "availability_confirmed": False,
            "price_is_estimate": True,
            "image_url": "",
            "image_alt": "حافظه SSD 1.6TB NVMe",
            "product_url": f"{SITE_URL}/product/ssd-1-6tb-nvme-new/",
            "variation_options": [],
        },
        {
            "id": "sample-raid-p840",
            "sku": "نمونه-رید",
            "name": "کنترلر RAID HPE Smart Array P840",
            "slug": "hp-smart-array-p840",
            "product_type": "controller",
            "category_ids": {2325},
            "categories": ["کنترلر RAID"],
            "generation": None,
            "description": "قیمت نمونهٔ ثبت‌شده از کاتالوگ Iran HP",
            "price": 5_500_000,
            "price_min": 5_500_000,
            "price_max": 5_500_000,
            "currency": "تومان",
            "in_stock": False,
            "availability_confirmed": False,
            "price_is_estimate": True,
            "image_url": "",
            "image_alt": "کنترلر RAID HPE Smart Array P840",
            "product_url": f"{SITE_URL}/product/hp-smart-array-p840/",
            "variation_options": [],
        },
    ]
    for product in snapshot:
        product["price_estimate_basis"] = "sample_snapshot"
    return snapshot


def adjust_default_prices_for_usd(
    products: List[Dict[str, Any]],
    usd_rate_toman: int,
) -> List[Dict[str, Any]]:
    """Scale sample prices by the current free-market rate, never live prices."""
    factor = usd_rate_toman / USD_RATE_SNAPSHOT_TOMAN
    adjusted: List[Dict[str, Any]] = []
    for product in products:
        item = dict(product)
        for field in ("price", "price_min", "price_max"):
            amount = int(item.get(field) or 0)
            if amount:
                item[field] = round(amount * factor / 10_000) * 10_000
        item["price_estimate_basis"] = "current_usd"
        adjusted.append(item)
    return adjusted


def _estimate_unpriced_server_prices(
    products: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    priced_servers = [
        item
        for item in products
        if item.get("product_type") == "server"
        and int(item.get("price_min") or item.get("price") or 0) > 0
        and int(item.get("price_max") or item.get("price") or 0) > 0
    ]
    estimated: List[Dict[str, Any]] = []
    for product in products:
        item = dict(product)
        if item.get("product_type") != "server":
            estimated.append(item)
            continue
        if (
            int(item.get("price_min") or item.get("price") or 0) > 0
            and int(item.get("price_max") or item.get("price") or 0) > 0
        ):
            estimated.append(item)
            continue
        if not priced_servers:
            estimated.append(item)
            continue

        generation = item.get("generation")
        same_generation = [
            server
            for server in priced_servers
            if server.get("generation") == generation
        ]
        if same_generation:
            comparables = same_generation
            estimate_basis = "similar_generation"
            reference_generation = generation
        elif isinstance(generation, int):
            generations = [
                server["generation"]
                for server in priced_servers
                if isinstance(server.get("generation"), int)
            ]
            if not generations:
                comparables = priced_servers
                estimate_basis = "catalog_range"
                reference_generation = None
            else:
                reference_generation = min(
                    generations,
                    key=lambda candidate: abs(candidate - generation),
                )
                comparables = [
                    server
                    for server in priced_servers
                    if server.get("generation") == reference_generation
                ]
                estimate_basis = "nearest_generation"
        else:
            comparables = priced_servers
            estimate_basis = "catalog_range"
            reference_generation = None

        lows = [
            int(server.get("price_min") or server.get("price") or 0)
            for server in comparables
        ]
        highs = [
            int(server.get("price_max") or server.get("price") or 0)
            for server in comparables
        ]
        price_min = min(lows)
        price_max = max(highs)
        if price_min == price_max:
            price_min = round(price_min * 0.85 / 10_000) * 10_000
            price_max = round(price_max * 1.15 / 10_000) * 10_000
        item["price_min"] = price_min
        item["price_max"] = price_max
        item["price"] = (price_min + price_max) // 2
        item["price_is_estimate"] = True
        item["price_estimate_basis"] = estimate_basis
        item["price_estimate_reference_generation"] = reference_generation
        item["price_estimate_reference_count"] = len(comparables)
        estimated.append(item)
    return estimated


def _offline_catalog_snapshot(notice: str) -> IranHPCatalogSnapshot:
    last_good = _last_good_catalog_state().get("snapshot")
    if isinstance(last_good, IranHPCatalogSnapshot):
        products = []
        for product in last_good.products:
            item = dict(product)
            has_price = bool(item.get("price_min") or item.get("price_max"))
            item["price_is_estimate"] = has_price
            item["price_estimate_basis"] = "last_known" if has_price else None
            item["availability_confirmed"] = False
            item["in_stock"] = False
            products.append(item)
        return IranHPCatalogSnapshot(
            products,
            last_good.refreshed_at,
            False,
            (
                f"{notice} قیمت‌های آخرین دریافت ({last_good.refreshed_at}) "
                "به‌صورت تخمینی نمایش داده می‌شوند."
            ),
        )
    return IranHPCatalogSnapshot(
        _default_catalog(),
        USD_RATE_SNAPSHOT_DATE,
        False,
        notice,
    )


def _parse_usd_market_rate(page_html: str) -> int:
    meta = re.search(
        r'<meta\b(?=[^>]*\bname=["\']description["\'])([^>]*)>',
        page_html,
        re.IGNORECASE,
    )
    if not meta:
        raise ValueError("نرخ دلار در توضیحات منبع پیدا نشد.")
    content = re.search(
        r'\bcontent=["\']([^"\']+)["\']',
        meta.group(1),
        re.IGNORECASE,
    )
    if not content:
        raise ValueError("توضیحات نرخ دلار قالب معتبر ندارد.")
    description = html.unescape(content.group(1))
    match = re.search(r"در بازار\s*([\d,٬]+)\s*تومان", description)
    if not match:
        raise ValueError("قیمت فروش دلار در صفحه پیدا نشد.")
    digits = match.group(1).translate(
        str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
    )
    rate = int(re.sub(r"[,\u066c]", "", digits))
    if not 50_000 <= rate <= 10_000_000:
        raise ValueError("نرخ دلار خارج از محدودهٔ معتبر است.")
    return rate


@st.cache_data(ttl=900, max_entries=1, show_spinner=False)
def load_usd_market_rate() -> USDMarketRate:
    """Load Tehran free-market USD/Toman rate, with a dated display fallback."""
    try:
        with httpx.Client(
            timeout=12.0,
            headers={"User-Agent": "IranHPStorefront/1.0"},
        ) as client:
            response = client.get(USD_RATE_URL)
            response.raise_for_status()
            rate = _parse_usd_market_rate(response.text)
    except (httpx.HTTPError, ValueError):
        return USDMarketRate(
            USD_RATE_SNAPSHOT_TOMAN,
            USD_RATE_SNAPSHOT_DATE,
            False,
            "دریافت نرخ لحظه‌ای دلار ممکن نبود؛ نرخ نمونه نمایش داده می‌شود.",
        )
    return USDMarketRate(
        rate,
        datetime.now().astimezone().strftime("%Y-%m-%d %H:%M"),
        True,
        "",
    )


@st.cache_data(ttl=900, max_entries=1, show_spinner=False)
def load_iran_hp_catalog() -> IranHPCatalogSnapshot:
    """Load HPE servers and parts with current prices and image URLs."""
    products: List[Dict[str, Any]] = []
    try:
        with httpx.Client(
            timeout=20.0,
            headers={"User-Agent": "IranHPStorefront/1.0"},
        ) as client:
            response = client.get(
                STORE_API_URL,
                params={"per_page": 100, "page": 1},
            )
            response.raise_for_status()
            first_page = response.json()
            if not isinstance(first_page, list):
                raise IranHPCatalogError("پاسخ کاتالوگ ایران HP قالب معتبر ندارد.")
            pages = int(response.headers.get("X-WP-TotalPages", "1"))
            pages = max(pages, 1)
            raw_products = list(first_page)
            for page in range(2, pages + 1):
                response = client.get(
                    STORE_API_URL,
                    params={"per_page": 100, "page": page},
                )
                response.raise_for_status()
                page_products = response.json()
                if not isinstance(page_products, list):
                    raise IranHPCatalogError("یکی از صفحات کاتالوگ معتبر نیست.")
                raw_products.extend(page_products)
    except IranHPCatalogError as exc:
        return _offline_catalog_snapshot(str(exc))
    except (httpx.HTTPError, ValueError):
        return _offline_catalog_snapshot(
            "دریافت قیمت روز از سایت ایران HP ناموفق بود."
        )

    for raw in raw_products:
        if isinstance(raw, dict):
            product = normalize_product(raw)
            if product:
                products.append(product)
    if not products:
        return _offline_catalog_snapshot(
            "کالای قابل‌نمایشی از کاتالوگ ایران HP دریافت نشد."
        )

    products = _estimate_unpriced_server_prices(products)
    snapshot = IranHPCatalogSnapshot(
        products,
        datetime.now().astimezone().strftime("%Y-%m-%d %H:%M"),
        True,
        "",
    )
    _last_good_catalog_state()["snapshot"] = snapshot
    return snapshot


def is_configurable_server(product: Dict[str, Any]) -> bool:
    name = str(product.get("name") or "").casefold()
    return (
        product.get("product_type") == "server"
        and "شاسی" not in name
        and ("proliant" in name or "سرور" in name)
        and product.get("generation") in {8, 9, 10, 11, 12}
    )


def _cpu_generation(product: Dict[str, Any]) -> Optional[int]:
    name = str(product.get("name") or "")
    if re.search(r"\bXeon\s+(?:Gold|Silver|Platinum|Bronze)\b", name, re.I):
        return 10
    if not re.search(r"\bE5-26\d{2}", name, re.I):
        return None
    version = re.search(r"\bV(?:ersion\s*)?([1-4])\b", name, re.I)
    if not version:
        return None
    return 8 if int(version.group(1)) <= 2 else 9


def _memory_generations(product: Dict[str, Any]) -> set[int]:
    name = str(product.get("name") or "")
    if re.search(r"\b(?:DDR3L?|PC3)\b", name, re.I):
        return {8}
    if re.search(r"\b(?:DDR4|PC4)\b", name, re.I):
        return {9, 10}
    if re.search(r"\b(?:DDR5|PC5)\b", name, re.I):
        return {11}
    return set()


def compatible_parts(
    server: Dict[str, Any],
    products: List[Dict[str, Any]],
) -> Dict[str, List[Dict[str, Any]]]:
    """Return parts with explicit generation, form factor, or RAID-model matches."""
    generation = server.get("generation")
    server_name = str(server.get("name") or "")
    model = re.search(r"\bDL\s*(\d{3})", server_name, re.I)
    model_number = int(model.group(1)) if model else None

    result: Dict[str, List[Dict[str, Any]]] = {
        "cpu": [],
        "memory": [],
        "storage": [],
        "controller": [],
    }
    if generation not in {8, 9, 10, 11, 12}:
        return result

    cpu_family_supported = (
        generation == 8 and model_number in {360, 380}
    ) or (
        generation == 9 and model_number in {160, 360, 380}
    ) or (
        generation == 10 and model_number in {360, 380, 560, 580}
    )
    if cpu_family_supported:
        result["cpu"] = [
            item
            for item in products
            if item.get("product_type") == "cpu"
            and _cpu_generation(item) == generation
        ]

    result["memory"] = [
        item
        for item in products
        if item.get("product_type") == "memory"
        and generation in _memory_generations(item)
    ]

    has_sff = bool(re.search(r"\d+\s*SFF\b", server_name, re.I))
    has_lff = bool(re.search(r"\d+\s*LFF\b", server_name, re.I))
    if has_sff or has_lff:
        for item in products:
            if item.get("product_type") != "storage":
                continue
            name = str(item.get("name") or "")
            is_sff_drive = bool(re.search(r"2[.,]5\s*(?:اینچی|inch)?", name, re.I))
            is_lff_drive = bool(re.search(r"3[.,]5\s*(?:اینچی|inch)?", name, re.I))
            if (has_sff and is_sff_drive) or (has_lff and is_lff_drive):
                result["storage"].append(item)

    if generation == 8 and model_number in {360, 380}:
        result["controller"] = [
            item
            for item in products
            if item.get("product_type") == "controller"
            and re.search(r"\bP420\b", str(item.get("name") or ""), re.I)
        ]
    elif generation == 9 and model_number in {360, 380}:
        result["controller"] = [
            item
            for item in products
            if item.get("product_type") == "controller"
            and (
                re.search(r"\bP440ar\b", str(item.get("name") or ""), re.I)
                or (
                    model_number == 380
                    and re.search(r"\bP840\b", str(item.get("name") or ""), re.I)
                )
            )
        ]

    return {
        kind: sorted(items, key=lambda item: (not item.get("in_stock"), item["name"]))
        for kind, items in result.items()
    }
