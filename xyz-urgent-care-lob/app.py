"""
XYZ Urgent Care - Enterprise Line-of-Business (LOB) Web Application.

Implements Phase 2 on top of the Phase 1 3NF schema:
  - Master Catalog Management (Doctors, Services, Patients & Insurance) with Soft Deletes
  - Multi-Step Atomic Operational Workflows enforcing Phase 1 Domain Rules 1-5
  - Multi-Table Operational Views (INNER JOIN Manifest & LEFT OUTER JOIN Utilization Audits)
  - Executive KPI & Analytics Dashboard (GROUP BY, HAVING, SUM/COUNT/AVG/MIN/MAX)
  - Extra Credit #1: AI-Assisted Executive Brief & Natural Language-to-SQL Assistant
  - Extra Credit #2: 3-Paradigm Polyglot Persistence (SQL + Document Store + Key-Value Store)
"""

import os
from datetime import datetime
from flask import Flask, flash, redirect, render_template, request, url_for

try:
    from dotenv import load_dotenv
except ImportError:
    def load_dotenv(*args, **kwargs):
        return False

import queries as q
from ai_assistant import generate_executive_brief, nl_to_sql_and_execute
from db import (
    execute_insert_get_id,
    execute_write,
    get_db_backend,
    get_db_connection,
    init_sqlite_db,
    is_integrity_error,
    query_all,
    query_one,
)
from polyglot_store import doc_store, kv_store

load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "xyz-urgent-care-lob-secret-key")
app.config["TEMPLATES_AUTO_RELOAD"] = True
app.jinja_env.auto_reload = True


@app.after_request
def add_no_cache_headers(response):
    """Prevent stale browser/template caching during local LOB portal development."""
    if os.getenv("FLASK_DEBUG", "true").lower() == "true":
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        response.headers["Pragma"] = "no-cache"
    return response


@app.context_processor
def inject_globals():
    """Expose active backend & Polyglot status across all templates."""
    sql_backend = get_db_backend()
    waiting_queue = kv_store.get("clinic:waiting_queue") or []
    return {
        "sql_backend_label": "Azure SQL Database (T-SQL)" if sql_backend == "azuresql" else "SQLite 3 (Local 3NF)",
        "sql_backend": sql_backend,
        "doc_status": doc_store.status_info(),
        "kv_status": kv_store.status_info(),
        "waiting_queue_count": len(waiting_queue),
    }


def _invalidate_operational_caches():
    kv_store.delete("kpi:dashboard_summary")
    kv_store.delete("doctor:availability_snapshot")


def _get_cached_kpis(conn) -> tuple[dict, bool]:
    """Fetch executive KPIs using KV Cache (60s TTL) backed by live SQL."""
    cached = kv_store.get("kpi:dashboard_summary")
    if cached is not None:
        return cached, True
    kpis = query_one(conn, q.SQL_KPI_SUMMARY) or {}
    kv_store.set("kpi:dashboard_summary", kpis, ttl_seconds=60)
    return kpis, False


# ==============================================================================
# 1. EXECUTIVE DASHBOARD (GROUP BY, AGGREGATES, KV WAITING QUEUE & AI BRIEF)
# ==============================================================================

@app.route("/", methods=["GET", "POST"])
def dashboard():
    conn = None
    ai_brief = None
    try:
        conn = get_db_connection()
        kpis, cache_hit = _get_cached_kpis(conn)
        doctor_kpis = query_all(conn, q.SQL_ANALYTICS_BY_DOCTOR, (0,))
        service_kpis = query_all(conn, q.SQL_ANALYTICS_BY_SERVICE, (1,))
        outstanding_accounts = query_all(conn, q.SQL_ANALYTICS_OUTSTANDING_ACCOUNTS, (0,))
        unbilled_visits = query_all(conn, q.SQL_AUDIT_UNBILLED_APPOINTMENTS)
        waiting_queue = kv_store.get("clinic:waiting_queue") or []

        if request.method == "POST" and request.form.get("action") == "ai_brief":
            idle_docs = query_all(conn, q.SQL_AUDIT_IDLE_DOCTORS)
            unused_svcs = query_all(conn, q.SQL_AUDIT_UNUSED_SERVICES)
            ai_brief = generate_executive_brief(
                kpis=kpis,
                idle_doctors=idle_docs,
                unused_services=unused_svcs,
                unbilled_visits=unbilled_visits,
                outstanding_accounts=outstanding_accounts,
                polyglot_counts=doc_store.counts(),
            )

        return render_template(
            "dashboard.html",
            kpis=kpis,
            cache_hit=cache_hit,
            doctor_kpis=doctor_kpis,
            service_kpis=service_kpis[:6],
            outstanding_accounts=outstanding_accounts,
            unbilled_visits=unbilled_visits,
            waiting_queue=waiting_queue,
            ai_brief=ai_brief,
        )
    except Exception as exc:
        flash(f"Dashboard error: {exc}", "danger")
        return render_template(
            "dashboard.html",
            kpis={},
            cache_hit=False,
            doctor_kpis=[],
            service_kpis=[],
            outstanding_accounts=[],
            unbilled_visits=[],
            waiting_queue=[],
            ai_brief=None,
        )
    finally:
        if conn:
            conn.close()


# ==============================================================================
# 2. MASTER CATALOG MANAGEMENT (CRUD + SOFT DELETES + FK PROTECTION DEMO)
# ==============================================================================

@app.route("/catalog/doctors")
def catalog_doctors():
    show_archived = 1 if request.args.get("show_archived") == "1" else 0
    conn = None
    try:
        conn = get_db_connection()
        doctors = query_all(conn, q.SQL_LIST_DOCTORS, (show_archived,))
        return render_template("catalog_doctors.html", doctors=doctors, show_archived=show_archived)
    except Exception as exc:
        flash(f"Failed to load Doctor catalog: {exc}", "danger")
        return render_template("catalog_doctors.html", doctors=[], show_archived=show_archived)
    finally:
        if conn:
            conn.close()


