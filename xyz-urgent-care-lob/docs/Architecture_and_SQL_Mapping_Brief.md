# Architecture & SQL Mapping Brief — XYZ Urgent Care LOB Application

**Project:** Phase 2 Enterprise Line-of-Business (LOB) Application  
**Domain:** XYZ Urgent Care (Phase 1 3NF Schema)  
**Stack:** Python 3 / Flask, Azure SQL Database (`pyodbc`) & SQLite 3, MongoDB/JSON Document Store, Redis/TTL Key-Value Store, Bootstrap 5  

---

## 1. System Architecture & Security Design

The XYZ Urgent Care LOB application uses a **layered MVC + Polyglot Persistence** architecture that separates presentation (`templates/`), workflow orchestration (`app.py`), parameterized SQL data access (`db.py`, `queries.py`), NoSQL document/cache stores (`polyglot_store.py`), and AI decision support (`ai_assistant.py`).

### Security & Data Access Hygiene
1. **Zero SQL Injection:** 100% of queries in `queries.py` use positional `?` bind parameters executed via DB-API (`cursor.execute(sql, params)`). User input is never interpolated into SQL strings. Additionally, the AI Natural Language-to-SQL bar passes all generated SQL through `validate_safe_select_sql()`, which rejects non-`SELECT` statements, semicolons, and DDL/DML keywords (`INSERT`, `UPDATE`, `DELETE`, `DROP`, `ALTER`, `EXEC`, `PRAGMA`, etc.).
2. **Credential Isolation:** Database server names, usernames, passwords, MongoDB URIs, Redis URLs, and optional Gemini API keys are loaded strictly from `.env` via `python-dotenv` (`.env` is excluded in `.gitignore`).
3. **Referential Integrity & Soft Deletes:** Master tables (`Patient`, `Doctor`, `Service_Item`) enforce `ON DELETE NO ACTION` / `RESTRICT` foreign keys and implement `Is_Active` soft-delete toggles so historical medical charts and invoices remain intact.

---

## 2. Polyglot Persistence Architecture (Extra Credit — Week 13-2)

Rather than forcing semi-structured triage questionnaires, immutable audit logs, and volatile waiting-room state into rigid 3NF relational tables, the application employs **three complementary persistence engines**, inspectable live at `/polyglot`:

| Paradigm | Engine (Cloud / Local) | Data Workload Stored | Architectural Justification |
| :--- | :--- | :--- | :--- |
| **Relational (3NF SQL)** | Azure SQL (`pyodbc`) / SQLite 3 | `Patient`, `Patient_Insurance`, `Doctor`, `Appointment`, `Service_Item`, `Invoice`, `Invoice_Line_Item` | Requires strict **ACID** transactions, foreign keys, composite primary keys, financial precision (`DECIMAL(10,2)`), and `CHECK` constraints (Rules 1–5). |
| **Document Store (NoSQL)** | MongoDB (`pymongo`) / Atomic JSON Store | `clinical_intake_docs` (vitals, respiratory vs. orthopedic vs. wound triage packets) and `audit_event_stream` | Triage schemas vary widely by visit type; storing heterogeneous nested JSON avoids sparse `NULL` columns and frequent `ALTER TABLE` migrations. |
| **Key-Value Store (NoSQL)** | Redis (`redis-py`) / TTL JSON KV Store | `clinic:waiting_queue`, `kpi:dashboard_summary` (60s TTL), `doctor:availability_snapshot` | Sub-millisecond reads for the live front-desk queue and KPI caching with automatic cache invalidation on SQL write commits. |

---

## 3. Screen-by-Screen Functional & SQL Mapping

