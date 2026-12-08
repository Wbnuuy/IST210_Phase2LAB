"""
AI-Assisted Operational Intelligence Module (Extra Credit +5%).

Provides two intelligent features:
  1. Automated Executive Operations Brief: Synthesizes live SQL KPIs, Utilization
     Audit exceptions, and Polyglot store metrics into actionable recommendations.
  2. Natural Language-to-SQL Assistant: Translates plain-English clinic questions
     into strictly validated, read-only SELECT queries against the 3NF schema.

Uses Google Gemini (`google-genai`) when GEMINI_API_KEY is configured in .env,
and falls back gracefully to a built-in deterministic clinical analytics engine
when running offline without an external API key.
"""

import os
import re
try:
    from dotenv import load_dotenv
except ImportError:
    def load_dotenv(*args, **kwargs):
        return False

from db import get_db_backend, query_all

load_dotenv()

try:
    from google import genai
except ImportError:
    genai = None

SCHEMA_CONTEXT = """
Tables in XYZ Urgent Care 3NF Database:
- Patient (Patient_ID, First_Name, Last_Name, Street_Address, City, State, Zip_Code, DOB, Phone, Email, Signed_Consent_Form_Status, Is_Active)
- Patient_Insurance (Policy_ID, Patient_ID, Insurance_Provider, Policy_Number, Verification_Status)
- Doctor (Doctor_ID, First_Name, Last_Name, Specialty, Operational_Status, Is_Active)
- Service_Item (Service_ID, Service_Name, Standard_Price, Is_Active)
- Appointment (Appointment_ID, Patient_ID, Doctor_ID, Appointment_DateTime, Reason_For_Visit, Status, Doctor_Notes, Diagnosis, Treatment_Plan, Record_Status)
- Invoice (Invoice_ID, Appointment_ID, Billed_Date, Total_Amount, Insurance_Adjustment, Amount_Paid, Invoice_Status)
- Invoice_Line_Item (Invoice_ID, Service_ID, Quantity, Historical_Price)
"""

FORBIDDEN_SQL_PATTERN = re.compile(
    r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|TRUNCATE|CREATE|REPLACE|EXEC|EXECUTE|ATTACH|DETACH|PRAGMA|MERGE|GRANT|REVOKE)\b",
    re.IGNORECASE,
)


def _get_gemini_client():
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key or genai is None:
        return None
    return genai.Client(api_key=api_key)