@app.route("/catalog/doctors/create", methods=["POST"])
def create_doctor():
    first_name = (request.form.get("first_name") or "").strip()
    last_name = (request.form.get("last_name") or "").strip()
    specialty = (request.form.get("specialty") or "").strip()
    op_status = (request.form.get("operational_status") or "Active").strip()

    if not first_name or not last_name or not specialty:
        flash("First name, last name, and specialty are required.", "warning")
        return redirect(url_for("catalog_doctors"))

    conn = None
    try:
        conn = get_db_connection()
        new_id = execute_insert_get_id(conn, q.SQL_INSERT_DOCTOR, (first_name, last_name, specialty, op_status))
        conn.commit()
        _invalidate_operational_caches()
        doc_store.log_audit_event(
            "MASTER_CREATED", "Clinic Admin", "Doctor", new_id, "COMMITTED",
            {"doctor_name": f"Dr. {first_name} {last_name}", "specialty": specialty, "status": op_status},
        )
        flash(f"Added Dr. {first_name} {last_name} ({op_status}) to Doctor catalog.", "success")
    except Exception as exc:
        if conn:
            conn.rollback()
        flash(f"Could not create doctor: {exc}", "danger")
    finally:
        if conn:
            conn.close()
    return redirect(url_for("catalog_doctors"))


@app.route("/catalog/doctors/<int:doctor_id>/update", methods=["POST"])
def update_doctor(doctor_id: int):
    first_name = (request.form.get("first_name") or "").strip()
    last_name = (request.form.get("last_name") or "").strip()
    specialty = (request.form.get("specialty") or "").strip()
    op_status = (request.form.get("operational_status") or "Active").strip()

    conn = None
    try:
        conn = get_db_connection()
        execute_write(conn, q.SQL_UPDATE_DOCTOR, (first_name, last_name, specialty, op_status, doctor_id))
        conn.commit()
        _invalidate_operational_caches()
        doc_store.log_audit_event(
            "MASTER_UPDATED", "Clinic Admin", "Doctor", doctor_id, "COMMITTED",
            {"doctor_name": f"Dr. {first_name} {last_name}", "operational_status": op_status},
        )
        flash(f"Updated Dr. {first_name} {last_name} (Status: {op_status}).", "success")
    except Exception as exc:
        if conn:
            conn.rollback()
        flash(f"Failed to update doctor: {exc}", "danger")
    finally:
        if conn:
            conn.close()
    return redirect(url_for("catalog_doctors", show_archived=request.args.get("show_archived", "0")))


@app.route("/catalog/doctors/<int:doctor_id>/toggle", methods=["POST"])
def toggle_doctor_active(doctor_id: int):
    new_active = int(request.form.get("new_active", "0"))
    conn = None
    try:
        conn = get_db_connection()
        execute_write(conn, q.SQL_TOGGLE_DOCTOR_ACTIVE, (new_active, doctor_id))
        conn.commit()
        _invalidate_operational_caches()
        action_label = "MASTER_REACTIVATE" if new_active == 1 else "MASTER_SOFT_DELETE"
        doc_store.log_audit_event(
            action_label, "Clinic Admin", "Doctor", doctor_id, "COMMITTED",
            {"Is_Active": new_active, "audit_preserved": True},
        )
        msg = "Doctor reactivated." if new_active == 1 else "Doctor soft-deleted (Is_Active = 0). Historical appointments preserved!"
        flash(msg, "info" if new_active == 0 else "success")
    except Exception as exc:
        if conn:
            conn.rollback()
        flash(f"Failed to toggle doctor status: {exc}", "danger")
    finally:
        if conn:
            conn.close()
    return redirect(url_for("catalog_doctors", show_archived="1"))


@app.route("/catalog/doctors/<int:doctor_id>/test-delete", methods=["POST"])
def test_hard_delete_doctor(doctor_id: int):
    """Demonstrates FK Referential Integrity (ON DELETE NO ACTION) vs Soft Delete."""
    conn = None
    try:
        conn = get_db_connection()
        execute_write(conn, q.SQL_TEST_DELETE_DOCTOR, (doctor_id,))
        conn.rollback()  # Never actually commit physical delete on master test
        flash(
            f"Doctor #{doctor_id} had no appointments, so SQL allowed DELETE (rolled back to preserve catalog). "
            "Try clicking 'Test Hard DELETE' on a doctor with Assigned Appointments > 0 to trigger FK rejection!",
            "warning",
        )
    except Exception as exc:
        if conn:
            conn.rollback()
        if is_integrity_error(exc):
            doc_store.log_audit_event(
                "FK_DELETE_BLOCKED", "Clinic Admin", "Doctor", doctor_id, "ROLLED_BACK",
                {"reason": str(exc)},
            )
            flash(
                f"Referential Integrity Enforced (ON DELETE NO ACTION): Physical DELETE of Doctor #{doctor_id} "
                f"was rejected by the relational engine ({exc}). Use Soft-Delete (Deactivate) instead to preserve audit trails.",
                "danger",
            )
        else:
            flash(f"Delete test error: {exc}", "danger")
    finally:
        if conn:
            conn.close()
    return redirect(url_for("catalog_doctors"))


@app.route("/catalog/services")
def catalog_services():
    show_archived = 1 if request.args.get("show_archived") == "1" else 0
    conn = None
    try:
        conn = get_db_connection()
        services = query_all(conn, q.SQL_LIST_SERVICES, (show_archived,))
        return render_template("catalog_services.html", services=services, show_archived=show_archived)
    except Exception as exc:
        flash(f"Failed to load Service catalog: {exc}", "danger")
        return render_template("catalog_services.html", services=[], show_archived=show_archived)
    finally:
        if conn:
            conn.close()


@app.route("/catalog/services/create", methods=["POST"])
def create_service():
    name = (request.form.get("service_name") or "").strip()
    price_raw = request.form.get("standard_price") or ""
    try:
        price = round(float(price_raw), 2)
    except ValueError:
        flash("Standard price must be a valid number.", "warning")
        return redirect(url_for("catalog_services"))

    if not name or price < 0:
        flash("Service name is required and Standard Price must be >= 0.", "warning")
        return redirect(url_for("catalog_services"))

    conn = None
    try:
        conn = get_db_connection()
        new_id = execute_insert_get_id(conn, q.SQL_INSERT_SERVICE, (name, price))
        conn.commit()
        doc_store.log_audit_event(
            "MASTER_CREATED", "Billing Admin", "Service_Item", new_id, "COMMITTED",
            {"service_name": name, "standard_price": price},
        )
        flash(f"Service '{name}' (${price:.2f}) added to catalog.", "success")
    except Exception as exc:
        if conn:
            conn.rollback()
        flash(f"Could not add service: {exc}", "danger")
    finally:
        if conn:
            conn.close()
    return redirect(url_for("catalog_services"))


