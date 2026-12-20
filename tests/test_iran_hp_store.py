"""Focused tests for the live storefront's catalog and order helpers."""

import services.iran_hp_catalog as catalog_service
from services.iran_hp_catalog import (
    compatible_parts,
    is_configurable_server,
    normalize_product,
)
from services.order_delivery import (
    build_order_message,
    normalize_iranian_mobile,
    send_telegram_order,
)
from storefront import _fallback_image, _offline_advice, product_price_label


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
    assert product["availability_confirmed"]
    assert not product["price_is_estimate"]
    assert product["image_url"] == ""
    assert product_price_label(product) == "از 120,000,000 تا 220,000,000 تومان"


def test_server_fallback_uses_bundled_official_model_photos():
    dl360_photo = _fallback_image(
        {"product_type": "server", "name": "HPE ProLiant DL360 Gen10"}
    )
    dl380_photo = _fallback_image(
        {"product_type": "server", "name": "HPE ProLiant DL380 Gen10"}
    )
    dl560_photo = _fallback_image(
        {"product_type": "server", "name": "HPE ProLiant DL560 Gen10"}
    )

    assert dl360_photo.name == "server-dl360-gen10.jpg"
    assert dl380_photo.name == "server-dl380-gen10.jpg"
    assert dl560_photo.name == "server-dl560-gen10.webp"
    assert dl360_photo.is_file()
    assert dl380_photo.is_file()
    assert dl560_photo.is_file()


def test_usd_rate_parser_reads_market_rate_in_persian_digits():
    page = (
        '<meta name="description" content="قیمت دلار امروز، در بازار '
        '۲۹۲,۷۵۰ تومان است.">'
    )

    assert catalog_service._parse_usd_market_rate(page) == 292_750


def test_default_catalog_is_configurable_and_estimates_follow_live_usd():
    catalog = catalog_service._default_catalog()
    server = next(item for item in catalog if item["product_type"] == "server")
    assert is_configurable_server(server)
    compatible = compatible_parts(server, catalog)
    assert compatible["cpu"]
    assert compatible["memory"]
    assert compatible["storage"]
    assert all(item["price_is_estimate"] for item in catalog)
    assert not any(item["availability_confirmed"] for item in catalog)

    doubled_prices = catalog_service.adjust_default_prices_for_usd(
        catalog,
        catalog_service.USD_RATE_SNAPSHOT_TOMAN * 2,
    )
    doubled_server = next(
        item for item in doubled_prices if item["product_type"] == "server"
    )
    assert doubled_server["price_min"] == 369_000_000
    assert doubled_server["price_max"] == 1_399_000_000
    assert all(
        item["price_estimate_basis"] == "current_usd"
        for item in doubled_prices
    )


def test_unpriced_server_uses_same_or_nearest_generation_prices():
    priced_server = _product(
        "server-10",
        "HPE ProLiant DL380 Gen10 8SFF",
        "server",
        price=200_000_000,
    )
    priced_server.update(generation=10, price_max=400_000_000)
    unpriced_same_generation = _product(
        "server-10-unpriced",
        "HPE ProLiant DL360 Gen10 8SFF",
        "server",
        price=0,
    )
    unpriced_same_generation.update(
        generation=10,
        price_min=0,
        price_max=0,
        price_is_estimate=False,
    )
    unpriced_nearest_generation = _product(
        "server-11-unpriced",
        "HPE ProLiant DL380 Gen11 8SFF",
        "server",
        price=0,
    )
    unpriced_nearest_generation.update(
        generation=11,
        price_min=0,
        price_max=0,
        price_is_estimate=False,
    )

    estimated = catalog_service._estimate_unpriced_server_prices(
        [
            priced_server,
            unpriced_same_generation,
            unpriced_nearest_generation,
        ]
    )
    same_generation = estimated[1]
    nearest_generation = estimated[2]

    assert same_generation["price_min"] == 200_000_000
    assert same_generation["price_max"] == 400_000_000
    assert same_generation["price_is_estimate"]
    assert same_generation["price_estimate_basis"] == "similar_generation"
    assert nearest_generation["price_is_estimate"]
    assert nearest_generation["price_estimate_basis"] == "nearest_generation"
    assert nearest_generation["price_estimate_reference_generation"] == 10


