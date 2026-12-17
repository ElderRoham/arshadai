"""Pydantic schemas and sheet metadata for the Excel workbook."""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field, field_validator, model_validator


# ---------------------------------------------------------------------------
# Sheet metadata
# ---------------------------------------------------------------------------

REQUIRED_SHEETS: List[str] = [
    "Products",
    "Suppliers",
    "Customers",
    "Inventory",
    "Purchases",
    "Sales",
    "Transactions",
    "Agent_Logs",
    "Reports",
]

SHEET_COLUMNS: Dict[str, List[str]] = {
    "Products": [
        "product_id",
        "product_name",
        "category",
        "description",
        "unit",
        "purchase_price",
        "selling_price",
        "minimum_stock",
        "supplier_id",
        "is_active",
        "created_at",
        "updated_at",
    ],
    "Suppliers": [
        "supplier_id",
        "supplier_name",
        "contact_person",
        "phone",
        "email",
        "address",
        "is_active",
        "created_at",
    ],
    "Customers": [
        "customer_id",
        "customer_name",
        "phone",
        "email",
        "address",
        "customer_type",
        "created_at",
    ],
    "Inventory": [
        "inventory_id",
        "product_id",
        "quantity",
        "reserved_quantity",
        "available_quantity",
        "warehouse_location",
        "last_updated",
    ],
    "Purchases": [
        "purchase_id",
        "supplier_id",
        "product_id",
        "quantity",
        "unit_price",
        "total_amount",
        "status",
        "request_date",
        "approved_date",
    ],
    "Sales": [
        "sales_id",
        "customer_id",
        "product_id",
        "quantity",
        "unit_price",
        "discount",
        "total_amount",
        "status",
        "order_date",
    ],
    "Transactions": [
        "transaction_id",
        "product_id",
        "transaction_type",
        "quantity",
        "reference_id",
        "description",
        "transaction_date",
    ],
    "Agent_Logs": [
        "log_id",
        "agent_name",
        "action",
        "input_data",
        "output_data",
        "status",
        "execution_time",
        "created_at",
    ],
    "Reports": [
        "report_id",
        "report_type",
        "report_title",
        "report_content",
        "created_at",
    ],
}

SHEET_ID_FIELDS: Dict[str, str] = {
    "Products": "product_id",
    "Suppliers": "supplier_id",
    "Customers": "customer_id",
    "Inventory": "inventory_id",
    "Purchases": "purchase_id",
    "Sales": "sales_id",
    "Transactions": "transaction_id",
    "Agent_Logs": "log_id",
    "Reports": "report_id",
}

# Fields that must be present on insert (excluding auto-computed ones)
SHEET_REQUIRED_FIELDS: Dict[str, List[str]] = {
    "Products": [
        "product_id",
        "product_name",
        "category",
        "unit",
        "purchase_price",
        "selling_price",
        "minimum_stock",
    ],
    "Suppliers": ["supplier_id", "supplier_name"],
    "Customers": ["customer_id", "customer_name"],
    "Inventory": ["inventory_id", "product_id", "quantity"],
    "Purchases": [
        "purchase_id",
        "supplier_id",
        "product_id",
        "quantity",
        "unit_price",
        "status",
    ],
    "Sales": [
        "sales_id",
        "customer_id",
        "product_id",
        "quantity",
        "unit_price",
        "status",
    ],
    "Transactions": [
        "transaction_id",
        "product_id",
        "transaction_type",
        "quantity",
    ],
    "Agent_Logs": ["log_id", "agent_name", "action", "status"],
    "Reports": ["report_id", "report_type", "report_title"],
}