@app.route("/catalog/services/<int:service_id>/update", methods=["POST"])
def update_service(service_id: int):
    name = (request.form.get("service_name") or "").strip()
    price_raw = request.form.get("standard_price") or ""
    try:
        price = round(float(price_raw), 2)
    except ValueError:
        flash("Invalid price format.", "warning")
        return redirect(url_for("catalog_services"))

    if not name or price < 0:
        flash("Service name required and price must be >= $0.00.", "warning")
        return redirect(url_for("catalog_services"))

    conn = None
    try:
        conn = get_db_connection()
        execute_write(conn, q.SQL_UPDATE_SERVICE, (name, price, service_id))
        conn.commit()
        doc_store.log_audit_event(
            "SERVICE_PRICE_UPDATED", "Billing Admin", "Service_Item", service_id, "COMMITTED",
            {"service_name": name, "new_standard_price": price, "rule_2_historical_preserved": True},
        )
        flash(
            f"Updated '{name}' Standard Price to ${price:.2f}. "
            "Rule 2 Enforced: Previously billed Invoice_Line_Item.Historical_Price rows remain unchanged!",
            "success",
        )
    except Exception as exc:
        if conn:
            conn.rollback()
        flash(f"Failed to update service: {exc}", "danger")
    finally:
        if conn:
            conn.close()
    return redirect(url_for("catalog_services", show_archived=request.args.get("show_archived", "0")))


@app.route("/catalog/services/<int:service_id>/toggle", methods=["POST"])
def toggle_service_active(service_id: int):
    new_active = int(request.form.get("new_active", "0"))
    conn = None
    try:
        conn = get_db_connection()
        execute_write(conn, q.SQL_TOGGLE_SERVICE_ACTIVE, (new_active, service_id))
        conn.commit()
        doc_store.log_audit_event(
            "MASTER_REACTIVATE" if new_active == 1 else "MASTER_SOFT_DELETE",
            "Billing Admin", "Service_Item", service_id, "COMMITTED",
            {"Is_Active": new_active},
        )
        flash(
            "Service item reactivated." if new_active == 1 else "Service item archived (Is_Active = 0). Past invoices preserved.",
            "info" if new_active == 0 else "success",
        )
    except Exception as exc:
        if conn:
            conn.rollback()
        flash(f"Failed to toggle service status: {exc}", "danger")
    finally:
        if conn:
            conn.close()
    return redirect(url_for("catalog_services", show_archived="1"))


@app.route("/catalog/patients")
def catalog_patients():
    show_archived = 1 if request.args.get("show_archived") == "1" else 0
    conn = None
    try:
        conn = get_db_connection()
        patients = query_all(conn, q.SQL_LIST_PATIENTS, (show_archived,))
        policies = query_all(conn, q.SQL_LIST_ALL_INSURANCE_POLICIES)
        return render_template(
            "catalog_patients.html",
            patients=patients,
            policies=policies,
            show_archived=show_archived,
        )
    except Exception as exc:
        flash(f"Failed to load Patient registry: {exc}", "danger")
        return render_template("catalog_patients.html", patients=[], policies=[], show_archived=show_archived)
    finally:
        if conn:
            conn.close()


@app.route("/catalog/patients/create", methods=["POST"])
def create_patient():
    first_name = (request.form.get("first_name") or "").strip()
    last_name = (request.form.get("last_name") or "").strip()
    street = (request.form.get("street_address") or "").strip()
    city = (request.form.get("city") or "").strip()
    state = (request.form.get("state") or "").strip().upper()
    zip_code = (request.form.get("zip_code") or "").strip()
    dob = (request.form.get("dob") or "").strip()
    phone = (request.form.get("phone") or "").strip()
    email = (request.form.get("email") or "").strip() or None
    consent = (request.form.get("consent_status") or "Pending").strip()

    ins_provider = (request.form.get("insurance_provider") or "").strip()
    ins_policy_num = (request.form.get("policy_number") or "").strip()
    ins_status = (request.form.get("verification_status") or "Pending").strip()

    if not all([first_name, last_name, street, city, state, zip_code, dob, phone]):
        flash("All required patient demographic fields must be completed.", "warning")
        return redirect(url_for("catalog_patients"))

    conn = None
    try:
        conn = get_db_connection()
        patient_id = execute_insert_get_id(
            conn,
            q.SQL_INSERT_PATIENT,
            (first_name, last_name, street, city, state[:2], zip_code, dob, phone, email, consent),
        )
        if ins_provider and ins_policy_num:
            execute_insert_get_id(
                conn,
                q.SQL_INSERT_INSURANCE,
                (patient_id, ins_provider, ins_policy_num, ins_status),
            )
        conn.commit()
        _invalidate_operational_caches()
        doc_store.log_audit_event(
            "PATIENT_REGISTERED", "Front Desk Receptionist", "Patient", patient_id, "COMMITTED",
            {"name": f"{first_name} {last_name}", "has_insurance": bool(ins_provider)},
        )
        flash(f"Registered patient {first_name} {last_name} (ID #{patient_id}).", "success")
    except Exception as exc:
        if conn:
            conn.rollback()
        flash(f"Failed to register patient: {exc}", "danger")
    finally:
        if conn:
            conn.close()
    return redirect(url_for("catalog_patients"))


@app.route("/catalog/patients/<int:patient_id>/update", methods=["POST"])
def update_patient(patient_id: int):
    first_name = (request.form.get("first_name") or "").strip()
    last_name = (request.form.get("last_name") or "").strip()
    street = (request.form.get("street_address") or "").strip()
    city = (request.form.get("city") or "").strip()
    state = (request.form.get("state") or "").strip().upper()[:2]
    zip_code = (request.form.get("zip_code") or "").strip()
    phone = (request.form.get("phone") or "").strip()
    email = (request.form.get("email") or "").strip() or None
    consent = (request.form.get("consent_status") or "Pending").strip()

    conn = None
    try:
        conn = get_db_connection()
        execute_write(
            conn,
            q.SQL_UPDATE_PATIENT,
            (first_name, last_name, street, city, state, zip_code, phone, email, consent, patient_id),
        )
        conn.commit()
        flash(f"Updated patient {first_name} {last_name} (Consent: {consent}).", "success")
    except Exception as exc:
        if conn:
            conn.rollback()
        flash(f"Failed to update patient: {exc}", "danger")
    finally:
        if conn:
            conn.close()
    return redirect(url_for("catalog_patients"))


