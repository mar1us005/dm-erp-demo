# DM ERP: business management for an IT distribution company

**English** · [Română](README.ro.md)

> **Demo project.** The code comes from an application used daily in a real company. Company and client data, network
> addresses, bank accounts and internal materials were removed or replaced with test data.

A web ERP for a company that imports IT components and distributes them to B2B clients. It replaced an old system
(Delphi + Firebird) and works alongside 1C 7.7, which stays in use for accounting.

**Stack:** Python 3.13 · Django 5 · Django REST Framework · PostgreSQL · React · Vite · Vitest · pytest · Caddy (HTTPS) · PowerShell (Windows Server install)

## What it does

- **Stock by serial number and FIFO batch:** receipts, issues, transfers between warehouses, stocktaking, reservations
  that expire, assembling and disassembling PCs from components, cost per serial number and cost revaluation.
- **Sales:** quote → proforma invoice → reservation → invoice → warranty certificate, with price lists (Retail, B2B,
  Dealer) and suggested prices based on competitors' prices.
- **Money:** cash desks and accounts in several currencies (MDL, EUR, USD), receipts, payments, debts and advances per
  client, daily National Bank of Moldova rates.
- **Integrations:** e-Factura (the state e-invoicing system), maib business bank statements through the API, two-way sync
  with 1C 7.7 through OLE.
- **Decision reports:** profitability, monthly profit and loss, stock ageing, serial number register, debt ageing, sales
  bonuses, and a home page with charts for each role.
- **Security:** roles (administrator, accountant, director, salesperson, warehouse) checked on the server, two-step
  verification (TOTP), per-device sessions, lockout after failed attempts, change log.
- **Delivery:** cryptographically signed update packages, installation with automatic rollback, daily database backups
  with a test restore, a Windows installer for the computers on the network.

## In numbers

- ~44,000 lines of Python and ~25,000 lines of JavaScript/React
- **1,292 backend tests** (pytest) and **399 frontend tests** (Vitest), run automatically on every push (GitHub Actions)
- 25+ Django modules, each with its logic in `services.py`, separate from the HTTP layer

## Structure

| Folder | Contents |
|---|---|
| [`erp/backend`](erp/backend) | the Django server, one module per domain (`stock`, `sales`, `cash`, `bank`, `efactura`, `sync1c`, `insights` …) |
| [`erp/frontend`](erp/frontend) | the React interface, organised by feature (`features/`) |
| [`erp/deploy`](erp/deploy) | PowerShell scripts for installation, updates, backup and HTTPS |
| [`docs/arhitectura.md`](docs/arhitectura.md) | code organisation rules (in Romanian) |

## Running it locally

Without `DATABASE_URL` the application uses SQLite (development only).

```bash
cd erp/backend
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements-dev.txt   # on Linux/macOS: .venv/bin/python
.venv/Scripts/python manage.py migrate
.venv/Scripts/python manage.py seed_demo
.venv/Scripts/python manage.py createsuperuser

cd ../frontend
npm install
npm run build

cd ../backend
.venv/Scripts/python manage.py runserver
```

The application opens at `http://127.0.0.1:8000`. The interface is in Romanian.

Tests: `python -m pytest -q` in `erp/backend`, `npm test` in `erp/frontend`.

## How I worked

I started from the company's processes: I talked to the people who use the program, described each flow (goods receipt,
sales, bank, stocktaking) and turned it into modules and tests. The code was written with the help of AI tools. I set the
requirements, the architecture and the data, checked and corrected the generated code, and took the application all the
way to daily use.

---

Author: **Marius Dicusara**