class PurchaseStatus(str, Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    RECEIVED = "received"
    CANCELLED = "cancelled"


class SalesStatus(str, Enum):
    PENDING = "pending"
    CONFIRMED = "confirmed"
    SHIPPED = "shipped"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


class TransactionType(str, Enum):
    IN = "in"
    OUT = "out"
    ADJUST = "adjust"
    RESERVE = "reserve"
    RELEASE = "release"


# ---------------------------------------------------------------------------
# Pydantic models
# ---------------------------------------------------------------------------


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


class ProductCreate(BaseModel):
    product_id: str
    product_name: str
    category: str
    description: str = ""
    unit: str = "عدد"
    purchase_price: float = Field(ge=0)
    selling_price: float = Field(ge=0)
    minimum_stock: float = Field(ge=0)
    supplier_id: str = ""
    is_active: bool = True
    created_at: Optional[str] = None
    updated_at: Optional[str] = None

    @field_validator("product_id", "product_name", "category", "unit")
    @classmethod
    def non_empty(cls, v: str) -> str:
        if not str(v).strip():
            raise ValueError("field cannot be empty")
        return str(v).strip()


class SupplierCreate(BaseModel):
    supplier_id: str
    supplier_name: str
    contact_person: str = ""
    phone: str = ""
    email: str = ""
    address: str = ""
    is_active: bool = True
    created_at: Optional[str] = None

    @field_validator("supplier_id", "supplier_name")
    @classmethod
    def non_empty(cls, v: str) -> str:
        if not str(v).strip():
            raise ValueError("field cannot be empty")
        return str(v).strip()


class CustomerCreate(BaseModel):
    customer_id: str
    customer_name: str
    phone: str = ""
    email: str = ""
    address: str = ""
    customer_type: str = "retail"
    created_at: Optional[str] = None

    @field_validator("customer_id", "customer_name")
    @classmethod
    def non_empty(cls, v: str) -> str:
        if not str(v).strip():
            raise ValueError("field cannot be empty")
        return str(v).strip()


class InventoryCreate(BaseModel):
    inventory_id: str
    product_id: str
    quantity: float = Field(ge=0)
    reserved_quantity: float = Field(default=0, ge=0)
    available_quantity: Optional[float] = None
    warehouse_location: str = "A-01"
    last_updated: Optional[str] = None

    @model_validator(mode="after")
    def compute_available(self) -> "InventoryCreate":
        if self.reserved_quantity > self.quantity:
            raise ValueError("reserved_quantity cannot exceed quantity")
        self.available_quantity = self.quantity - self.reserved_quantity
        return self


class PurchaseCreate(BaseModel):
    purchase_id: str
    supplier_id: str
    product_id: str
    quantity: float = Field(gt=0)
    unit_price: float = Field(ge=0)
    total_amount: Optional[float] = None
    status: str = PurchaseStatus.PENDING.value
    request_date: Optional[str] = None
    approved_date: Optional[str] = None

    @model_validator(mode="after")
    def compute_total(self) -> "PurchaseCreate":
        self.total_amount = round(self.quantity * self.unit_price, 2)
        status = str(self.status).lower().strip()
        allowed = {s.value for s in PurchaseStatus}
        if status not in allowed:
            raise ValueError(f"invalid purchase status: {self.status}")
        self.status = status
        if status == PurchaseStatus.PENDING.value:
            self.approved_date = None
        return self


class SalesCreate(BaseModel):
    sales_id: str
    customer_id: str
    product_id: str
    quantity: float = Field(gt=0)
    unit_price: float = Field(ge=0)
    discount: float = Field(default=0, ge=0)
    total_amount: Optional[float] = None
    status: str = SalesStatus.PENDING.value
    order_date: Optional[str] = None

    @model_validator(mode="after")
    def compute_total(self) -> "SalesCreate":
        gross = self.quantity * self.unit_price
        if self.discount > gross:
            raise ValueError("discount cannot exceed total amount")
        self.total_amount = round(gross - self.discount, 2)
        status = str(self.status).lower().strip()
        allowed = {s.value for s in SalesStatus}
        if status not in allowed:
            raise ValueError(f"invalid sales status: {self.status}")
        self.status = status
        return self


class TransactionCreate(BaseModel):
    transaction_id: str
    product_id: str
    transaction_type: str
    quantity: float
    reference_id: str = ""
    description: str = ""
    transaction_date: Optional[str] = None

    @field_validator("transaction_type")
    @classmethod
    def valid_type(cls, v: str) -> str:
        allowed = {t.value for t in TransactionType}
        value = str(v).lower().strip()
        if value not in allowed:
            raise ValueError(f"invalid transaction_type: {v}")
        return value


class AgentLogCreate(BaseModel):
    log_id: str
    agent_name: str
    action: str
    input_data: str = ""
    output_data: str = ""
    status: str = "success"
    execution_time: float = 0.0
    created_at: Optional[str] = None


class ReportCreate(BaseModel):
    report_id: str
    report_type: str
    report_title: str
    report_content: str = ""
    created_at: Optional[str] = None


SHEET_MODELS: Dict[str, type[BaseModel]] = {
    "Products": ProductCreate,
    "Suppliers": SupplierCreate,
    "Customers": CustomerCreate,
    "Inventory": InventoryCreate,
    "Purchases": PurchaseCreate,
    "Sales": SalesCreate,
    "Transactions": TransactionCreate,
    "Agent_Logs": AgentLogCreate,
    "Reports": ReportCreate,
}


def apply_defaults(sheet_name: str, data: Dict[str, Any]) -> Dict[str, Any]:
    """Fill timestamps and computed fields before validation."""
    now = _now_iso()
    result = dict(data)

    if sheet_name == "Products":
        result.setdefault("description", "")
        result.setdefault("unit", "عدد")
        result.setdefault("is_active", True)
        result.setdefault("supplier_id", "")
        result.setdefault("created_at", now)
        result["updated_at"] = now
    elif sheet_name == "Suppliers":
        result.setdefault("contact_person", "")
        result.setdefault("phone", "")
        result.setdefault("email", "")
        result.setdefault("address", "")
        result.setdefault("is_active", True)
        result.setdefault("created_at", now)
    elif sheet_name == "Customers":
        result.setdefault("phone", "")
        result.setdefault("email", "")
        result.setdefault("address", "")
        result.setdefault("customer_type", "retail")
        result.setdefault("created_at", now)
    elif sheet_name == "Inventory":
        result.setdefault("reserved_quantity", 0)
        result.setdefault("warehouse_location", "A-01")
        result["last_updated"] = now
        qty = float(result.get("quantity", 0) or 0)
        reserved = float(result.get("reserved_quantity", 0) or 0)
        result["available_quantity"] = qty - reserved
    elif sheet_name == "Purchases":
        result.setdefault("status", PurchaseStatus.PENDING.value)
        result.setdefault("request_date", now)
        qty = float(result.get("quantity", 0) or 0)
        price = float(result.get("unit_price", 0) or 0)
        result["total_amount"] = round(qty * price, 2)
        if str(result.get("status", "")).lower() == PurchaseStatus.PENDING.value:
            result["approved_date"] = None
        elif result.get("approved_date") in (None, ""):
            result["approved_date"] = now
    elif sheet_name == "Sales":
        result.setdefault("discount", 0)
        result.setdefault("status", SalesStatus.PENDING.value)
        result.setdefault("order_date", now)
        qty = float(result.get("quantity", 0) or 0)
        price = float(result.get("unit_price", 0) or 0)
        discount = float(result.get("discount", 0) or 0)
        result["total_amount"] = round(qty * price - discount, 2)
    elif sheet_name == "Transactions":
        result.setdefault("reference_id", "")
        result.setdefault("description", "")
        result.setdefault("transaction_date", now)
    elif sheet_name == "Agent_Logs":
        result.setdefault("input_data", "")
        result.setdefault("output_data", "")
        result.setdefault("status", "success")
        result.setdefault("execution_time", 0.0)
        result.setdefault("created_at", now)
    elif sheet_name == "Reports":
        result.setdefault("report_content", "")
        result.setdefault("created_at", now)

    return result