@app.route("/catalog/patients/<int:patient_id>/toggle", methods=["POST"])
def toggle_patient_active(patient_id: int):
    new_active = int(request.form.get("new_active", "0"))
    conn = None
    try:
        conn = get_db_connection()
        execute_write(conn, q.SQL_TOGGLE_PATIENT_ACTIVE, (new_active, patient_id))
        conn.commit()
        _invalidate_operational_caches()
        doc_store.log_audit_event(
            "MASTER_REACTIVATE" if new_active == 1 else "MASTER_SOFT_DELETE",
            "Front Desk Receptionist", "Patient", patient_id, "COMMITTED",
            {"Is_Active": new_active},
        )
        flash(
            "Patient profile reactivated." if new_active == 1 else "Patient archived (Is_Active = 0). Clinical & billing history preserved.",
            "info" if new_active == 0 else "success",
        )
    except Exception as exc:
        if conn:
            conn.rollback()
        flash(f"Error updating patient archive status: {exc}", "danger")
    finally:
        if conn:
            conn.close()
    return redirect(url_for("catalog_patients", show_archived="1"))


@app.route("/catalog/insurance/create", methods=["POST"])
def create_insurance():
    patient_id = request.form.get("patient_id")
    provider = (request.form.get("insurance_provider") or "").strip()
    policy_num = (request.form.get("policy_number") or "").strip()
    status = (request.form.get("verification_status") or "Pending").strip()

    if not patient_id or not provider or not policy_num:
        flash("Patient, insurance provider, and policy number are required.", "warning")
        return redirect(url_for("catalog_patients"))

    conn = None
    try:
        conn = get_db_connection()
        new_id = execute_insert_get_id(conn, q.SQL_INSERT_INSURANCE, (int(patient_id), provider, policy_num, status))
        conn.commit()
        doc_store.log_audit_event(
            "INSURANCE_ADDED", "Front Desk Receptionist", "Patient_Insurance", new_id, "COMMITTED",
            {"patient_id": int(patient_id), "provider": provider, "status": status},
        )
        flash(f"Insurance policy {provider} ({policy_num}) added.", "success")
    except Exception as exc:
        if conn:
            conn.rollback()
        flash(f"Could not add insurance policy: {exc}", "danger")
    finally:
        if conn:
            conn.close()
    return redirect(url_for("catalog_patients"))


@app.route("/catalog/insurance/<int:policy_id>/verify", methods=["POST"])
def update_insurance_verification(policy_id: int):
    status = (request.form.get("verification_status") or "Pending").strip()
    conn = None
    try:
        conn = get_db_connection()
        execute_write(conn, q.SQL_UPDATE_INSURANCE_STATUS, (status, policy_id))
        conn.commit()
        flash(f"Policy #{policy_id} verification updated to '{status}'.", "success")
    except Exception as exc:
        if conn:
            conn.rollback()
        flash(f"Failed to update insurance verification: {exc}", "danger")
    finally:
        if conn:
            conn.close()
    return redirect(url_for("catalog_patients"))


# ==============================================================================
# 3. CORE OPERATIONAL WORKFLOWS (MULTI-TABLE TRANSACTIONS & RULES 1-5)
# ==============================================================================

@app.route("/workflows/schedule", methods=["GET", "POST"])
def workflow_schedule():
    """
    Workflow 1: Walk-In / Appointment Scheduling + Polyglot Triage Intake.
    Enforces Phase 1 Rule 1 (Staff Availability Constraint).
    """
    conn = None
    try:
        conn = get_db_connection()
        if request.method == "POST":
            patient_id = request.form.get("patient_id")
            doctor_id = request.form.get("doctor_id")
            appt_dt_raw = (request.form.get("appointment_datetime") or "").strip()
            reason = (request.form.get("reason_for_visit") or "").strip()

            # Polyglot Triage / Intake Packet fields
            visit_profile = (request.form.get("visit_profile") or "General / Urgent").strip()
            triage_priority = (request.form.get("triage_priority") or "Standard").strip()
            bp = (request.form.get("vital_bp") or "120/80").strip()
            hr = (request.form.get("vital_hr") or "78").strip()
            temp_f = (request.form.get("vital_temp") or "98.6").strip()
            spo2 = (request.form.get("vital_spo2") or "99").strip()
            allergies_raw = (request.form.get("allergies") or "NKDA").strip()
            extra_notes = (request.form.get("triage_extra") or "").strip()

            if not patient_id or not doctor_id or not appt_dt_raw or not reason:
                flash("Patient, Attending Doctor, Date/Time, and Reason for Visit are required.", "warning")
                return redirect(url_for("workflow_schedule"))

            appt_dt = appt_dt_raw.replace("T", " ")
            if len(appt_dt) == 16:
                appt_dt += ":00"

            try:
                # 1. Verify Patient is Active
                patient_row = query_one(conn, q.SQL_CHECK_PATIENT_ACTIVE, (int(patient_id),))
                if not patient_row or patient_row["Is_Active"] != 1:
                    conn.rollback()
                    flash("Transaction Rolled Back: Selected patient is missing or archived.", "danger")
                    return redirect(url_for("workflow_schedule"))

                # 2. Enforce Rule 1: Staff Availability Constraint
                doctor_row = query_one(conn, q.SQL_CHECK_DOCTOR_AVAILABILITY, (int(doctor_id),))
                if not doctor_row or doctor_row["Is_Active"] != 1:
                    conn.rollback()
                    flash("Transaction Rolled Back: Selected doctor is deactivated.", "danger")
                    return redirect(url_for("workflow_schedule"))

                if doctor_row["Operational_Status"] in ("Off-Duty", "On-Leave"):
                    conn.rollback()
                    doc_store.log_audit_event(
                        "RULE_VIOLATION_BLOCKED",
                        "Front Desk Receptionist",
                        "Appointment",
                        "NEW",
                        "ROLLED_BACK",
                        {
                            "rule": "Rule 1 - Staff Availability Constraint",
                            "doctor_id": int(doctor_id),
                            "doctor_name": doctor_row["Doctor_Name"],
                            "operational_status": doctor_row["Operational_Status"],
                        },
                    )
                    flash(
                        f"Rule 1 Violation (Transaction Rolled Back): Cannot assign appointment to {doctor_row['Doctor_Name']} "
                        f"because their operational status is currently '{doctor_row['Operational_Status']}'. "
                        "Select an 'Active' or 'On-Call' attending doctor.",
                        "danger",
                    )
                    return redirect(url_for("workflow_schedule"))

                # 3. Insert SQL Appointment
                new_appt_id = execute_insert_get_id(
                    conn,
                    q.SQL_INSERT_APPOINTMENT,
                    (int(patient_id), int(doctor_id), appt_dt, reason),
                )
                conn.commit()

                # 4. Polyglot Document Store: save schema-flexible intake packet
                intake_doc = {
                    "appointment_id": new_appt_id,
                    "patient_id": int(patient_id),
                    "visit_profile": visit_profile,
                    "triage_priority": triage_priority,
                    "vitals": {"bp": bp, "hr": hr, "temp_f": temp_f, "spo2": spo2},
                    "allergies": [a.strip() for a in allergies_raw.split(",") if a.strip()],
                    "profile_specific_notes": extra_notes,
                }
                doc_store.upsert_intake_doc(new_appt_id, intake_doc)

                # 5. Polyglot Key-Value Store: push to live digital waiting queue & invalidate KPI cache
                kv_store.push_to_waiting_queue({
                    "appointment_id": new_appt_id,
                    "patient_name": patient_row["Patient_Name"],
                    "doctor_name": doctor_row["Doctor_Name"],
                    "priority": triage_priority,
                    "checked_in_at": datetime.now().strftime("%I:%M %p"),
                    "room_status": "Waiting Room",
                })
                _invalidate_operational_caches()

                doc_store.log_audit_event(
                    "APPOINTMENT_SCHEDULED",
                    "Front Desk Receptionist",
                    "Appointment",
                    new_appt_id,
                    "COMMITTED",
                    {
                        "patient": patient_row["Patient_Name"],
                        "doctor": doctor_row["Doctor_Name"],
                        "visit_profile": visit_profile,
                    },
                )
                flash(
                    f"Appointment #{new_appt_id} committed for {patient_row['Patient_Name']} with "
                    f"{doctor_row['Doctor_Name']} (Polyglot intake doc & waiting queue updated).",
                    "success",
                )
                return redirect(url_for("workflow_schedule"))
            except Exception as exc:
                conn.rollback()
                flash(f"Scheduling transaction rolled back: {exc}", "danger")
                return redirect(url_for("workflow_schedule"))

        patients = query_all(conn, q.SQL_WORKFLOW_ACTIVE_PATIENTS)
        doctors = query_all(conn, q.SQL_WORKFLOW_DOCTORS_FOR_SCHEDULE)
        appointments = query_all(conn, q.SQL_RECENT_APPOINTMENTS_QUEUE)
        default_dt = datetime.now().strftime("%Y-%m-%dT%H:%M")

        return render_template(
            "workflow_schedule.html",
            patients=patients,
            doctors=doctors,
            appointments=appointments,
            default_dt=default_dt,
        )
    except Exception as exc:
        flash(f"Error loading Scheduling workflow: {exc}", "danger")
        return render_template("workflow_schedule.html", patients=[], doctors=[], appointments=[], default_dt="")
    finally:
        if conn:
            conn.close()


