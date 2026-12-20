"""Live catalog and conservative HPE part-compatibility helpers."""

from __future__ import annotations

import html
import re
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse

import httpx
import streamlit as st


SITE_URL = "https://iranhpserver.com"
STORE_API_URL = f"{SITE_URL}/wp-json/wc/store/v1/products"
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


@st.cache_data(ttl=900, max_entries=1, show_spinner=False)
def load_iran_hp_catalog() -> Tuple[List[Dict[str, Any]], str]:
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
    except IranHPCatalogError:
        raise
    except (httpx.HTTPError, ValueError) as exc:
        raise IranHPCatalogError(
            "دریافت قیمت روز از سایت ایران HP ناموفق بود؛ لطفاً بعداً دوباره تلاش کنید."
        ) from exc

    for raw in raw_products:
        if isinstance(raw, dict):
            product = normalize_product(raw)
            if product:
                products.append(product)
    if not products:
        raise IranHPCatalogError("کالای قابل‌نمایشی از کاتالوگ ایران HP دریافت نشد.")

    return products, datetime.now().astimezone().strftime("%Y-%m-%d %H:%M")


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
