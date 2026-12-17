# Multi-Agent Business Management System

فاز ۱ – لایه داده مبتنی بر Excel و داشبورد Streamlit (فارسی / RTL)

سامانه برای مدیریت یکپارچه خرید، فروش و انبار طراحی شده و در فازهای بعد با سه عامل هوشمند (Purchase / Sales / Warehouse) روی LangGraph و یک LLM مشترک از طریق 9Router گسترش می‌یابد.

## ساختار پروژه

```text
multi-agent-business/
├── app.py                 # داشبورد Streamlit فارسی
├── config.py              # تنظیمات از محیط (.env)
├── requirements.txt
├── .env.example
├── data/business_data.xlsx
├── database/              # ExcelManager + schemas + seed
├── services/              # لایه سرویس برای UI و عامل‌های آینده
├── utils/                 # اعتبارسنجی و لاگ
├── logs/
├── backups/
└── tests/
```

## امکانات فاز ۱

- ورک‌بوک Excel با ۹ صفحه استاندارد
- CRUD امن با قفل فایل و نوشتن اتمیک
- قوانین کسب‌وکار موجودی (`available = quantity - reserved`)
- درخواست خرید/فروش در وضعیت `pending` موجودی را تغییر نمی‌دهد
- داده نمونه واقعی‌نما (idempotent)
- داشبورد فارسی RTL با Plotly
- آپلود/دانلود/اعتبارسنجی اکسل بدون جایگزینی فایل نامعتبر
- لایه `DataService` آماده برای عامل‌های فاز ۲

## نصب و اجرا

```bash
cd multi-agent-business

python -m venv .venv

# Windows
.venv\Scripts\activate

pip install -r requirements.txt

# اختیاری: کپی تنظیمات
copy .env.example .env

python -m database.seed_data

pytest -v

streamlit run app.py
```

## متغیرهای محیطی

نمونه‌ها در `.env.example`:

| متغیر | توضیح |
|--------|--------|
| `APP_NAME` | نام برنامه |
| `EXCEL_FILE` | مسیر فایل اکسل |
| `LLM_BASE_URL` | آدرس 9Router (فاز ۲) |
| `LLM_API_KEY` | کلید API (فاز ۲) |
| `LLM_MODEL` | نام مدل محلی (فاز ۲) |

فاز ۱ بدون اتصال به 9Router کامل کار می‌کند.

## معماری آماده برای فاز ۲

`DataService` تنها نقطه دسترسی داده برای عامل‌هاست. عامل‌ها نباید OpenPyXL را مستقیم صدا بزنند.

عامل‌های برنامه‌ریزی‌شده:

1. **Purchase Manager Agent** – تحلیل موجودی/فروش، پیشنهاد تأمین، ایجاد درخواست خرید
2. **Sales Manager Agent** – تحلیل تقاضا، ایجاد سفارش فروش، بررسی موجودی
3. **Warehouse Manager Agent** – کنترل موجودی، اعتبارسنجی حرکت کالا، جلوگیری از خروج نامعتبر

همه عامل‌ها یک کلاینت LLM مشترک (OpenAI-compatible از طریق 9Router) خواهند داشت و با LangGraph هماهنگ می‌شوند.

## محدودیت‌های شناخته‌شده (فاز ۱)

- ذخیره‌سازی فقط روی یک فایل Excel محلی است (مقیاس‌پذیری محدود)
- قفل فایل برای هم‌زمانی سبک مناسب است، نه برای ترافیک بالا
- عامل‌های AI هنوز پیاده‌سازی نشده‌اند
- احراز هویت کاربران در داشبورد وجود ندارد
- گزارش‌ساز پیشرفته و خروجی PDF پیاده نشده است

## تست‌ها

```bash
pytest -v
```

تست‌ها روی فایل‌های موقت اجرا می‌شوند و ورک‌بوک production را تغییر نمی‌دهند.