@app.route("/workflows/consultation/<int:appointment_id>", methods=["GET", "POST"])
def workflow_consultation(appointment_id: int):
    """
    Workflow 2: Clinical Consultation & Medical Record Finalization.
    Enforces Phase 1 Rule 3 (Medical Record Completion Constraint).
    """
    conn = None
    try:
        conn = get_db_connection()
        appt = query_one(conn, q.SQL_GET_APPOINTMENT_DETAIL, (appointment_id,))
        if not appt:
            flash(f"Appointment #{appointment_id} not found.", "warning")
            return redirect(url_for("workflow_schedule"))

        if request.method == "POST":
            notes = (request.form.get("doctor_notes") or "").strip() or None
            diagnosis = (request.form.get("diagnosis") or "").strip() or None
            treatment = (request.form.get("treatment_plan") or "").strip() or None
            record_status = (request.form.get("record_status") or "Draft").strip()
            appt_status = (request.form.get("appointment_status") or appt["Appointment_Status"]).strip()
            lab_orders = (request.form.get("lab_orders") or "").strip()
            prescriptions = (request.form.get("prescriptions") or "").strip()

            try:
                # Enforce Phase 1 Rule 3 explicitly + backed by SQL CHECK constraint
                if record_status == "Finalized" and (not notes or not diagnosis or not treatment):
                    conn.rollback()
                    doc_store.log_audit_event(
                        "RULE_VIOLATION_BLOCKED",
                        appt["Doctor_Name"],
                        "Appointment",
                        appointment_id,
                        "ROLLED_BACK",
                        {
                            "rule": "Rule 3 - Medical Record Completion Constraint",
                            "missing_fields": [
                                f for f, v in [("Doctor_Notes", notes), ("Diagnosis", diagnosis), ("Treatment_Plan", treatment)] if not v
                            ],
                        },
                    )
                    flash(
                        "Rule 3 Violation (Transaction Rolled Back): A medical record cannot be marked 'Finalized' "
                        "unless Doctor Notes, Diagnosis, and Treatment Plan are all entered.",
                        "danger",
                    )
                    return redirect(url_for("workflow_consultation", appointment_id=appointment_id))

                execute_write(
                    conn,
                    q.SQL_UPDATE_CLINICAL_RECORD,
                    (notes, diagnosis, treatment, record_status, appt_status, appointment_id),
                )
                conn.commit()

                # Merge optional clinical attachments into Polyglot Document Store
                existing_doc = doc_store.get_intake_by_appointment(appointment_id) or {
                    "appointment_id": appointment_id,
                    "patient_id": appt["Patient_ID"],
                    "visit_profile": "Clinical Encounter",
                }
                existing_doc["clinical_encounter_extras"] = {
                    "lab_orders": [x.strip() for x in lab_orders.split(",") if x.strip()],
                    "prescriptions": [x.strip() for x in prescriptions.split(",") if x.strip()],
                    "record_status": record_status,
                }
                doc_store.upsert_intake_doc(appointment_id, existing_doc)
                _invalidate_operational_caches()

                doc_store.log_audit_event(
                    "RECORD_FINALIZED" if record_status == "Finalized" else "CLINICAL_DRAFT_SAVED",
                    appt["Doctor_Name"],
                    "Appointment",
                    appointment_id,
                    "COMMITTED",
                    {"diagnosis": diagnosis, "record_status": record_status, "appointment_status": appt_status},
                )
                flash(
                    f"Clinical record for Appointment #{appointment_id} saved ({record_status}).",
                    "success",
                )
                return redirect(url_for("workflow_consultation", appointment_id=appointment_id))
            except Exception as exc:
                conn.rollback()
                flash(f"Clinical update rolled back (Constraint Violation): {exc}", "danger")
                return redirect(url_for("workflow_consultation", appointment_id=appointment_id))

        intake_doc = doc_store.get_intake_by_appointment(appointment_id)
        return render_template("workflow_consultation.html", appt=appt, intake_doc=intake_doc)
    except Exception as exc:
        flash(f"Error loading consultation: {exc}", "danger")
        return redirect(url_for("workflow_schedule"))
    finally:
        if conn:
            conn.close()