def test_last_known_catalog_is_returned_as_estimated_when_refresh_fails(monkeypatch):
    class LiveCatalogResponse:
        headers = {"X-WP-TotalPages": "1"}

        def raise_for_status(self):
            return None

        def json(self):
            return [
                {
                    "id": 1001,
                    "name": "HPE ProLiant DL380 Gen10 8SFF",
                    "categories": [{"id": 2321, "name": "سرور HP"}],
                    "prices": {"price": "200000000"},
                    "images": [],
                    "is_in_stock": True,
                }
            ]

    class InvalidCatalogResponse:
        headers = {}

        def raise_for_status(self):
            return None

        def json(self):
            return {}

    class ToggleShopClient:
        fail = False

        def __init__(self, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc_value, traceback):
            return False

        def get(self, *args, **kwargs):
            if self.fail:
                return InvalidCatalogResponse()
            return LiveCatalogResponse()

    monkeypatch.setattr(catalog_service.httpx, "Client", ToggleShopClient)
    catalog_service.load_iran_hp_catalog.clear()
    catalog_service._last_good_catalog_state.clear()
    try:
        live_snapshot = catalog_service.load_iran_hp_catalog()
        ToggleShopClient.fail = True
        catalog_service.load_iran_hp_catalog.clear()
        stale_snapshot = catalog_service.load_iran_hp_catalog()
    finally:
        catalog_service.load_iran_hp_catalog.clear()
        catalog_service._last_good_catalog_state.clear()

    stale_server = stale_snapshot.products[0]
    assert live_snapshot.is_live
    assert not stale_snapshot.is_live
    assert stale_server["price_is_estimate"]
    assert stale_server["price_estimate_basis"] == "last_known"
    assert not stale_server["availability_confirmed"]
    assert not stale_server["in_stock"]


def test_catalog_returns_default_sample_when_live_response_is_invalid(monkeypatch):
    class InvalidCatalogResponse:
        headers = {}

        def raise_for_status(self):
            return None

        def json(self):
            return {}

    class OfflineShopClient:
        def __init__(self, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc_value, traceback):
            return False

        def get(self, *args, **kwargs):
            return InvalidCatalogResponse()

    monkeypatch.setattr(catalog_service.httpx, "Client", OfflineShopClient)
    catalog_service.load_iran_hp_catalog.clear()
    catalog_service._last_good_catalog_state.clear()
    try:
        snapshot = catalog_service.load_iran_hp_catalog()
    finally:
        catalog_service.load_iran_hp_catalog.clear()
        catalog_service._last_good_catalog_state.clear()

    assert not snapshot.is_live
    assert snapshot.notice
    assert any(item["price_is_estimate"] for item in snapshot.products)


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


def test_order_message_marks_fallback_price_as_an_estimate():
    product = _product("server-10", "HPE ProLiant DL380 Gen10", "server")
    product["price_is_estimate"] = True
    message = build_order_message(
        "09123456789",
        [
            {
                "server_id": None,
                "items": [{"product_id": "server-10", "quantity": 1}],
            }
        ],
        {"server-10": product},
    )

    assert "برآورد نمونه" in message
    assert "قیمت و موجودی نهایی نیازمند تأیید فروش است." in message


def test_offline_advisor_marks_fallback_price_as_an_estimate():
    server = _product("server-10", "HPE ProLiant DL380 Gen10", "server")
    server["price_is_estimate"] = True

    advice = _offline_advice("برای مجازی‌سازی راهنمایی می‌خواهم", server)

    assert "برآورد نمونهٔ غیرقطعی" in advice