### Screen 1: Executive Dashboard (`/`) & Analytics (`/analytics`)
- **Purpose:** Computes real-time financial and operational KPIs using SQL aggregates (`COUNT`, `SUM`, `AVG`, `MIN`, `MAX`), `GROUP BY`, and parameterized `HAVING` thresholds, cached in the KV store for 60 seconds. Also hosts the **AI Executive Brief** and **NL-to-SQL Query Bar**.
- **Executing SQL (KPI Summary):**
```sql
SELECT
    (SELECT COUNT(*) FROM Patient WHERE Is_Active = 1) AS Active_Patients,
    (SELECT COUNT(*) FROM Doctor WHERE Is_Active = 1 AND Operational_Status IN ('Active', 'On-Call')) AS Available_Doctors,
    (SELECT COUNT(*) FROM Appointment WHERE Status <> 'Canceled') AS Total_Valid_Visits,
    (SELECT COUNT(*) FROM Appointment a
        LEFT OUTER JOIN Invoice i ON a.Appointment_ID = i.Appointment_ID
        WHERE i.Invoice_ID IS NULL AND a.Status <> 'Canceled') AS Unbilled_Visits,
    COALESCE(SUM(i.Total_Amount), 0.00) AS Gross_Billed_Revenue,
    COALESCE(SUM(i.Insurance_Adjustment), 0.00) AS Total_Insurance_Covered,
    COALESCE(SUM(i.Amount_Paid), 0.00) AS Total_Collected,
    COALESCE(SUM(i.Total_Amount - i.Insurance_Adjustment - i.Amount_Paid), 0.00) AS Outstanding_AR,
    COALESCE(ROUND(AVG(i.Total_Amount), 2), 0.00) AS Avg_Invoice_Value,
    COALESCE(MIN(i.Total_Amount), 0.00) AS Min_Invoice_Value,
    COALESCE(MAX(i.Total_Amount), 0.00) AS Max_Invoice_Value
FROM Invoice i;
```
- **Executing SQL (`GROUP BY` + `HAVING` Doctor Utilization & Service Performance):**
```sql
SELECT
    d.Doctor_ID,
    CONCAT('Dr. ', d.First_Name, ' ', d.Last_Name) AS Doctor_Name,
    d.Specialty, d.Operational_Status,
    COUNT(DISTINCT a.Appointment_ID) AS Visit_Count,
    SUM(CASE WHEN a.Status = 'Completed' THEN 1 ELSE 0 END) AS Completed_Count,
    COALESCE(SUM(i.Total_Amount), 0.00) AS Gross_Billed,
    COALESCE(ROUND(AVG(i.Total_Amount), 2), 0.00) AS Avg_Visit_Bill,
    COALESCE(SUM(i.Amount_Paid), 0.00) AS Net_Collected
FROM Doctor d
LEFT OUTER JOIN Appointment a ON d.Doctor_ID = a.Doctor_ID AND a.Status <> 'Canceled'
LEFT OUTER JOIN Invoice i ON a.Appointment_ID = i.Appointment_ID
WHERE d.Is_Active = 1
GROUP BY d.Doctor_ID, d.First_Name, d.Last_Name, d.Specialty, d.Operational_Status
HAVING COUNT(DISTINCT a.Appointment_ID) >= ?
ORDER BY Gross_Billed DESC, Visit_Count DESC;
```
```sql
SELECT
    p.Patient_ID,
    CONCAT(p.First_Name, ' ', p.Last_Name) AS Patient_Name,
    p.Phone,
    COUNT(i.Invoice_ID) AS Open_Invoice_Count,
    SUM(i.Total_Amount) AS Total_Billed,
    SUM(i.Insurance_Adjustment) AS Total_Insurance_Adj,
    SUM(i.Amount_Paid) AS Total_Paid,
    SUM(i.Total_Amount - i.Insurance_Adjustment - i.Amount_Paid) AS Total_Balance_Due
FROM Patient p
INNER JOIN Appointment a ON p.Patient_ID = a.Patient_ID
INNER JOIN Invoice i ON a.Appointment_ID = i.Appointment_ID
WHERE i.Invoice_Status IN ('Unpaid', 'Insurance Pending')
GROUP BY p.Patient_ID, p.First_Name, p.Last_Name, p.Phone
HAVING SUM(i.Total_Amount - i.Insurance_Adjustment - i.Amount_Paid) > ?
ORDER BY Total_Balance_Due DESC;
```

---

### Screen 2: Master Catalog Management (`/catalog/doctors`, `/catalog/services`, `/catalog/patients`)
- **Purpose:** View, create, update, and soft-delete (`Is_Active = 0`) master entities (`Doctor`, `Service_Item`, `Patient`, and child `Patient_Insurance`). Includes a **"Test Hard DELETE"** action on Doctors that triggers `ON DELETE NO ACTION` (`IntegrityError`) to prove referential integrity.
- **Executing SQL (Soft Delete & Service Price Update preserving Rule 2):**
```sql
UPDATE Doctor SET Is_Active = ? WHERE Doctor_ID = ?;
UPDATE Service_Item SET Service_Name = ?, Standard_Price = ? WHERE Service_ID = ?;
UPDATE Patient_Insurance SET Verification_Status = ? WHERE Policy_ID = ?;
```

---

### Screen 3: Workflow 1 — Walk-In Check-In & Scheduling (`/workflows/schedule`)
- **Purpose:** Atomic intake transaction enforcing **Phase 1 Rule 1 (Staff Availability Constraint)**. Validates that the patient is active and the doctor is neither `Off-Duty` nor `On-Leave` before inserting `Appointment`, writing the schema-flexible triage JSON document (`clinical_intake_docs`), and adding the patient to the KV `clinic:waiting_queue`.
- **Executing SQL:**
```sql
SELECT Patient_ID, CONCAT(First_Name, ' ', Last_Name) AS Patient_Name, Is_Active, Signed_Consent_Form_Status
FROM Patient WHERE Patient_ID = ?;

SELECT Doctor_ID, CONCAT('Dr. ', First_Name, ' ', Last_Name) AS Doctor_Name, Operational_Status, Is_Active
FROM Doctor WHERE Doctor_ID = ?;
-- Application & sp_ScheduleAppointment abort & ROLLBACK if Operational_Status IN ('Off-Duty', 'On-Leave')

INSERT INTO Appointment (Patient_ID, Doctor_ID, Appointment_DateTime, Reason_For_Visit, Status, Record_Status)
VALUES (?, ?, ?, ?, 'Scheduled', 'Draft');
```