@app.route("/workflows/checkout", methods=["GET", "POST"])
@app.route("/workflows/checkout/<int:appointment_id>", methods=["GET", "POST"])
def workflow_checkout(appointment_id: int | None = None):
    """
    Workflow 3: Multi-Line Checkout & Atomic Billing Transaction.
    Enforces:
      - Rule 2 (Historical Pricing snapshot into Invoice_Line_Item.Historical_Price)
      - Rule 4 (Authoritative Total_Amount = SUM(Quantity * Historical_Price))
      - Rule 5 (Paid status requires Amount_Paid >= Total_Amount - Insurance_Adjustment)
    """
    conn = None
    try:
        conn = get_db_connection()

        if request.method == "POST":
            sel_appt_id = request.form.get("appointment_id")
            service_ids = request.form.getlist("service_id[]")
            quantities = request.form.getlist("quantity[]")
            ins_adj_raw = request.form.get("insurance_adjustment") or "0"
            paid_raw = request.form.get("amount_paid") or "0"
            inv_status = (request.form.get("invoice_status") or "Unpaid").strip()

            if not sel_appt_id:
                flash("Please select an unbilled appointment to check out.", "warning")
                return redirect(url_for("workflow_checkout"))

            try:
                ins_adj = round(float(ins_adj_raw), 2)
                amount_paid = round(float(paid_raw), 2)
            except ValueError:
                flash("Insurance Adjustment and Amount Paid must be valid currency numbers.", "warning")
                return redirect(url_for("workflow_checkout", appointment_id=int(sel_appt_id)))

            if ins_adj < 0 or amount_paid < 0:
                flash("Insurance Adjustment and Amount Paid cannot be negative.", "warning")
                return redirect(url_for("workflow_checkout", appointment_id=int(sel_appt_id)))

            # Aggregate quantities per unique Service_ID (composite PK: Invoice_ID, Service_ID)
            merged_items: dict[int, int] = {}
            for sid_str, qty_str in zip(service_ids, quantities):
                if not sid_str:
                    continue
                try:
                    sid = int(sid_str)
                    qty = int(qty_str or 1)
                except ValueError:
                    flash("Invalid service line item or quantity.", "warning")
                    return redirect(url_for("workflow_checkout", appointment_id=int(sel_appt_id)))
                if qty <= 0:
                    flash("Line item quantity must be strictly greater than 0.", "warning")
                    return redirect(url_for("workflow_checkout", appointment_id=int(sel_appt_id)))
                merged_items[sid] = merged_items.get(sid, 0) + qty

            if not merged_items:
                flash("At least one clinical service item is required to generate an invoice.", "warning")
                return redirect(url_for("workflow_checkout", appointment_id=int(sel_appt_id)))

            try:
                appt = query_one(conn, q.SQL_GET_APPOINTMENT_DETAIL, (int(sel_appt_id),))
                if not appt:
                    conn.rollback()
                    flash("Appointment not found.", "danger")
                    return redirect(url_for("workflow_checkout"))
                if appt["Appointment_Status"] == "Canceled":
                    conn.rollback()
                    flash("Cannot bill a Canceled appointment.", "danger")
                    return redirect(url_for("workflow_checkout"))
                if appt["Invoice_ID"] is not None:
                    conn.rollback()
                    flash(f"Appointment #{sel_appt_id} already has Invoice #{appt['Invoice_ID']}.", "warning")
                    return redirect(url_for("workflow_checkout"))

                # Rule 2 & Rule 4: Fetch authoritative Standard_Price and compute Total_Amount
                line_snapshots = []
                total_amount = 0.0
                for sid, qty in merged_items.items():
                    svc = query_one(conn, q.SQL_GET_SERVICE_PRICE, (sid,))
                    if not svc or svc["Is_Active"] != 1:
                        conn.rollback()
                        flash(f"Service ID #{sid} is unavailable or archived.", "danger")
                        return redirect(url_for("workflow_checkout", appointment_id=int(sel_appt_id)))
                    hist_price = round(float(svc["Standard_Price"]), 2)
                    total_amount += round(qty * hist_price, 2)
                    line_snapshots.append((sid, qty, hist_price, svc["Service_Name"]))

                total_amount = round(total_amount, 2)
                net_due = round(max(0.0, total_amount - ins_adj), 2)

                # Rule 5: Invoice Balance Validation Rule
                if inv_status == "Paid" and round(amount_paid, 2) < net_due:
                    conn.rollback()
                    doc_store.log_audit_event(
                        "RULE_VIOLATION_BLOCKED",
                        "Front Desk Receptionist",
                        "Invoice",
                        "NEW",
                        "ROLLED_BACK",
                        {
                            "rule": "Rule 5 - Invoice Balance Validation Rule",
                            "appointment_id": int(sel_appt_id),
                            "total_amount": total_amount,
                            "insurance_adjustment": ins_adj,
                            "amount_paid": amount_paid,
                            "required_payment": net_due,
                        },
                    )
                    flash(
                        f"Rule 5 Violation (Transaction Rolled Back): Cannot mark invoice as 'Paid'. "
                        f"Total (${total_amount:.2f}) - Insurance Adjustment (${ins_adj:.2f}) = ${net_due:.2f} due, "
                        f"but Amount Paid is only ${amount_paid:.2f}.",
                        "danger",
                    )
                    return redirect(url_for("workflow_checkout", appointment_id=int(sel_appt_id)))

                # Atomic Multi-Table Writes: Invoice + N Invoice_Line_Items + Appointment Status
                invoice_id = execute_insert_get_id(
                    conn,
                    q.SQL_INSERT_INVOICE,
                    (int(sel_appt_id), total_amount, ins_adj, amount_paid, inv_status),
                )
                for sid, qty, hist_price, _ in line_snapshots:
                    execute_write(conn, q.SQL_INSERT_INVOICE_LINE_ITEM, (invoice_id, sid, qty, hist_price))

                execute_write(conn, q.SQL_MARK_APPOINTMENT_COMPLETED, (int(sel_appt_id),))
                conn.commit()

                # Polyglot updates: remove from waiting queue, invalidate KPI cache, log audit event
                kv_store.remove_from_waiting_queue(int(sel_appt_id))
                _invalidate_operational_caches()
                doc_store.log_audit_event(
                    "ATOMIC_INVOICE_COMMIT",
                    "Front Desk Receptionist",
                    "Invoice",
                    invoice_id,
                    "COMMITTED",
                    {
                        "appointment_id": int(sel_appt_id),
                        "total_amount": total_amount,
                        "insurance_adjustment": ins_adj,
                        "amount_paid": amount_paid,
                        "invoice_status": inv_status,
                        "line_items": [
                            {"service": name, "qty": qty, "historical_price": hp}
                            for _, qty, hp, name in line_snapshots
                        ],
                    },
                )
                flash(
                    f"Atomic Checkout Committed! Invoice #{invoice_id} created for ${total_amount:.2f} "
                    f"({len(line_snapshots)} line item(s), Status: {inv_status}) and Appointment #{sel_appt_id} marked Completed.",
                    "success",
                )
                return redirect(url_for("views_operations"))
            except Exception as exc:
                conn.rollback()
                flash(f"Checkout transaction rolled back: {exc}", "danger")
                return redirect(url_for("workflow_checkout", appointment_id=int(sel_appt_id)))

        unbilled = query_all(conn, q.SQL_UNBILLED_APPOINTMENTS_FOR_CHECKOUT)
        services = query_all(conn, q.SQL_ACTIVE_SERVICES_FOR_CHECKOUT)
        return render_template(
            "workflow_checkout.html",
            unbilled=unbilled,
            services=services,
            selected_appointment_id=appointment_id,
        )
    except Exception as exc:
        flash(f"Error loading Checkout workflow: {exc}", "danger")
        return render_template("workflow_checkout.html", unbilled=[], services=[], selected_appointment_id=appointment_id)
    finally:
        if conn:
            conn.close()


