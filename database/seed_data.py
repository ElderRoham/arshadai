"""Seed the Excel workbook with realistic fictional demo data (idempotent)."""

from __future__ import annotations

import logging
import sys
from pathlib import Path
from typing import Any, Dict, List

# Allow `python -m database.seed_data` from project root
_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from config import get_settings
from database.excel_manager import ExcelManager, OperationResult
from utils.logging_setup import setup_logging

logger = logging.getLogger(__name__)


SUPPLIERS: List[Dict[str, Any]] = [
    {
        "supplier_id": "SUP-001",
        "supplier_name": "پخش کالای آریا",
        "contact_person": "علی رضایی",
        "phone": "021-88001122",
        "email": "sales@arya-dist.example",
        "address": "تهران، خیابان ولیعصر، پلاک ۱۲۰",
        "is_active": True,
    },
    {
        "supplier_id": "SUP-002",
        "supplier_name": "تأمین‌کنندگان پارس",
        "contact_person": "مریم احمدی",
        "phone": "031-33445566",
        "email": "info@pars-supply.example",
        "address": "اصفهان، خیابان چهارباغ",
        "is_active": True,
    },
    {
        "supplier_id": "SUP-003",
        "supplier_name": "بازرگانی سپهر",
        "contact_person": "حسین کریمی",
        "phone": "051-37221100",
        "email": "contact@sepehr.example",
        "address": "مشهد، بلوار وکیل‌آباد",
        "is_active": True,
    },
    {
        "supplier_id": "SUP-004",
        "supplier_name": "تجهیزات سرور کوهسار",
        "contact_person": "زهرا موسوی",
        "phone": "071-36220011",
        "email": "orders@koohsar.example",
        "address": "شیراز، خیابان زند",
        "is_active": True,
    },
    {
        "supplier_id": "SUP-005",
        "supplier_name": "الکترونیک نور",
        "contact_person": "رضا نوری",
        "phone": "021-44556677",
        "email": "sales@noor-elec.example",
        "address": "تهران، خیابان جمهوری",
        "is_active": True,
    },
]

CUSTOMERS: List[Dict[str, Any]] = [
    {
        "customer_id": "CUS-001",
        "customer_name": "فروشگاه ستاره",
        "phone": "09121234501",
        "email": "star@shop.example",
        "address": "تهران، نیاوران",
        "customer_type": "wholesale",
    },
    {
        "customer_id": "CUS-002",
        "customer_name": "سوپرمارکت گلستان",
        "phone": "09121234502",
        "email": "golestan@market.example",
        "address": "کرج، مهرشهر",
        "customer_type": "retail",
    },
    {
        "customer_id": "CUS-003",
        "customer_name": "شرکت نگین تجارت",
        "phone": "09121234503",
        "email": "negin@trade.example",
        "address": "تهران، سعادت‌آباد",
        "customer_type": "wholesale",
    },
    {
        "customer_id": "CUS-004",
        "customer_name": "خانم فاطمه حسینی",
        "phone": "09121234504",
        "email": "f.hosseini@mail.example",
        "address": "قم، خیابان صفاییه",
        "customer_type": "retail",
    },
    {
        "customer_id": "CUS-005",
        "customer_name": "هایپرمی مهر",
        "phone": "09121234505",
        "email": "mehr@hyper.example",
        "address": "اصفهان، خمینی‌شهر",
        "customer_type": "wholesale",
    },
    {
        "customer_id": "CUS-006",
        "customer_name": "آقای محمد جعفری",
        "phone": "09121234506",
        "email": "m.jafari@mail.example",
        "address": "تبریز، ولیعصر",
        "customer_type": "retail",
    },
    {
        "customer_id": "CUS-007",
        "customer_name": "فروشگاه آنلاین آفتاب",
        "phone": "09121234507",
        "email": "aftab@online.example",
        "address": "تهران، خیابان آزادی",
        "customer_type": "online",
    },
    {
        "customer_id": "CUS-008",
        "customer_name": "رستوران سنتی شیراز",
        "phone": "09121234508",
        "email": "shiraz@rest.example",
        "address": "شیراز، خیابان زند",
        "customer_type": "wholesale",
    },
    {
        "customer_id": "CUS-009",
        "customer_name": "خانم سارا محمدی",
        "phone": "09121234509",
        "email": "s.mohammadi@mail.example",
        "address": "رشت، گلسار",
        "customer_type": "retail",
    },
    {
        "customer_id": "CUS-010",
        "customer_name": "شرکت پخش شمال",
        "phone": "09121234510",
        "email": "north@dist.example",
        "address": "ساری، خیابان فرهنگ",
        "customer_type": "wholesale",
    },
]

