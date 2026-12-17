"""Pytest suite for ExcelManager, inventory rules, seed idempotency, and persistence."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from database.excel_manager import ExcelManager
from database.schemas import REQUIRED_SHEETS
from database.seed_data import (
    CUSTOMERS,
    INVENTORY,
    PRODUCTS,
    PURCHASES,
    SALES,
    SUPPLIERS,
    seed_database,
)
from services.data_service import DataService


@pytest.fixture
def excel_path(tmp_path: Path) -> Path:
    return tmp_path / "test_business_data.xlsx"


@pytest.fixture
def manager(excel_path: Path, tmp_path: Path) -> ExcelManager:
    backup = tmp_path / "backups"
    backup.mkdir()
    mgr = ExcelManager(excel_path, backup_dir=backup)
    result = mgr.initialize_workbook()
    assert result.success, result.message
    return mgr


@pytest.fixture
def service(excel_path: Path, tmp_path: Path) -> DataService:
    backup = tmp_path / "backups"
    backup.mkdir(exist_ok=True)
    # Point DataService at temp workbook
    svc = DataService(excel_path=excel_path)
    svc.manager.backup_dir = backup
    return svc


# ---------------------------------------------------------------------------
# Workbook initialization & sheets
# ---------------------------------------------------------------------------


def test_initialize_workbook_creates_file(excel_path: Path, tmp_path: Path):
    mgr = ExcelManager(excel_path, backup_dir=tmp_path / "backups")
    result = mgr.initialize_workbook()
    assert result.success
    assert excel_path.exists()


def test_all_nine_worksheets_exist(manager: ExcelManager):
    result = manager.get_sheet_names()
    assert result.success
    assert set(REQUIRED_SHEETS).issubset(set(result.data))
    assert len(REQUIRED_SHEETS) == 9


def test_validate_workbook(manager: ExcelManager):
    result = manager.validate_workbook()
    assert result.success, result.message


def test_initialize_is_idempotent(manager: ExcelManager, excel_path: Path):
    manager.insert(
        "Suppliers",
        {"supplier_id": "SUP-X", "supplier_name": "Test"},
    )
    again = manager.initialize_workbook()
    assert again.success
    found = manager.get_by_id("Suppliers", "SUP-X")
    assert found.success
    assert found.data["supplier_name"] == "Test"


# ---------------------------------------------------------------------------
# CRUD
# ---------------------------------------------------------------------------


def test_insert_record(manager: ExcelManager):
    result = manager.insert(
        "Products",
        {
            "product_id": "PRD-T1",
            "product_name": "Test Product",
            "category": "test",
            "unit": "عدد",
            "purchase_price": 100,
            "selling_price": 150,
            "minimum_stock": 5,
        },
    )
    assert result.success, result.message
    assert result.data["product_id"] == "PRD-T1"
    assert manager.count("Products").data == 1


def test_update_record(manager: ExcelManager):
    manager.insert(
        "Customers",
        {"customer_id": "CUS-T1", "customer_name": "Old Name"},
    )
    result = manager.update("Customers", "CUS-T1", {"customer_name": "New Name"})
    assert result.success, result.message
    got = manager.get_by_id("Customers", "CUS-T1")
    assert got.data["customer_name"] == "New Name"


def test_delete_record(manager: ExcelManager):
    manager.insert(
        "Suppliers",
        {"supplier_id": "SUP-DEL", "supplier_name": "To Delete"},
    )
    result = manager.delete("Suppliers", "SUP-DEL")
    assert result.success
    assert not manager.get_by_id("Suppliers", "SUP-DEL").success


def test_duplicate_id_rejection(manager: ExcelManager):
    payload = {"supplier_id": "SUP-DUP", "supplier_name": "First"}
    assert manager.insert("Suppliers", payload).success
    dup = manager.insert("Suppliers", {"supplier_id": "SUP-DUP", "supplier_name": "Second"})
    assert not dup.success
    assert "Duplicate" in dup.message or "duplicate" in dup.message.lower()
    assert manager.count("Suppliers").data == 1


def test_invalid_data_rejection(manager: ExcelManager):
    # Negative price
    bad_price = manager.insert(
        "Products",
        {
            "product_id": "PRD-BAD",
            "product_name": "Bad",
            "category": "x",
            "unit": "عدد",
            "purchase_price": -10,
            "selling_price": 20,
            "minimum_stock": 1,
        },
    )
    assert not bad_price.success

    # Missing required fields
    missing = manager.insert("Customers", {"customer_id": "CUS-BAD"})
    assert not missing.success

    # Invalid sheet
    bad_sheet = manager.insert("Nope", {"a": 1})
    assert not bad_sheet.success


def test_search_and_count(manager: ExcelManager):
    manager.insert(
        "Products",
        {
            "product_id": "PRD-S1",
            "product_name": "Alpha Widget",
            "category": "widgets",
            "unit": "عدد",
            "purchase_price": 10,
            "selling_price": 20,
            "minimum_stock": 1,
        },
    )
    manager.insert(
        "Products",
        {
            "product_id": "PRD-S2",
            "product_name": "Beta Gadget",
            "category": "gadgets",
            "unit": "عدد",
            "purchase_price": 10,
            "selling_price": 20,
            "minimum_stock": 1,
        },
    )
    found = manager.search("Products", {"category": "widget"})
    assert found.success
    assert len(found.data) == 1
    assert manager.count("Products").data == 2


# ---------------------------------------------------------------------------
# Inventory rules
# ---------------------------------------------------------------------------


def test_inventory_available_quantity_calculation(manager: ExcelManager):
    result = manager.insert(
        "Inventory",
        {
            "inventory_id": "INV-T1",
            "product_id": "PRD-X",
            "quantity": 100,
            "reserved_quantity": 25,
        },
    )
    assert result.success, result.message
    assert result.data["available_quantity"] == 75


def test_inventory_rejects_negative_and_over_reserve(manager: ExcelManager):
    neg = manager.insert(
        "Inventory",
        {
            "inventory_id": "INV-NEG",
            "product_id": "PRD-X",
            "quantity": -1,
            "reserved_quantity": 0,
        },
    )
    assert not neg.success

    over = manager.insert(
        "Inventory",
        {
            "inventory_id": "INV-OVER",
            "product_id": "PRD-X",
            "quantity": 10,
            "reserved_quantity": 20,
        },
    )
    assert not over.success


def test_low_stock_detection(service: DataService):
    service.create_product(
        {
            "product_id": "PRD-LOW",
            "product_name": "Low Stock Item",
            "category": "test",
            "unit": "عدد",
            "purchase_price": 10,
            "selling_price": 20,
            "minimum_stock": 50,
        }
    )
    # create_product auto-creates inventory at qty 0
    # Update to a low but positive stock
    inv = service.get_inventory_by_product("PRD-LOW")
    assert inv.success
    service.manager.update(
        "Inventory",
        inv.data["inventory_id"],
        {"quantity": 5, "reserved_quantity": 0},
    )

    low = service.get_low_stock_products()
    assert low.success
    ids = [p["product_id"] for p in low.data]
    assert "PRD-LOW" in ids


def test_pending_purchase_does_not_change_inventory(service: DataService):
    service.create_supplier({"supplier_id": "SUP-P1", "supplier_name": "S"})
    service.create_product(
        {
            "product_id": "PRD-P1",
            "product_name": "P",
            "category": "c",
            "unit": "عدد",
            "purchase_price": 10,
            "selling_price": 20,
            "minimum_stock": 1,
        }
    )
    inv_before = service.get_inventory_by_product("PRD-P1").data["quantity"]
    service.create_purchase_request(
        {
            "supplier_id": "SUP-P1",
            "product_id": "PRD-P1",
            "quantity": 10,
            "unit_price": 10,
            "status": "pending",
        }
    )
    inv_after = service.get_inventory_by_product("PRD-P1").data["quantity"]
    assert inv_before == inv_after


def test_pending_sales_does_not_change_inventory(service: DataService):
    service.create_customer({"customer_id": "CUS-P1", "customer_name": "C"})
    service.create_product(
        {
            "product_id": "PRD-SALE",
            "product_name": "P",
            "category": "c",
            "unit": "عدد",
            "purchase_price": 10,
            "selling_price": 20,
            "minimum_stock": 1,
        }
    )
    inv = service.get_inventory_by_product("PRD-SALE")
    service.manager.update(
        "Inventory",
        inv.data["inventory_id"],
        {"quantity": 100, "reserved_quantity": 0},
    )
    before = service.get_inventory_by_product("PRD-SALE").data["quantity"]
    service.create_sales_order(
        {
            "customer_id": "CUS-P1",
            "product_id": "PRD-SALE",
            "quantity": 5,
            "unit_price": 20,
            "status": "pending",
        }
    )
    after = service.get_inventory_by_product("PRD-SALE").data["quantity"]
    assert before == after


# ---------------------------------------------------------------------------
# Backup & persistence
# ---------------------------------------------------------------------------


def test_workbook_backup(manager: ExcelManager):
    manager.insert(
        "Reports",
        {
            "report_id": "RPT-1",
            "report_type": "test",
            "report_title": "Backup Test",
        },
    )
    result = manager.export_backup()
    assert result.success, result.message
    assert Path(result.data).exists()


def test_persistence_after_reopening(excel_path: Path, tmp_path: Path):
    backup = tmp_path / "backups"
    mgr1 = ExcelManager(excel_path, backup_dir=backup)
    mgr1.initialize_workbook()
    mgr1.insert(
        "Customers",
        {"customer_id": "CUS-PERSIST", "customer_name": "Persistent"},
    )

    mgr2 = ExcelManager(excel_path, backup_dir=backup)
    got = mgr2.get_by_id("Customers", "CUS-PERSIST")
    assert got.success
    assert got.data["customer_name"] == "Persistent"


# ---------------------------------------------------------------------------
# Seed idempotency
# ---------------------------------------------------------------------------


def test_seed_data_idempotency(excel_path: Path, tmp_path: Path):
    backup = tmp_path / "backups"
    mgr = ExcelManager(excel_path, backup_dir=backup)
    first = seed_database(mgr)
    assert first.success, first.message

    counts_after_first = {s: mgr.count(s).data for s in REQUIRED_SHEETS}

    second = seed_database(mgr)
    assert second.success, second.message

    counts_after_second = {s: mgr.count(s).data for s in REQUIRED_SHEETS}
    assert counts_after_first == counts_after_second

    # Expected demo sizes
    assert mgr.count("Products").data == len(PRODUCTS)
    assert mgr.count("Suppliers").data == len(SUPPLIERS)
    assert mgr.count("Customers").data == len(CUSTOMERS)
    assert mgr.count("Inventory").data == len(INVENTORY)
    assert mgr.count("Purchases").data == len(PURCHASES)
    assert mgr.count("Sales").data == len(SALES)


def test_update_inventory_service_rules(service: DataService):
    service.create_product(
        {
            "product_id": "PRD-INV",
            "product_name": "Inv",
            "category": "c",
            "unit": "عدد",
            "purchase_price": 1,
            "selling_price": 2,
            "minimum_stock": 1,
        }
    )
    inv = service.get_inventory_by_product("PRD-INV")
    service.manager.update(
        "Inventory",
        inv.data["inventory_id"],
        {"quantity": 50, "reserved_quantity": 5},
    )

    ok = service.update_inventory("PRD-INV", quantity_delta=10, transaction_type="in")
    assert ok.success, ok.message
    after = service.get_inventory_by_product("PRD-INV").data
    assert float(after["quantity"]) == 60
    assert float(after["available_quantity"]) == 55

    bad = service.update_inventory("PRD-INV", quantity_delta=-1000, transaction_type="out")
    assert not bad.success
