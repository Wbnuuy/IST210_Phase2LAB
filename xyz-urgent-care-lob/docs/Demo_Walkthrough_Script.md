# Live Walkthrough / Video Demo Script (5–7 Minutes)

Use this step-by-step script when recording your walkthrough of **XYZ Urgent Care LOB**.

1. **0:00 – 1:00 | Executive Dashboard & KPIs (`/`)**
   - Point out the top KPI cards (`Gross Billed Revenue`, `Net Patient Collected`, `Outstanding AR`, `Unbilled Visits`) computed directly via SQL `SUM`, `AVG`, `MIN`, `MAX`, and `COUNT`.
   - Note the **KV Cache Hit/Miss badge** and the **Live Digital Waiting Queue** powered by Polyglot Persistence.
   - Show the **Clinician Productivity (`GROUP BY Doctor`)** table.

2. **1:00 – 2:00 | Master Catalogs, Soft Deletes & FK Integrity (`/catalog/doctors`, `/catalog/services`)**
   - Open **Doctors & Availability**: Click **Test Hard DELETE** on Dr. Sarah Jenkins (who has assigned visits) to trigger and display the intercepted SQL `ON DELETE NO ACTION` / `RESTRICT` foreign key error.
   - Click **Deactivate** (Soft Delete) on a doctor, toggle **Show Archived Doctors**, and explain how `Is_Active = 0` preserves historical medical records, then reactivate if desired.
   - Open **Clinical Service Catalog**: Mention **Rule 2** (updating `Standard_Price` leaves historical `Invoice_Line_Item.Historical_Price` intact, proven in the Itemized Ledger!).

3. **2:00 – 3:30 | Workflow 1 & 2 + Business Rule Validation (`/workflows/schedule`, `/workflows/consultation/22`)**
   - **Trigger Rule 1 Failure:** On **Walk-In Check-In & Scheduling**, select any patient and **Dr. Elena Vance (`Off-Duty`)**, enter a reason for visit, and submit. Show the red **Rule 1 Violation (Transaction Rolled Back)** alert.
   - **Successful Check-In:** Now select **Dr. Claire Bennett (`Active`)**, fill in the **Polyglot Clinical Intake Profile** (vitals + symptoms), and submit. Show the appointment committed and added to the Waiting Queue.
   - **Trigger Rule 3 Failure:** Click **Consult / Chart** on Appointment `#22`, leave `Diagnosis` or `Treatment Plan` blank, change `Record Status` to `Finalized`, and click Save. Show the **Rule 3 Violation (Transaction Rolled Back)** alert. Then fill in all 3 fields and save cleanly as `Finalized`.

4. **3:30 – 4:45 | Workflow 3: Atomic Multi-Line Checkout & Rule 5 (`/workflows/checkout`)**
   - Select Appointment `#22` (or `#23`), add 2 service items (e.g., `Urgent Care Office Visit - Level 3` + `Rapid Strep & Flu Panel`).
   - **Trigger Rule 5 Failure:** Enter `$0.00` paid, choose status `Paid`, and submit. Show the **Rule 5 Violation (Rolled Back)** alert!
   - **Successful Atomic Commit:** Enter the full net amount paid (or set status to `Unpaid`), submit, and observe the redirect to **Active Operations Manifest (`INNER JOIN`)**.

5. **4:45 – 5:45 | Multi-Table Views (`INNER JOIN` & `LEFT OUTER JOIN`) (`/views/operations`, `/views/audit`)**
   - On **Active Operations Manifest**, show the 4-table `INNER JOIN` plus the **Itemized Service Ledger (6-table `INNER JOIN`)** where older invoices show `$135.00` `Historical_Price` vs `$150.00` `Current_Catalog_Price` (**Rule 2 Proof**).
   - Switch to **Utilization Audit (`LEFT OUTER JOIN`)**: Showcase **Idle Doctors**, **Never-Billed Services** (`Travel Vaccine Consultation`, `DOT Commercial Driver Physical`), **Patients with Zero Visits**, and **Unbilled Visits**.

6. **5:45 – 6:45 | Extra Credit Showcase: AI Assistant (`/analytics`) & Polyglot Inspector (`/polyglot`)**
   - On **Analytics & AI**, click **Generate AI Executive Brief** and run a **Natural Language-to-SQL** query (e.g., *"Which patients have unpaid balances?"*) showing the generated read-only SQL and live result table.
   - Open **Polyglot Store (`/polyglot`)**: Highlight the 3-paradigm architecture (**SQL 3NF** + **Document Store `clinical_intake_docs` & `audit_event_stream`** including the blocked Rule 1/3/5 rollback events + **Key-Value Store** TTL cache & waiting queue).