PRODUCTS: List[Dict[str, Any]] = [
    {
        "product_id": "PRD-001",
        "product_name": "سرور رکمونت R2",
        "category": "سرور",
        "description": "شاسی دو یونیت با هشت جایگاه دیسک",
        "unit": "دستگاه",
        "purchase_price": 850000,
        "selling_price": 980000,
        "minimum_stock": 20,
        "supplier_id": "SUP-004",
    },
    {
        "product_id": "PRD-002",
        "product_name": "سرور رکمونت R1",
        "category": "سرور",
        "description": "شاسی یک یونیت با چهار جایگاه دیسک",
        "unit": "دستگاه",
        "purchase_price": 95000,
        "selling_price": 115000,
        "minimum_stock": 50,
        "supplier_id": "SUP-004",
    },
    {
        "product_id": "PRD-003",
        "product_name": "سرور ایستاده T4",
        "category": "سرور",
        "description": "سرور اداری با چهار سینی دیسک",
        "unit": "دستگاه",
        "purchase_price": 42000,
        "selling_price": 52000,
        "minimum_stock": 100,
        "supplier_id": "SUP-001",
    },
    {
        "product_id": "PRD-004",
        "product_name": "پردازنده سرور ۱۶ هسته‌ای",
        "category": "پردازنده",
        "description": "پردازنده با ۳۲ رشته پردازشی",
        "unit": "عدد",
        "purchase_price": 180000,
        "selling_price": 220000,
        "minimum_stock": 30,
        "supplier_id": "SUP-001",
    },
    {
        "product_id": "PRD-005",
        "product_name": "رم سرور ۳۲ گیگابایت",
        "category": "حافظه",
        "description": "ماژول DDR4 ECC Registered",
        "unit": "عدد",
        "purchase_price": 28000,
        "selling_price": 36000,
        "minimum_stock": 80,
        "supplier_id": "SUP-002",
    },
    {
        "product_id": "PRD-006",
        "product_name": "رم سرور ۶۴ گیگابایت",
        "category": "حافظه",
        "description": "ماژول DDR5 ECC Registered",
        "unit": "عدد",
        "purchase_price": 65000,
        "selling_price": 79000,
        "minimum_stock": 40,
        "supplier_id": "SUP-004",
    },
    {
        "product_id": "PRD-007",
        "product_name": "هارد SAS دو ترابایت",
        "category": "ذخیره‌سازی",
        "description": "دیسک ۳٫۵ اینچی با سرعت ۷۲۰۰ دور",
        "unit": "عدد",
        "purchase_price": 95000,
        "selling_price": 120000,
        "minimum_stock": 25,
        "supplier_id": "SUP-002",
    },
    {
        "product_id": "PRD-008",
        "product_name": "درایو SSD سازمانی ۹۶۰ گیگابایت",
        "category": "ذخیره‌سازی",
        "description": "درایو ۲٫۵ اینچی با رابط SATA",
        "unit": "عدد",
        "purchase_price": 72000,
        "selling_price": 89000,
        "minimum_stock": 35,
        "supplier_id": "SUP-002",
    },
    {
        "product_id": "PRD-009",
        "product_name": "درایو NVMe سازمانی ۱٫۹۲ ترابایت",
        "category": "ذخیره‌سازی",
        "description": "درایو پرسرعت با رابط U.2",
        "unit": "عدد",
        "purchase_price": 110000,
        "selling_price": 145000,
        "minimum_stock": 20,
        "supplier_id": "SUP-003",
    },
    {
        "product_id": "PRD-010",
        "product_name": "کارت شبکه دو پورت",
        "category": "شبکه",
        "description": "دو درگاه ده گیگابیتی SFP+",
        "unit": "عدد",
        "purchase_price": 45000,
        "selling_price": 65000,
        "minimum_stock": 60,
        "supplier_id": "SUP-005",
    },
    {
        "product_id": "PRD-011",
        "product_name": "کابل شبکه Cat6",
        "category": "شبکه",
        "description": "پچ‌کورد دو متری رک",
        "unit": "عدد",
        "purchase_price": 55000,
        "selling_price": 85000,
        "minimum_stock": 40,
        "supplier_id": "SUP-005",
    },
    {
        "product_id": "PRD-012",
        "product_name": "کنترلر RAID سرور",
        "category": "ذخیره‌سازی",
        "description": "کنترلر هشت کانال SAS با حافظه کش",
        "unit": "عدد",
        "purchase_price": 480000,
        "selling_price": 620000,
        "minimum_stock": 15,
        "supplier_id": "SUP-005",
    },
    {
        "product_id": "PRD-013",
        "product_name": "فن سرور رکمونت",
        "category": "خنک‌کننده",
        "description": "ماژول فن قابل تعویض حین کار",
        "unit": "عدد",
        "purchase_price": 35000,
        "selling_price": 48000,
        "minimum_stock": 100,
        "supplier_id": "SUP-003",
    },
    {
        "product_id": "PRD-014",
        "product_name": "منبع تغذیه ۸۰۰ وات",
        "category": "تغذیه",
        "description": "پاور افزونه قابل تعویض حین کار",
        "unit": "عدد",
        "purchase_price": 42000,
        "selling_price": 58000,
        "minimum_stock": 50,
        "supplier_id": "SUP-003",
    },
    {
        "product_id": "PRD-015",
        "product_name": "سینی هارد سرور",
        "category": "متعلقات سرور",
        "description": "براکت دیسک ۲٫۵ اینچی",
        "unit": "عدد",
        "purchase_price": 48000,
        "selling_price": 62000,
        "minimum_stock": 70,
        "supplier_id": "SUP-001",
    },
]