---

### Screen 4: Workflow 2 — Clinical Consultation & Record Finalization (`/workflows/consultation/<id>`)
- **Purpose:** Enforces **Phase 1 Rule 3 (Medical Record Completion Constraint)** both in application logic and via SQL `CK_Appointment_Rule3_FinalizedRecord`. Prevents `Record_Status = 'Finalized'` unless `Doctor_Notes`, `Diagnosis`, and `Treatment_Plan` are all non-empty; also appends lab orders/prescriptions to the Polyglot Document Store.
- **Executing SQL:**
```sql
UPDATE Appointment
SET Doctor_Notes = ?, Diagnosis = ?, Treatment_Plan = ?, Record_Status = ?, Status = ?
WHERE Appointment_ID = ?;
```

---

### Screen 5: Workflow 3 — Atomic Checkout & Billing (`/workflows/checkout`)
- **Purpose:** Multi-table atomic transaction across `Service_Item`, `Invoice`, `Invoice_Line_Item`, and `Appointment`. Enforces **Rule 2** (snapshots `Standard_Price` into `Historical_Price`), **Rule 4** (computes authoritative `Total_Amount`), and **Rule 5** (`Paid` requires `Amount_Paid >= Total_Amount - Insurance_Adjustment`), rolling back all writes on violation.
- **Executing SQL (inside single `COMMIT`/`ROLLBACK` transaction):**
```sql
SELECT Service_ID, Service_Name, Standard_Price, Is_Active FROM Service_Item WHERE Service_ID = ?;

INSERT INTO Invoice (Appointment_ID, Total_Amount, Insurance_Adjustment, Amount_Paid, Invoice_Status)
VALUES (?, ?, ?, ?, ?);

INSERT INTO Invoice_Line_Item (Invoice_ID, Service_ID, Quantity, Historical_Price)
VALUES (?, ?, ?, ?);

UPDATE Appointment SET Status = 'Completed' WHERE Appointment_ID = ?;
```

---

### Screen 6: Active Operations Manifest (`/views/operations` — `INNER JOIN`)
- **Purpose:** Reconstructs 3NF clinical and financial records into human-readable tables using a 4-table `INNER JOIN` manifest and a 6-table `INNER JOIN` itemized service ledger highlighting `Historical_Price` vs. `Current_Catalog_Price`.
- **Executing SQL:**
```sql
SELECT
    a.Appointment_ID, a.Appointment_DateTime, a.Reason_For_Visit,
    a.Status AS Appointment_Status, a.Diagnosis, a.Record_Status,
    p.Patient_ID, CONCAT(p.First_Name, ' ', p.Last_Name) AS Patient_Name, p.Phone AS Patient_Phone,
    d.Doctor_ID, CONCAT('Dr. ', d.First_Name, ' ', d.Last_Name) AS Doctor_Name, d.Specialty,
    i.Invoice_ID, i.Total_Amount, i.Insurance_Adjustment, i.Amount_Paid,
    (i.Total_Amount - i.Insurance_Adjustment - i.Amount_Paid) AS Balance_Due,
    i.Invoice_Status
FROM Appointment a
INNER JOIN Patient p ON a.Patient_ID = p.Patient_ID
INNER JOIN Doctor d  ON a.Doctor_ID = d.Doctor_ID
INNER JOIN Invoice i ON a.Appointment_ID = i.Appointment_ID
WHERE (? = 'ALL' OR i.Invoice_Status = ?)
  AND (? = '' OR p.First_Name LIKE ? OR p.Last_Name LIKE ? OR d.Last_Name LIKE ? OR a.Reason_For_Visit LIKE ?)
ORDER BY a.Appointment_DateTime DESC;
```

---

### Screen 7: Exception & Utilization Audit (`/views/audit` — `LEFT OUTER JOIN`)
- **Purpose:** Surfaces unutilized staff, never-billed catalog services, unbilled visits, patients with zero visits, and uninsured self-pay patients using `LEFT OUTER JOIN ... WHERE FK IS NULL`.
- **Executing SQL (Idle Doctors & Never-Billed Services):**
```sql
SELECT d.Doctor_ID, CONCAT('Dr. ', d.First_Name, ' ', d.Last_Name) AS Doctor_Name,
       d.Specialty, d.Operational_Status, d.Is_Active
FROM Doctor d
LEFT OUTER JOIN Appointment a ON d.Doctor_ID = a.Doctor_ID
WHERE a.Appointment_ID IS NULL
ORDER BY d.Is_Active DESC, d.Last_Name ASC;

SELECT s.Service_ID, s.Service_Name, s.Standard_Price, s.Is_Active
FROM Service_Item s
LEFT OUTER JOIN Invoice_Line_Item ili ON s.Service_ID = ili.Service_ID
WHERE ili.Service_ID IS NULL
ORDER BY s.Is_Active DESC, s.Service_Name ASC;
```
