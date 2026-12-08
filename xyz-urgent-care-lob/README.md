# XYZ Urgent Care — Enterprise Line-of-Business (LOB) Application

A full-stack **Line-of-Business (LOB)** web application built on top of the Phase 1 Third Normal Form (3NF) **XYZ Urgent Care** schema using **Python**, **Flask**, **Bootstrap 5**, **Parameterised SQL (Azure SQL Database / SQLite)**, **Polyglot Persistence (Document Store + Key-Value Cache)**, and **AI-Assisted Operational Intelligence**.

---

## 1. Key Capabilities & Rubric Alignment

- **3NF Schema & Referential Integrity (`schema_and_seed.sql` / `schema_and_seed_sqlite.sql`)**:
  - All 7 Phase 1 tables (`Patient`, `Patient_Insurance`, `Doctor`, `Appointment`, `Service_Item`, `Invoice`, `Invoice_Line_Item`) with composite PKs, foreign keys (`ON DELETE NO ACTION` / `RESTRICT`), `UNIQUE` constraints, and table-level `CHECK` constraints.
  - Seeded with **15 Patients**, **14 Insurance Policies**, **12 Doctors**, **14 Service Items**, **24 Appointments**, **20 Invoices**, and **39 Invoice Line Items**.
- **Master Catalog Management + Enterprise Soft Deletes**:
  - Full management for **Doctors**, **Clinical Services**, and **Patients & Insurance Policies**.
  - Uses `Is_Active` soft-delete / reactivation toggles instead of physical `DELETE FROM`, plus a live **"Test Hard DELETE"** button demonstrating SQL FK rejection (`ON DELETE NO ACTION`).
- **Core Operational Workflows (Multi-Table Atomic Transactions)**:
  1. **Walk-In Check-In & Scheduling (`/workflows/schedule`)** — Enforces **Rule 1** (blocks `Off-Duty` / `On-Leave` doctors with `ROLLBACK`) while saving a schema-flexible triage packet to the Document Store and pushing to the KV waiting queue.
  2. **Clinical Consultation & Finalization (`/workflows/consultation/<id>`)** — Enforces **Rule 3** (blocks `Finalized` medical records unless `Doctor_Notes`, `Diagnosis`, and `Treatment_Plan` are all populated).
  3. **Multi-Item Checkout & Payment Settlement (`/workflows/checkout`, `/workflows/invoice/<id>/pay`)** — Enforces **Rule 2** (snapshots `Standard_Price` into `Historical_Price`), **Rule 4** (`Total_Amount = SUM(Quantity * Historical_Price)`), and **Rule 5** (`Paid` requires `Amount_Paid >= Total_Amount - Insurance_Adjustment`).
- **Multi-Table Operational Views**:
  - **Active Operations Manifest (`/views/operations`)**: 4-table and 6-table `INNER JOIN` views displaying human-readable names, balances, and `Historical_Price` vs. `Current_Catalog_Price` variance.
  - **Exception & Utilization Audit (`/views/audit`)**: 5 dedicated `LEFT OUTER JOIN` queries surfacing idle doctors, never-ordered services, patients with zero visits, unbilled active appointments, and self-pay patients.
- **Executive Analytics & KPI Dashboard (`/`, `/analytics`)**:
  - Real-time SQL `COUNT`, `SUM`, `AVG`, `MIN`, `MAX`, `GROUP BY`, and interactive `HAVING` threshold filters.
- **Extra Credit #1 — AI-Assisted Operational Intelligence (`+5%`)**:
  - **AI Executive Operations Brief** (synthesizes SQL KPIs + Audit exceptions + Polyglot metrics).
  - **Natural Language-to-SQL Query Bar** (strictly guarded read-only `SELECT` execution; supports optional `GEMINI_API_KEY` via `google-genai` or runs 100% offline via the built-in deterministic engine).
- **Extra Credit #2 — 3-Paradigm Polyglot Persistence (Week 13-2)**:
  - **Relational SQL (3NF)**: ACID clinical & financial transactions (`Azure SQL` or `SQLite 3`).
  - **Document Store (`MongoDB` or local atomic JSON Document Store)**: Heterogeneous `clinical_intake_docs` & immutable `audit_event_stream`.
  - **Key-Value Store (`Redis` or local TTL KV Store)**: Sub-ms `kpi:dashboard_summary` cache (60s TTL) and live `clinic:waiting_queue`.

---

## 2. Quick Start (Local Zero-Config Demo Mode)

The application runs immediately out-of-the-box with Python 3 and built-in SQLite + local Document/KV stores (no external cloud server required):

1. **Create and activate a virtual environment**:
   ```bash
   python3 -m venv venv
   source venv/bin/activate   # Windows: venv\Scripts\activate
   ```
2. **Install dependencies**:
   ```bash
   pip install -r requirements.txt
   ```
   *(If you only want local SQLite mode without ODBC/Mongo/Redis/Gemini drivers, `pip install Flask python-dotenv` is sufficient.)*
3. **Configure `.env`**:
   ```bash
   cp .env.example .env
   ```
   Keep `DB_BACKEND=sqlite`, `DOC_BACKEND=local`, and `KV_BACKEND=local` for instant local execution.
4. **Run the application**:
   ```bash
   python app.py
   ```
5. Open your browser to **`http://127.0.0.1:5000`**. On first launch, `db.py` automatically creates `data/xyz_urgent_care.db` from `schema_and_seed_sqlite.sql`, and `polyglot_store.py` initializes `data/nosql_documents.json` and `data/kv_store.json`.

---

## 3. Cloud Mode (Azure SQL + MongoDB + Redis + Gemini API)

1. Execute `schema_and_seed.sql` against your **Azure SQL Database** (e.g., via Azure Data Studio or SSMS).
2. Update `.env` with your cloud connection settings (never commit `.env`!):
   ```ini
   DB_BACKEND=azuresql
   DB_SERVER=your-server.database.windows.net
   DB_DATABASE=ist210-db-dong
   DB_USERNAME=your-username
   DB_PASSWORD=your-password
   DB_DRIVER={ODBC Driver 18 for SQL Server}

   DOC_BACKEND=mongodb
   MONGODB_URI=mongodb+srv://...
   KV_BACKEND=redis
   REDIS_URL=redis://...
   GEMINI_API_KEY=your-gemini-api-key
   ```
3. Ensure Microsoft ODBC Driver 18 for SQL Server is installed (`brew install msodbcsql18 unixodbc` on macOS).
4. Start with `python app.py`.

---

## 4. Project Structure

```text
xyz-urgent-care-lob/
├── app.py                        # Flask routes, workflows, & security orchestration
├── db.py                         # Parameterized SQL abstraction (Azure SQL / SQLite)
├── queries.py                    # Centralized parameterized SQL query repository
├── polyglot_store.py             # Document Store (MongoDB/Local) & KV Store (Redis/Local)
├── ai_assistant.py               # AI Executive Brief & Guarded NL-to-SQL engine
├── schema_and_seed.sql           # Deliverable 1: Azure SQL T-SQL DDL, Views, SPs & Seed
├── schema_and_seed_sqlite.sql    # SQLite 3 local mirror DDL, Views & Seed
├── requirements.txt
├── .env.example
├── templates/                    # Bootstrap 5 Jinja2 UI templates
└── docs/
    ├── Architecture_and_SQL_Mapping_Brief.md
    └── Demo_Walkthrough_Script.md
```