# quantity, reserved – available computed automatically
INVENTORY: List[Dict[str, Any]] = [
    {"inventory_id": "INV-001", "product_id": "PRD-001", "quantity": 45, "reserved_quantity": 5, "warehouse_location": "A-01"},
    {"inventory_id": "INV-002", "product_id": "PRD-002", "quantity": 120, "reserved_quantity": 10, "warehouse_location": "A-02"},
    {"inventory_id": "INV-003", "product_id": "PRD-003", "quantity": 85, "reserved_quantity": 0, "warehouse_location": "A-03"},  # low stock
    {"inventory_id": "INV-004", "product_id": "PRD-004", "quantity": 55, "reserved_quantity": 5, "warehouse_location": "A-04"},
    {"inventory_id": "INV-005", "product_id": "PRD-005", "quantity": 200, "reserved_quantity": 20, "warehouse_location": "B-01"},
    {"inventory_id": "INV-006", "product_id": "PRD-006", "quantity": 30, "reserved_quantity": 2, "warehouse_location": "B-02"},  # low
    {"inventory_id": "INV-007", "product_id": "PRD-007", "quantity": 18, "reserved_quantity": 0, "warehouse_location": "B-03"},  # low
    {"inventory_id": "INV-008", "product_id": "PRD-008", "quantity": 90, "reserved_quantity": 8, "warehouse_location": "B-04"},
    {"inventory_id": "INV-009", "product_id": "PRD-009", "quantity": 40, "reserved_quantity": 3, "warehouse_location": "C-01"},
    {"inventory_id": "INV-010", "product_id": "PRD-010", "quantity": 150, "reserved_quantity": 15, "warehouse_location": "C-02"},
    {"inventory_id": "INV-011", "product_id": "PRD-011", "quantity": 75, "reserved_quantity": 5, "warehouse_location": "C-03"},
    {"inventory_id": "INV-012", "product_id": "PRD-012", "quantity": 12, "reserved_quantity": 2, "warehouse_location": "C-04"},  # low
    {"inventory_id": "INV-013", "product_id": "PRD-013", "quantity": 300, "reserved_quantity": 0, "warehouse_location": "D-01"},
    {"inventory_id": "INV-014", "product_id": "PRD-014", "quantity": 110, "reserved_quantity": 10, "warehouse_location": "D-02"},
    {"inventory_id": "INV-015", "product_id": "PRD-015", "quantity": 60, "reserved_quantity": 5, "warehouse_location": "D-03"},  # low
]