@app.route("/workflows/invoice/<int:invoice_id>/pay", methods=["GET", "POST"])
def workflow_pay_invoice(invoice_id: int):
    """Settle an Unpaid or Insurance Pending invoice while enforcing Phase 1 Rule 5."""
    conn = None
    try:
        conn = get_db_connection()
        invoice = query_one(conn, q.SQL_GET_INVOICE_FOR_PAYMENT, (invoice_id,))
        if not invoice:
            flash(f"Invoice #{invoice_id} not found.", "warning")
            return redirect(url_for("views_operations"))

        if request.method == "POST":
            try:
                ins_adj = round(float(request.form.get("insurance_adjustment") or 0), 2)
                amount_paid = round(float(request.form.get("amount_paid") or 0), 2)
            except ValueError:
                flash("Invalid numeric payment amount.", "warning")
                return redirect(url_for("workflow_pay_invoice", invoice_id=invoice_id))

            inv_status = (request.form.get("invoice_status") or "Paid").strip()
            total = round(float(invoice["Total_Amount"]), 2)
            net_due = round(max(0.0, total - ins_adj), 2)

            if inv_status == "Paid" and amount_paid < net_due:
                conn.rollback()
                doc_store.log_audit_event(
                    "RULE_VIOLATION_BLOCKED",
                    "Billing Specialist",
                    "Invoice",
                    invoice_id,
                    "ROLLED_BACK",
                    {"rule": "Rule 5 - Invoice Balance Validation", "net_due": net_due, "amount_paid": amount_paid},
                )
                flash(
                    f"Rule 5 Violation (Rolled Back): Net balance due is ${net_due:.2f}, "
                    f"so Amount Paid (${amount_paid:.2f}) cannot mark this invoice 'Paid'.",
                    "danger",
                )
                return redirect(url_for("workflow_pay_invoice", invoice_id=invoice_id))

            try:
                execute_write(conn, q.SQL_UPDATE_INVOICE_PAYMENT, (ins_adj, amount_paid, inv_status, invoice_id))
                conn.commit()
                _invalidate_operational_caches()
                doc_store.log_audit_event(
                    "PAYMENT_SETTLED",
                    "Billing Specialist",
                    "Invoice",
                    invoice_id,
                    "COMMITTED",
                    {"insurance_adjustment": ins_adj, "amount_paid": amount_paid, "invoice_status": inv_status},
                )
                flash(f"Invoice #{invoice_id} updated (Status: {inv_status}, Paid: ${amount_paid:.2f}).", "success")
                return redirect(url_for("views_operations"))
            except Exception as exc:
                conn.rollback()
                flash(f"Payment update rolled back: {exc}", "danger")
                return redirect(url_for("workflow_pay_invoice", invoice_id=invoice_id))

        return render_template("workflow_pay_invoice.html", invoice=invoice)
    except Exception as exc:
        flash(f"Payment error: {exc}", "danger")
        return redirect(url_for("views_operations"))
    finally:
        if conn:
            conn.close()


# ==============================================================================
# 4. MULTI-TABLE OPERATIONAL VIEWS (INNER JOIN & LEFT OUTER JOIN)
# ==============================================================================

@app.route("/views/operations")
def views_operations():
    """Active Operations Manifest (4-table INNER JOIN) + Itemized Service Ledger (6-table INNER JOIN)."""
    status_filter = (request.args.get("status") or "ALL").strip()
    search_term = (request.args.get("q") or "").strip()
    like_term = f"%{search_term}%"

    conn = None
    try:
        conn = get_db_connection()
        manifest = query_all(
            conn,
            q.SQL_OPERATIONS_MANIFEST,
            (status_filter, status_filter, search_term, like_term, like_term, like_term, like_term),
        )
        line_items = query_all(conn, q.SQL_ITEMIZED_LINE_ITEMS_JOIN)
        return render_template(
            "views_operations.html",
            manifest=manifest,
            line_items=line_items,
            status_filter=status_filter,
            search_term=search_term,
        )
    except Exception as exc:
        flash(f"Failed to load Active Operations Manifest: {exc}", "danger")
        return render_template("views_operations.html", manifest=[], line_items=[], status_filter=status_filter, search_term=search_term)
    finally:
        if conn:
            conn.close()


