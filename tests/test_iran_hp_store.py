"""Focused tests for the live storefront's catalog and order helpers."""

from services.iran_hp_catalog import compatible_parts, normalize_product
from services.order_delivery import (
    build_order_message,
    normalize_iranian_mobile,
    send_telegram_order,
)
from storefront import product_price_label


def _product(product_id, name, product_type, *, stock=True, price=100):
    return {
        "id": str(product_id),
        "name": name,
        "product_type": product_type,
        "in_stock": stock,
        "price_min": price,
        "price_max": price,
        "currency": "تومان",
    }


def test_normalize_product_keeps_site_price_and_rejects_external_image():
    product = normalize_product(
        {
            "id": 123,
            "sku": "SKU-123",
            "name": "HPE ProLiant DL380 Gen10",
            "slug": "dl380-gen10",
            "categories": [{"id": 2321, "name": "سرور HP"}],
            "prices": {
                "price": "120000000",
                "price_range": {
                    "min_amount": "120000000",
                    "max_amount": "220000000",
                },
                "currency_suffix": " تومان",
            },
            "images": [
                {
                    "src": "https://images.example/server.jpg",
                    "alt": "DL380",
                }
            ],
            "permalink": "https://iranhpserver.com/product/dl380/",
            "is_in_stock": True,
        }
    )

    assert product is not None
    assert product["generation"] == 10
    assert product["price_min"] == 120_000_000
    assert product["price_max"] == 220_000_000
    assert product["image_url"] == ""
    assert product_price_label(product) == "از 120,000,000 تا 220,000,000 تومان"


def test_gen8_configurator_only_offers_generation_and_form_factor_matches():
    server = _product("server-8", "HPE ProLiant DL360p Gen8 4LFF", "server")
    server["generation"] = 8
    candidates = [
        _product("cpu-v2", "Intel Xeon E5-2670 V2", "cpu"),
        _product("cpu-v3", "Intel Xeon E5-2670 V3", "cpu"),
        _product("cpu-gold", "Intel Xeon Gold 5218", "cpu"),
        _product("ram-ddr3", "16GB DDR3L PC3-12800R", "memory"),
        _product("ram-ddr4", "32GB DDR4 PC4-2400", "memory"),
        _product("drive-lff", "هارد 3.5 اینچی SAS", "storage"),
        _product("drive-sff", "هارد 2.5 اینچی SAS", "storage"),
        _product("raid-p420", "Smart Array P420", "controller"),
        _product("raid-p440", "Smart Array P440ar", "controller"),
    ]

    compatible = compatible_parts(server, candidates)

    assert [item["id"] for item in compatible["cpu"]] == ["cpu-v2"]
    assert [item["id"] for item in compatible["memory"]] == ["ram-ddr3"]
    assert [item["id"] for item in compatible["storage"]] == ["drive-lff"]
    assert [item["id"] for item in compatible["controller"]] == ["raid-p420"]


def test_gen10_configurator_uses_scalable_cpu_ddr4_and_sff_drives():
    server = _product("server-10", "HPE ProLiant DL380 Gen10 8SFF", "server")
    server["generation"] = 10
    candidates = [
        _product("cpu-gold", "Intel Xeon Gold 5218", "cpu"),
        _product("cpu-v4", "Intel Xeon E5-2670 V4", "cpu"),
        _product("ram-ddr4", "64GB 2933MHz PC4", "memory"),
        _product("ram-ddr3", "16GB DDR3L PC3-12800R", "memory"),
        _product("drive-lff", "هارد 3.5 اینچی SAS", "storage"),
        _product("drive-sff", "هارد 2.5 اینچی SAS", "storage"),
        _product("raid-p440", "Smart Array P440ar", "controller"),
    ]

    compatible = compatible_parts(server, candidates)

    assert [item["id"] for item in compatible["cpu"]] == ["cpu-gold"]
    assert [item["id"] for item in compatible["memory"]] == ["ram-ddr4"]
    assert [item["id"] for item in compatible["storage"]] == ["drive-sff"]
    assert compatible["controller"] == []


def test_gen9_configurator_exposes_p440ar_and_p840_models():
    server = _product("server-9", "HPE ProLiant DL380 Gen9 8SFF", "server")
    server["generation"] = 9
    candidates = [
        _product("raid-p440ar", "Smart Array P440ar 2GB", "controller"),
        _product("raid-p840", "Smart Array P840", "controller"),
        _product("raid-p408", "Smart Array P408i-a", "controller"),
    ]

    compatible = compatible_parts(server, candidates)

    assert [item["id"] for item in compatible["controller"]] == [
        "raid-p440ar",
        "raid-p840",
    ]


def test_iranian_mobile_normalizes_local_and_international_formats():
    assert normalize_iranian_mobile("۰۹۱۲۳۴۵۶۷۸۹") == "09123456789"
    assert normalize_iranian_mobile("+98 912 345 6789") == "09123456789"
    assert normalize_iranian_mobile("12345") == ""


def test_order_message_includes_selected_products_and_missing_telegram_config_fails():
    cart = [
        {
            "server_id": "server-8",
            "items": [
                {"product_id": "server-8", "quantity": 1},
                {"product_id": "cpu-v2", "quantity": 2, "per_server": 2},
            ],
        }
    ]
    catalog = {
        "server-8": _product("server-8", "HPE ProLiant DL360p Gen8", "server"),
        "cpu-v2": _product("cpu-v2", "Intel Xeon E5-2670 V2", "cpu"),
    }

    message = build_order_message("09123456789", cart, catalog)

    assert "09123456789" in message
    assert "HPE ProLiant DL360p Gen8" in message
    assert "Intel Xeon E5-2670 V2" in message
    result = send_telegram_order(bot_token="", chat_id="", message=message)
    assert not result.success