def validate_safe_select_sql(sql: str) -> tuple[bool, str]:
    """Ensure AI-generated or templated SQL is strictly a single read-only SELECT statement."""
    cleaned = sql.strip()
    # Strip markdown code fences if an LLM included them
    cleaned = re.sub(r"^```(?:sql)?\s*", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s*```$", "", cleaned).strip()
    if cleaned.endswith(";"):
        cleaned = cleaned[:-1].strip()

    if not cleaned:
        return False, "Empty SQL statement."
    if ";" in cleaned:
        return False, "Multiple SQL statements are prohibited."
    if not re.match(r"^(SELECT|WITH)\b", cleaned, re.IGNORECASE):
        return False, "Only read-only SELECT queries are permitted."
    match = FORBIDDEN_SQL_PATTERN.search(cleaned)
    if match:
        return False, f"Forbidden SQL keyword detected: {match.group(1)}"

    return True, cleaned


# ==============================================================================
# 1. AUTOMATED EXECUTIVE BRIEF GENERATOR
# ==============================================================================

def generate_executive_brief(
    kpis: dict,
    idle_doctors: list[dict],
    unused_services: list[dict],
    unbilled_visits: list[dict],
    outstanding_accounts: list[dict],
    polyglot_counts: dict,
) -> dict:
    """
    Generate prioritized operational insights from live SQL + Polyglot metrics.
    Returns dict with keys: engine, summary, recommendations.
    """
    client = _get_gemini_client()
    if client is not None:
        model_name = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash"
        prompt = (
            "You are the Chief Operations Advisor for XYZ Urgent Care. Based on the live "
            "relational SQL KPIs and NoSQL polyglot metrics below, write a concise 1-paragraph "
            "executive summary followed by 4 crisp, prioritized operational recommendations.\n\n"
            f"KPIs: {kpis}\n"
            f"Idle Doctors ({len(idle_doctors)}): {[d['Doctor_Name'] for d in idle_doctors]}\n"
            f"Unused Services ({len(unused_services)}): {[s['Service_Name'] for s in unused_services]}\n"
            f"Unbilled Visits ({len(unbilled_visits)}): {[u['Appointment_ID'] for u in unbilled_visits]}\n"
            f"Outstanding Patient Balances ({len(outstanding_accounts)}): {outstanding_accounts[:5]}\n"
            f"Polyglot NoSQL Docs: {polyglot_counts}\n"
        )
        try:
            response = client.models.generate_content(model=model_name, contents=prompt)
            text = (response.text or "").strip()
            if text:
                return {
                    "engine": f"Gemini AI ({model_name})",
                    "summary": text,
                    "recommendations": [],
                }
        except Exception:
            pass

    # Built-in deterministic operational analytics engine (100% offline-capable)
    gross = float(kpis.get("Gross_Billed_Revenue") or 0)
    collected = float(kpis.get("Total_Collected") or 0)
    ins_covered = float(kpis.get("Total_Insurance_Covered") or 0)
    ar = float(kpis.get("Outstanding_AR") or 0)
    unbilled_cnt = int(kpis.get("Unbilled_Visits") or 0)
    avg_inv = float(kpis.get("Avg_Invoice_Value") or 0)

    collection_rate = round(((collected + ins_covered) / gross * 100), 1) if gross > 0 else 100.0
    summary = (
        f"XYZ Urgent Care has generated ${gross:,.2f} in gross billed services across "
        f"{int(kpis.get('Total_Valid_Visits') or 0)} active/completed clinical encounters "
        f"(average visit charge ${avg_inv:,.2f}), achieving a {collection_rate}% settlement & "
        f"insurance-coverage rate with ${ar:,.2f} in open receivables."
    )

    recommendations = []
    if unbilled_cnt > 0:
        est_capture = unbilled_cnt * (avg_inv if avg_inv > 0 else 150.0)
        recommendations.append(
            f"[Revenue Capture] {unbilled_cnt} non-canceled visit(s) lack an invoice "
            f"(estimated ~${est_capture:,.2f} uncaptured revenue). Prioritize front-desk Checkout Workflow."
        )
    if ar > 0:
        top_debtor = outstanding_accounts[0]["Patient_Name"] if outstanding_accounts else "open accounts"
        recommendations.append(
            f"[Accounts Receivable] ${ar:,.2f} remains unpaid across {len(outstanding_accounts)} patient account(s) "
            f"(largest balance: {top_debtor}). Follow up on 'Unpaid' and 'Insurance Pending' claims."
        )
    active_idle = [d for d in idle_doctors if d.get("Is_Active") == 1 and d.get("Operational_Status") in ("Active", "On-Call")]
    if active_idle:
        names = ", ".join(d["Doctor_Name"] for d in active_idle)
        recommendations.append(
            f"[Clinician Utilization] Available clinician(s) with zero assigned visits: {names}. "
            "Route incoming walk-ins to balance examination queue load."
        )
    active_unused = [s for s in unused_services if s.get("Is_Active") == 1]
    if active_unused:
        svc_names = ", ".join(s["Service_Name"] for s in active_unused)
        recommendations.append(
            f"[Service Catalog Optimization] {len(active_unused)} active catalog item(s) have never been billed "
            f"({svc_names}). Review pricing visibility or bundle promotion."
        )
    recommendations.append(
        f"[Polyglot Telemetry] Document Store holds {polyglot_counts.get('clinical_intake_docs', 0)} "
        f"rich triage packets and {polyglot_counts.get('audit_event_stream', 0)} immutable audit events."
    )

    return {
        "engine": "Deterministic Clinical Operations Engine (Offline Mode)",
        "summary": summary,
        "recommendations": recommendations,
    }


# ==============================================================================
# 2. NATURAL LANGUAGE-TO-SQL QUERY ASSISTANT
# ==============================================================================

PRESET_NL_RULES = [
    (
        ("unpaid", "owe", "balance", "receivable", "outstanding"),
        "Outstanding Patient Balances & Unpaid Invoices",
        """
        SELECT
            i.Invoice_ID,
            CONCAT(p.First_Name, ' ', p.Last_Name) AS Patient_Name,
            p.Phone,
            i.Invoice_Status,
            i.Total_Amount,
            i.Insurance_Adjustment,
            i.Amount_Paid,
            (i.Total_Amount - i.Insurance_Adjustment - i.Amount_Paid) AS Balance_Due
        FROM Invoice i
        INNER JOIN Appointment a ON i.Appointment_ID = a.Appointment_ID
        INNER JOIN Patient p ON a.Patient_ID = p.Patient_ID
        WHERE i.Invoice_Status IN ('Unpaid', 'Insurance Pending')
        ORDER BY Balance_Due DESC
        """,
    ),
    (
        ("idle", "zero", "no appointment", "unassigned", "unused doctor"),
        "Doctors With Zero Assigned Appointments (LEFT OUTER JOIN)",
        """
        SELECT
            d.Doctor_ID,
            CONCAT('Dr. ', d.First_Name, ' ', d.Last_Name) AS Doctor_Name,
            d.Specialty,
            d.Operational_Status,
            d.Is_Active
        FROM Doctor d
        LEFT OUTER JOIN Appointment a ON d.Doctor_ID = a.Doctor_ID
        WHERE a.Appointment_ID IS NULL
        ORDER BY d.Is_Active DESC, d.Last_Name ASC
        """,
    ),
    (
        ("historical", "price", "catalog", "difference", "variance"),
        "Historical Invoice Prices vs. Current Service Catalog Prices (Rule 2 Proof)",
        """
        SELECT
            i.Invoice_ID,
            s.Service_Name,
            ili.Quantity,
            ili.Historical_Price,
            s.Standard_Price AS Current_Standard_Price,
            (s.Standard_Price - ili.Historical_Price) AS Catalog_Difference
        FROM Invoice_Line_Item ili
        INNER JOIN Invoice i ON ili.Invoice_ID = i.Invoice_ID
        INNER JOIN Service_Item s ON ili.Service_ID = s.Service_ID
        WHERE ili.Historical_Price <> s.Standard_Price
        ORDER BY i.Invoice_ID ASC
        """,
    ),
    (
        ("never", "unused service", "unbilled service", "not ordered"),
        "Service Catalog Items Never Billed on Any Invoice",
        """
        SELECT
            s.Service_ID,
            s.Service_Name,
            s.Standard_Price,
            s.Is_Active
        FROM Service_Item s
        LEFT OUTER JOIN Invoice_Line_Item ili ON s.Service_ID = ili.Service_ID
        WHERE ili.Service_ID IS NULL
        ORDER BY s.Service_Name ASC
        """,
    ),
    (
        ("doctor", "revenue", "workload", "top", "most"),
        "Revenue & Visit Workload by Attending Doctor",
        """
        SELECT
            CONCAT('Dr. ', d.First_Name, ' ', d.Last_Name) AS Doctor_Name,
            d.Specialty,
            d.Operational_Status,
            COUNT(DISTINCT a.Appointment_ID) AS Total_Visits,
            COALESCE(SUM(i.Total_Amount), 0.00) AS Gross_Revenue,
            COALESCE(ROUND(AVG(i.Total_Amount), 2), 0.00) AS Avg_Invoice
        FROM Doctor d
        LEFT OUTER JOIN Appointment a ON d.Doctor_ID = a.Doctor_ID AND a.Status <> 'Canceled'
        LEFT OUTER JOIN Invoice i ON a.Appointment_ID = i.Appointment_ID
        WHERE d.Is_Active = 1
        GROUP BY d.Doctor_ID, d.First_Name, d.Last_Name, d.Specialty, d.Operational_Status
        ORDER BY Gross_Revenue DESC
        """,
    ),
    (
        ("insurance", "payer", "pending", "verified", "self-pay"),
        "Patient Insurance Verification & Payer Mix",
        """
        SELECT
            CONCAT(p.First_Name, ' ', p.Last_Name) AS Patient_Name,
            COALESCE(pi.Insurance_Provider, 'Self-Pay (No Policy)') AS Insurance_Provider,
            COALESCE(pi.Policy_Number, 'N/A') AS Policy_Number,
            COALESCE(pi.Verification_Status, 'Self-Pay') AS Verification_Status
        FROM Patient p
        LEFT OUTER JOIN Patient_Insurance pi ON p.Patient_ID = pi.Patient_ID
        WHERE p.Is_Active = 1
        ORDER BY Verification_Status ASC, p.Last_Name ASC
        """,
    ),
    (
        ("unbilled", "missing invoice", "checkout", "scheduled", "draft"),
        "Active or Completed Appointments Missing an Invoice",
        """
        SELECT
            a.Appointment_ID,
            a.Appointment_DateTime,
            CONCAT(p.First_Name, ' ', p.Last_Name) AS Patient_Name,
            CONCAT('Dr. ', d.First_Name, ' ', d.Last_Name) AS Doctor_Name,
            a.Status AS Appointment_Status,
            a.Record_Status,
            a.Reason_For_Visit
        FROM Appointment a
        INNER JOIN Patient p ON a.Patient_ID = p.Patient_ID
        INNER JOIN Doctor d ON a.Doctor_ID = d.Doctor_ID
        LEFT OUTER JOIN Invoice i ON a.Appointment_ID = i.Appointment_ID
        WHERE i.Invoice_ID IS NULL AND a.Status <> 'Canceled'
        ORDER BY a.Appointment_DateTime DESC
        """,
    ),
]


def nl_to_sql_and_execute(conn, question: str) -> dict:
    """
    Convert a natural-language question into a safe SELECT SQL query and execute it.
    """
    q = (question or "").strip()
    if not q:
        return {"error": "Please enter a question to query the database."}

    dialect = "T-SQL (Azure SQL)" if get_db_backend() == "azuresql" else "SQLite 3"
    generated_sql = None
    explanation = None
    engine_used = "Deterministic Intent-to-SQL Mapper (Offline Mode)"

    client = _get_gemini_client()
    if client is not None:
        model_name = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash"
        prompt = (
            f"Convert the user's question into a SINGLE read-only {dialect} SELECT query "
            "for the XYZ Urgent Care schema below. Return ONLY raw SQL with no markdown or commentary.\n\n"
            f"{SCHEMA_CONTEXT}\n"
            f"User Question: {q}"
        )
        try:
            resp = client.models.generate_content(model=model_name, contents=prompt)
            candidate = (resp.text or "").strip()
            ok, cleaned = validate_safe_select_sql(candidate)
            if ok:
                generated_sql = cleaned
                explanation = f"Generated dynamically via Gemini ({model_name})"
                engine_used = f"Gemini NL-to-SQL ({model_name})"
        except Exception:
            generated_sql = None

    if generated_sql is None:
        q_lower = q.lower()
        for keywords, title, sql_template in PRESET_NL_RULES:
            if any(kw in q_lower for kw in keywords):
                generated_sql = " ".join(line.strip() for line in sql_template.strip().splitlines())
                explanation = title
                break

    if generated_sql is None:
        # Safe default overview query if question doesn't match specific keywords
        generated_sql = (
            "SELECT s.Service_Name, s.Standard_Price, COUNT(ili.Invoice_ID) AS Times_Ordered, "
            "COALESCE(SUM(ili.Quantity * ili.Historical_Price), 0.00) AS Total_Revenue "
            "FROM Service_Item s LEFT OUTER JOIN Invoice_Line_Item ili ON s.Service_ID = ili.Service_ID "
            "GROUP BY s.Service_ID, s.Service_Name, s.Standard_Price ORDER BY Total_Revenue DESC"
        )
        explanation = "Service Catalog Revenue Breakdown (Default Summary)"

    ok, safe_sql_or_err = validate_safe_select_sql(generated_sql)
    if not ok:
        return {
            "question": q,
            "sql": generated_sql,
            "engine": engine_used,
            "error": f"Security Guard Blocked Query: {safe_sql_or_err}",
        }

    try:
        rows = query_all(conn, safe_sql_or_err)
        columns = list(rows[0].keys()) if rows else []
        return {
            "question": q,
            "explanation": explanation,
            "sql": safe_sql_or_err,
            "engine": engine_used,
            "columns": columns,
            "rows": rows,
            "error": None,
        }
    except Exception as exc:
        return {
            "question": q,
            "explanation": explanation,
            "sql": safe_sql_or_err,
            "engine": engine_used,
            "columns": [],
            "rows": [],
            "error": f"Query Execution Error: {exc}",
        }