@app.route("/views/audit")
def views_audit():
    """Exception & Utilization Audit View powered by LEFT OUTER JOIN queries."""
    conn = None
    try:
        conn = get_db_connection()
        idle_doctors = query_all(conn, q.SQL_AUDIT_IDLE_DOCTORS)
        unused_services = query_all(conn, q.SQL_AUDIT_UNUSED_SERVICES)
        patients_no_visits = query_all(conn, q.SQL_AUDIT_PATIENTS_NO_VISITS)
        unbilled_appointments = query_all(conn, q.SQL_AUDIT_UNBILLED_APPOINTMENTS)
        self_pay_patients = query_all(conn, q.SQL_AUDIT_SELF_PAY_PATIENTS)
        return render_template(
            "views_audit.html",
            idle_doctors=idle_doctors,
            unused_services=unused_services,
            patients_no_visits=patients_no_visits,
            unbilled_appointments=unbilled_appointments,
            self_pay_patients=self_pay_patients,
        )
    except Exception as exc:
        flash(f"Failed to load Utilization Audit: {exc}", "danger")
        return render_template(
            "views_audit.html",
            idle_doctors=[],
            unused_services=[],
            patients_no_visits=[],
            unbilled_appointments=[],
            self_pay_patients=[],
        )
    finally:
        if conn:
            conn.close()


# ==============================================================================
# 5. EXECUTIVE ANALYTICS & AI ASSISTANT (GROUP BY / HAVING + NL-TO-SQL)
# ==============================================================================

@app.route("/analytics", methods=["GET", "POST"])
def analytics():
    try:
        min_visits = int(request.values.get("min_visits", 0))
        min_units = int(request.values.get("min_units", 0))
        min_balance = float(request.values.get("min_balance", 0))
    except ValueError:
        min_visits, min_units, min_balance = 0, 0, 0.0

    nl_question = (request.form.get("nl_question") or "").strip()
    nl_result = None
    ai_brief = None

    conn = None
    try:
        conn = get_db_connection()
        kpis, _ = _get_cached_kpis(conn)
        doctor_kpis = query_all(conn, q.SQL_ANALYTICS_BY_DOCTOR, (min_visits,))
        service_kpis = query_all(conn, q.SQL_ANALYTICS_BY_SERVICE, (min_units,))
        payer_kpis = query_all(conn, q.SQL_ANALYTICS_BY_PAYER)
        outstanding = query_all(conn, q.SQL_ANALYTICS_OUTSTANDING_ACCOUNTS, (min_balance,))

        if request.method == "POST":
            action = request.form.get("action")
            if action == "nl_sql" and nl_question:
                nl_result = nl_to_sql_and_execute(conn, nl_question)
            elif action == "ai_brief":
                idle_docs = query_all(conn, q.SQL_AUDIT_IDLE_DOCTORS)
                unused_svcs = query_all(conn, q.SQL_AUDIT_UNUSED_SERVICES)
                unbilled = query_all(conn, q.SQL_AUDIT_UNBILLED_APPOINTMENTS)
                ai_brief = generate_executive_brief(
                    kpis=kpis,
                    idle_doctors=idle_docs,
                    unused_services=unused_svcs,
                    unbilled_visits=unbilled,
                    outstanding_accounts=outstanding,
                    polyglot_counts=doc_store.counts(),
                )

        return render_template(
            "analytics.html",
            kpis=kpis,
            doctor_kpis=doctor_kpis,
            service_kpis=service_kpis,
            payer_kpis=payer_kpis,
            outstanding=outstanding,
            min_visits=min_visits,
            min_units=min_units,
            min_balance=min_balance,
            nl_question=nl_question,
            nl_result=nl_result,
            ai_brief=ai_brief,
        )
    except Exception as exc:
        flash(f"Analytics query error: {exc}", "danger")
        return render_template(
            "analytics.html",
            kpis={},
            doctor_kpis=[],
            service_kpis=[],
            payer_kpis=[],
            outstanding=[],
            min_visits=0,
            min_units=0,
            min_balance=0,
            nl_question=nl_question,
            nl_result=None,
            ai_brief=None,
        )
    finally:
        if conn:
            conn.close()


# ==============================================================================
# 6. POLYGLOT PERSISTENCE INSPECTOR (EXTRA CREDIT - WEEK 13-2)
# ==============================================================================

@app.route("/polyglot", methods=["GET", "POST"])
def polyglot_inspector():
    if request.method == "POST":
        action = request.form.get("action")
        if action == "invalidate_cache":
            _invalidate_operational_caches()
            flash("Cleared KPI & Doctor Availability caches in Key-Value Store. Next Dashboard read will repopulate from SQL.", "info")
        elif action == "warm_cache":
            conn = None
            try:
                conn = get_db_connection()
                _get_cached_kpis(conn)
                flash("Warmed 'kpi:dashboard_summary' in Key-Value Store (TTL: 60s).", "success")
            finally:
                if conn:
                    conn.close()
        return redirect(url_for("polyglot_inspector"))

    intake_docs = doc_store.get_collection("clinical_intake_docs", limit=30)
    audit_events = doc_store.get_collection("audit_event_stream", limit=30)
    kv_snapshot = kv_store.inspect_all()

    return render_template(
        "polyglot.html",
        intake_docs=intake_docs,
        audit_events=audit_events,
        kv_snapshot=kv_snapshot,
    )


@app.route("/admin/reset-demo", methods=["POST"])
def admin_reset_demo():
    """Resets local SQLite demo database to clean Phase 1 seed state."""
    if get_db_backend() != "sqlite":
        flash("Database reset is disabled when connected to Azure SQL.", "warning")
        return redirect(url_for("dashboard"))
    try:
        init_sqlite_db(force_reset=True)
        _invalidate_operational_caches()
        doc_store.log_audit_event(
            "DEMO_DB_RESET", "System Admin", "SQLite", "xyz_urgent_care.db", "COMMITTED",
            {"note": "Re-initialized 3NF tables and seed rows."},
        )
        flash("Local SQLite 3NF database re-initialized from schema_and_seed_sqlite.sql.", "success")
    except Exception as exc:
        flash(f"Reset failed: {exc}", "danger")
    return redirect(url_for("dashboard"))


if __name__ == "__main__":
    app.run(
        host="127.0.0.1",
        port=int(os.getenv("PORT", "5000")),
        debug=os.getenv("FLASK_DEBUG", "true").lower() == "true",
        use_reloader=os.getenv("FLASK_RELOADER", "false").lower() == "true",
    )