PURCHASES: List[Dict[str, Any]] = [
    {"purchase_id": "PUR-001", "supplier_id": "SUP-004", "product_id": "PRD-001", "quantity": 20, "unit_price": 850000, "status": "approved"},
    {"purchase_id": "PUR-002", "supplier_id": "SUP-004", "product_id": "PRD-002", "quantity": 50, "unit_price": 95000, "status": "pending"},
    {"purchase_id": "PUR-003", "supplier_id": "SUP-001", "product_id": "PRD-003", "quantity": 100, "unit_price": 42000, "status": "pending"},
    {"purchase_id": "PUR-004", "supplier_id": "SUP-001", "product_id": "PRD-004", "quantity": 30, "unit_price": 180000, "status": "received"},
    {"purchase_id": "PUR-005", "supplier_id": "SUP-002", "product_id": "PRD-005", "quantity": 80, "unit_price": 28000, "status": "approved"},
    {"purchase_id": "PUR-006", "supplier_id": "SUP-004", "product_id": "PRD-006", "quantity": 40, "unit_price": 65000, "status": "pending"},
    {"purchase_id": "PUR-007", "supplier_id": "SUP-002", "product_id": "PRD-007", "quantity": 25, "unit_price": 95000, "status": "rejected"},
    {"purchase_id": "PUR-008", "supplier_id": "SUP-005", "product_id": "PRD-010", "quantity": 60, "unit_price": 45000, "status": "approved"},
    {"purchase_id": "PUR-009", "supplier_id": "SUP-005", "product_id": "PRD-012", "quantity": 15, "unit_price": 480000, "status": "pending"},
    {"purchase_id": "PUR-010", "supplier_id": "SUP-003", "product_id": "PRD-013", "quantity": 100, "unit_price": 35000, "status": "received"},
]

SALES: List[Dict[str, Any]] = [
    {"sales_id": "SAL-001", "customer_id": "CUS-001", "product_id": "PRD-001", "quantity": 5, "unit_price": 980000, "discount": 0, "status": "completed"},
    {"sales_id": "SAL-002", "customer_id": "CUS-002", "product_id": "PRD-002", "quantity": 10, "unit_price": 115000, "discount": 5000, "status": "completed"},
    {"sales_id": "SAL-003", "customer_id": "CUS-003", "product_id": "PRD-003", "quantity": 20, "unit_price": 52000, "discount": 0, "status": "pending"},
    {"sales_id": "SAL-004", "customer_id": "CUS-004", "product_id": "PRD-004", "quantity": 2, "unit_price": 220000, "discount": 0, "status": "completed"},
    {"sales_id": "SAL-005", "customer_id": "CUS-005", "product_id": "PRD-005", "quantity": 30, "unit_price": 36000, "discount": 10000, "status": "confirmed"},
    {"sales_id": "SAL-006", "customer_id": "CUS-006", "product_id": "PRD-007", "quantity": 3, "unit_price": 120000, "discount": 0, "status": "pending"},
    {"sales_id": "SAL-007", "customer_id": "CUS-007", "product_id": "PRD-010", "quantity": 15, "unit_price": 65000, "discount": 0, "status": "shipped"},
    {"sales_id": "SAL-008", "customer_id": "CUS-008", "product_id": "PRD-006", "quantity": 8, "unit_price": 79000, "discount": 0, "status": "completed"},
    {"sales_id": "SAL-009", "customer_id": "CUS-009", "product_id": "PRD-009", "quantity": 1, "unit_price": 145000, "discount": 0, "status": "completed"},
    {"sales_id": "SAL-010", "customer_id": "CUS-010", "product_id": "PRD-011", "quantity": 10, "unit_price": 85000, "discount": 5000, "status": "pending"},
    {"sales_id": "SAL-011", "customer_id": "CUS-001", "product_id": "PRD-012", "quantity": 2, "unit_price": 620000, "discount": 20000, "status": "confirmed"},
    {"sales_id": "SAL-012", "customer_id": "CUS-003", "product_id": "PRD-015", "quantity": 12, "unit_price": 62000, "discount": 0, "status": "completed"},
    {"sales_id": "SAL-013", "customer_id": "CUS-005", "product_id": "PRD-008", "quantity": 6, "unit_price": 89000, "discount": 0, "status": "pending"},
    {"sales_id": "SAL-014", "customer_id": "CUS-002", "product_id": "PRD-014", "quantity": 5, "unit_price": 58000, "discount": 0, "status": "completed"},
    {"sales_id": "SAL-015", "customer_id": "CUS-007", "product_id": "PRD-013", "quantity": 20, "unit_price": 48000, "discount": 8000, "status": "shipped"},
]


def _insert_if_missing(manager: ExcelManager, sheet: str, records: List[Dict[str, Any]]) -> Dict[str, int]:
    """Insert records that do not already exist (by primary key). Idempotent."""
    inserted = 0
    skipped = 0
    failed = 0
    for record in records:
        result = manager.insert(sheet, record)
        if result.success:
            inserted += 1
        elif "Duplicate" in result.message or "duplicate" in result.message.lower():
            skipped += 1
        else:
            failed += 1
            logger.warning("Seed insert failed on %s: %s", sheet, result.message)
    return {"inserted": inserted, "skipped": skipped, "failed": failed}


def seed_database(manager: ExcelManager | None = None) -> OperationResult:
    """Initialize workbook and load demo data without duplicating existing rows."""
    settings = get_settings()
    if manager is None:
        manager = ExcelManager(settings.excel_path, backup_dir=settings.backup_path)

    init = manager.initialize_workbook()
    if not init.success:
        return OperationResult(False, f"Init failed: {init.message}", errors=init.errors)

    summary: Dict[str, Any] = {"init": init.message}

    batches = [
        ("Suppliers", SUPPLIERS),
        ("Customers", CUSTOMERS),
        ("Products", PRODUCTS),
        ("Inventory", INVENTORY),
        ("Purchases", PURCHASES),
        ("Sales", SALES),
    ]

    for sheet, records in batches:
        stats = _insert_if_missing(manager, sheet, records)
        summary[sheet] = stats
        logger.info("Seeded %s: %s", sheet, stats)

    # Sample agent log so the dashboard section is not empty
    sample_log = {
        "log_id": "LOG-SEED-001",
        "agent_name": "system",
        "action": "seed_database",
        "input_data": "phase1_demo",
        "output_data": str(summary),
        "status": "success",
        "execution_time": 0.0,
    }
    log_result = manager.insert("Agent_Logs", sample_log)
    summary["Agent_Logs"] = {
        "inserted": 1 if log_result.success else 0,
        "skipped": 1 if (not log_result.success and "Duplicate" in log_result.message) else 0,
        "failed": 0 if log_result.success or "Duplicate" in log_result.message else 1,
    }

    return OperationResult(True, "Seed completed.", data=summary)


def main() -> None:
    setup_logging()
    result = seed_database()
    if result.success:
        print("Seed OK:", result.message)
        print(result.data)
    else:
        print("Seed FAILED:", result.message)
        sys.exit(1)


if __name__ == "__main__":
    main()
