"""
Centralized Parameterized SQL Query Repository for XYZ Urgent Care LOB App.

All queries use '?' placeholders for 100% SQL injection protection and ANSI SQL
syntax compatible with both Microsoft Azure SQL Database (T-SQL) and SQLite 3.
"""

# ==============================================================================
# 1. EXECUTIVE KPI SUMMARY & ANALYTICS (GROUP BY, HAVING, AGGREGATES)
# ==============================================================================

SQL_KPI_SUMMARY = """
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
"""

SQL_ANALYTICS_BY_DOCTOR = """
SELECT
    d.Doctor_ID,
    CONCAT('Dr. ', d.First_Name, ' ', d.Last_Name) AS Doctor_Name,
    d.Specialty,
    d.Operational_Status,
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
"""

SQL_ANALYTICS_BY_SERVICE = """
SELECT
    s.Service_ID,
    s.Service_Name,
    s.Standard_Price,
    COUNT(ili.Invoice_ID) AS Invoice_Appearances,
    COALESCE(SUM(ili.Quantity), 0) AS Total_Units_Billed,
    COALESCE(ROUND(AVG(ili.Historical_Price), 2), s.Standard_Price) AS Avg_Historical_Price,
    COALESCE(SUM(ili.Quantity * ili.Historical_Price), 0.00) AS Historical_Revenue
FROM Service_Item s
LEFT OUTER JOIN Invoice_Line_Item ili ON s.Service_ID = ili.Service_ID
WHERE s.Is_Active = 1
GROUP BY s.Service_ID, s.Service_Name, s.Standard_Price
HAVING COALESCE(SUM(ili.Quantity), 0) >= ?
ORDER BY Historical_Revenue DESC, Total_Units_Billed DESC;
"""

SQL_ANALYTICS_BY_PAYER = """
SELECT
    COALESCE(pi.Insurance_Provider, 'Self-Pay (Uninsured)') AS Payer_Name,
    COALESCE(pi.Verification_Status, 'Self-Pay') AS Verification_Status,
    COUNT(DISTINCT p.Patient_ID) AS Patient_Count,
    COUNT(DISTINCT i.Invoice_ID) AS Billed_Invoices,
    COALESCE(SUM(i.Total_Amount), 0.00) AS Gross_Billed,
    COALESCE(SUM(i.Insurance_Adjustment), 0.00) AS Total_Insurance_Adjustment,
    COALESCE(SUM(i.Amount_Paid), 0.00) AS Patient_Collected
FROM Patient p
LEFT OUTER JOIN Patient_Insurance pi ON p.Patient_ID = pi.Patient_ID
LEFT OUTER JOIN Appointment a ON p.Patient_ID = a.Patient_ID
LEFT OUTER JOIN Invoice i ON a.Appointment_ID = i.Appointment_ID
WHERE p.Is_Active = 1
GROUP BY COALESCE(pi.Insurance_Provider, 'Self-Pay (Uninsured)'), COALESCE(pi.Verification_Status, 'Self-Pay')
HAVING COUNT(DISTINCT p.Patient_ID) >= 1
ORDER BY Gross_Billed DESC, Patient_Count DESC;
"""

SQL_ANALYTICS_OUTSTANDING_ACCOUNTS = """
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
"""


# ==============================================================================
# 2. MULTI-TABLE OPERATIONAL VIEWS (INNER JOIN & LEFT OUTER JOIN)
# ==============================================================================

SQL_OPERATIONS_MANIFEST = """
SELECT
    a.Appointment_ID,
    a.Appointment_DateTime,
    a.Reason_For_Visit,
    a.Status AS Appointment_Status,
    a.Diagnosis,
    a.Record_Status,
    p.Patient_ID,
    CONCAT(p.First_Name, ' ', p.Last_Name) AS Patient_Name,
    p.Phone AS Patient_Phone,
    d.Doctor_ID,
    CONCAT('Dr. ', d.First_Name, ' ', d.Last_Name) AS Doctor_Name,
    d.Specialty,
    i.Invoice_ID,
    i.Total_Amount,
    i.Insurance_Adjustment,
    i.Amount_Paid,
    (i.Total_Amount - i.Insurance_Adjustment - i.Amount_Paid) AS Balance_Due,
    i.Invoice_Status
FROM Appointment a
INNER JOIN Patient p ON a.Patient_ID = p.Patient_ID
INNER JOIN Doctor d  ON a.Doctor_ID = d.Doctor_ID
INNER JOIN Invoice i ON a.Appointment_ID = i.Appointment_ID
WHERE (? = 'ALL' OR i.Invoice_Status = ?)
  AND (? = '' OR p.First_Name LIKE ? OR p.Last_Name LIKE ? OR d.Last_Name LIKE ? OR a.Reason_For_Visit LIKE ?)
ORDER BY a.Appointment_DateTime DESC;
"""

SQL_ITEMIZED_LINE_ITEMS_JOIN = """
SELECT
    i.Invoice_ID,
    i.Billed_Date,
    i.Invoice_Status,
    CONCAT(p.First_Name, ' ', p.Last_Name) AS Patient_Name,
    CONCAT('Dr. ', d.First_Name, ' ', d.Last_Name) AS Doctor_Name,
    s.Service_Name,
    ili.Quantity,
    ili.Historical_Price,
    s.Standard_Price AS Current_Catalog_Price,
    (ili.Quantity * ili.Historical_Price) AS Line_Subtotal,
    (s.Standard_Price - ili.Historical_Price) AS Price_Variance
FROM Invoice_Line_Item ili
INNER JOIN Invoice i      ON ili.Invoice_ID = i.Invoice_ID
INNER JOIN Appointment a  ON i.Appointment_ID = a.Appointment_ID
INNER JOIN Patient p      ON a.Patient_ID = p.Patient_ID
INNER JOIN Doctor d       ON a.Doctor_ID = d.Doctor_ID
INNER JOIN Service_Item s ON ili.Service_ID = s.Service_ID
ORDER BY i.Invoice_ID DESC, s.Service_Name ASC;
"""

# --- LEFT OUTER JOIN Utilization & Exception Audits ---

SQL_AUDIT_IDLE_DOCTORS = """
SELECT
    d.Doctor_ID,
    CONCAT('Dr. ', d.First_Name, ' ', d.Last_Name) AS Doctor_Name,
    d.Specialty,
    d.Operational_Status,
    d.Is_Active
FROM Doctor d
LEFT OUTER JOIN Appointment a ON d.Doctor_ID = a.Doctor_ID
WHERE a.Appointment_ID IS NULL
ORDER BY d.Is_Active DESC, d.Last_Name ASC;
"""

SQL_AUDIT_UNUSED_SERVICES = """
SELECT
    s.Service_ID,
    s.Service_Name,
    s.Standard_Price,
    s.Is_Active
FROM Service_Item s
LEFT OUTER JOIN Invoice_Line_Item ili ON s.Service_ID = ili.Service_ID
WHERE ili.Service_ID IS NULL
ORDER BY s.Is_Active DESC, s.Service_Name ASC;
"""

SQL_AUDIT_PATIENTS_NO_VISITS = """
SELECT
    p.Patient_ID,
    CONCAT(p.First_Name, ' ', p.Last_Name) AS Patient_Name,
    p.Phone,
    p.Email,
    p.Signed_Consent_Form_Status,
    p.Is_Active
FROM Patient p
LEFT OUTER JOIN Appointment a ON p.Patient_ID = a.Patient_ID
WHERE a.Appointment_ID IS NULL
ORDER BY p.Is_Active DESC, p.Last_Name ASC;
"""

SQL_AUDIT_UNBILLED_APPOINTMENTS = """
SELECT
    a.Appointment_ID,
    a.Appointment_DateTime,
    a.Reason_For_Visit,
    a.Status AS Appointment_Status,
    a.Record_Status,
    CONCAT(p.First_Name, ' ', p.Last_Name) AS Patient_Name,
    CONCAT('Dr. ', d.First_Name, ' ', d.Last_Name) AS Doctor_Name
FROM Appointment a
INNER JOIN Patient p ON a.Patient_ID = p.Patient_ID
INNER JOIN Doctor d  ON a.Doctor_ID = d.Doctor_ID
LEFT OUTER JOIN Invoice i ON a.Appointment_ID = i.Appointment_ID
WHERE i.Invoice_ID IS NULL
  AND a.Status <> 'Canceled'
ORDER BY a.Appointment_DateTime DESC;
"""

SQL_AUDIT_SELF_PAY_PATIENTS = """
SELECT
    p.Patient_ID,
    CONCAT(p.First_Name, ' ', p.Last_Name) AS Patient_Name,
    p.Phone,
    p.City,
    p.State,
    p.Signed_Consent_Form_Status,
    p.Is_Active
FROM Patient p
LEFT OUTER JOIN Patient_Insurance pi ON p.Patient_ID = pi.Patient_ID
WHERE pi.Policy_ID IS NULL
ORDER BY p.Is_Active DESC, p.Last_Name ASC;
"""


# ==============================================================================
# 3. MASTER CATALOG MANAGEMENT QUERIES (CRUD + SOFT DELETE)
# ==============================================================================

SQL_LIST_DOCTORS = """
SELECT
    d.Doctor_ID,
    d.First_Name,
    d.Last_Name,
    d.Specialty,
    d.Operational_Status,
    d.Is_Active,
    COUNT(a.Appointment_ID) AS Assigned_Appointments
FROM Doctor d
LEFT OUTER JOIN Appointment a ON d.Doctor_ID = a.Doctor_ID
WHERE (? = 1 OR d.Is_Active = 1)
GROUP BY d.Doctor_ID, d.First_Name, d.Last_Name, d.Specialty, d.Operational_Status, d.Is_Active
ORDER BY d.Is_Active DESC, d.Last_Name ASC, d.First_Name ASC;
"""

SQL_INSERT_DOCTOR = """
INSERT INTO Doctor (First_Name, Last_Name, Specialty, Operational_Status, Is_Active)
VALUES (?, ?, ?, ?, 1);
"""

SQL_UPDATE_DOCTOR = """
UPDATE Doctor
SET First_Name = ?, Last_Name = ?, Specialty = ?, Operational_Status = ?
WHERE Doctor_ID = ?;
"""

SQL_TOGGLE_DOCTOR_ACTIVE = """
UPDATE Doctor
SET Is_Active = ?
WHERE Doctor_ID = ?;
"""

SQL_TEST_DELETE_DOCTOR = """
DELETE FROM Doctor WHERE Doctor_ID = ?;
"""

SQL_LIST_SERVICES = """
SELECT
    s.Service_ID,
    s.Service_Name,
    s.Standard_Price,
    s.Is_Active,
    COUNT(ili.Invoice_ID) AS Times_Billed
FROM Service_Item s
LEFT OUTER JOIN Invoice_Line_Item ili ON s.Service_ID = ili.Service_ID
WHERE (? = 1 OR s.Is_Active = 1)
GROUP BY s.Service_ID, s.Service_Name, s.Standard_Price, s.Is_Active
ORDER BY s.Is_Active DESC, s.Service_Name ASC;
"""

SQL_INSERT_SERVICE = """
INSERT INTO Service_Item (Service_Name, Standard_Price, Is_Active)
VALUES (?, ?, 1);
"""

SQL_UPDATE_SERVICE = """
UPDATE Service_Item
SET Service_Name = ?, Standard_Price = ?
WHERE Service_ID = ?;
"""

SQL_TOGGLE_SERVICE_ACTIVE = """
UPDATE Service_Item
SET Is_Active = ?
WHERE Service_ID = ?;
"""

SQL_LIST_PATIENTS = """
SELECT
    p.Patient_ID,
    p.First_Name,
    p.Last_Name,
    p.Street_Address,
    p.City,
    p.State,
    p.Zip_Code,
    p.DOB,
    p.Phone,
    p.Email,
    p.Signed_Consent_Form_Status,
    p.Is_Active,
    COUNT(DISTINCT pi.Policy_ID) AS Policy_Count,
    COUNT(DISTINCT a.Appointment_ID) AS Visit_Count
FROM Patient p
LEFT OUTER JOIN Patient_Insurance pi ON p.Patient_ID = pi.Patient_ID
LEFT OUTER JOIN Appointment a ON p.Patient_ID = a.Patient_ID
WHERE (? = 1 OR p.Is_Active = 1)
GROUP BY
    p.Patient_ID, p.First_Name, p.Last_Name, p.Street_Address, p.City, p.State,
    p.Zip_Code, p.DOB, p.Phone, p.Email, p.Signed_Consent_Form_Status, p.Is_Active
ORDER BY p.Is_Active DESC, p.Last_Name ASC, p.First_Name ASC;
"""

SQL_LIST_ALL_INSURANCE_POLICIES = """
SELECT
    pi.Policy_ID,
    pi.Patient_ID,
    CONCAT(p.First_Name, ' ', p.Last_Name) AS Patient_Name,
    pi.Insurance_Provider,
    pi.Policy_Number,
    pi.Verification_Status
FROM Patient_Insurance pi
INNER JOIN Patient p ON pi.Patient_ID = p.Patient_ID
ORDER BY pi.Policy_ID DESC;
"""

SQL_INSERT_PATIENT = """
INSERT INTO Patient (
    First_Name, Last_Name, Street_Address, City, State, Zip_Code,
    DOB, Phone, Email, Signed_Consent_Form_Status, Is_Active
)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1);
"""

SQL_UPDATE_PATIENT = """
UPDATE Patient
SET First_Name = ?, Last_Name = ?, Street_Address = ?, City = ?, State = ?,
    Zip_Code = ?, Phone = ?, Email = ?, Signed_Consent_Form_Status = ?
WHERE Patient_ID = ?;
"""

SQL_TOGGLE_PATIENT_ACTIVE = """
UPDATE Patient
SET Is_Active = ?
WHERE Patient_ID = ?;
"""

SQL_INSERT_INSURANCE = """
INSERT INTO Patient_Insurance (Patient_ID, Insurance_Provider, Policy_Number, Verification_Status)
VALUES (?, ?, ?, ?);
"""

SQL_UPDATE_INSURANCE_STATUS = """
UPDATE Patient_Insurance
SET Verification_Status = ?
WHERE Policy_ID = ?;
"""


# ==============================================================================
# 4. CORE OPERATIONAL WORKFLOW QUERIES (ATOMIC TRANSACTIONS)
# ==============================================================================

SQL_WORKFLOW_ACTIVE_PATIENTS = """
SELECT
    p.Patient_ID,
    CONCAT(p.First_Name, ' ', p.Last_Name) AS Patient_Name,
    p.DOB,
    p.Phone,
    p.Signed_Consent_Form_Status,
    SUM(CASE WHEN pi.Verification_Status = 'Verified' THEN 1 ELSE 0 END) AS Verified_Policies
FROM Patient p
LEFT OUTER JOIN Patient_Insurance pi ON p.Patient_ID = pi.Patient_ID
WHERE p.Is_Active = 1
GROUP BY p.Patient_ID, p.First_Name, p.Last_Name, p.DOB, p.Phone, p.Signed_Consent_Form_Status
ORDER BY p.Last_Name ASC, p.First_Name ASC;
"""

SQL_WORKFLOW_DOCTORS_FOR_SCHEDULE = """
SELECT
    Doctor_ID,
    CONCAT('Dr. ', First_Name, ' ', Last_Name) AS Doctor_Name,
    Specialty,
    Operational_Status,
    Is_Active
FROM Doctor
WHERE Is_Active = 1
ORDER BY
    CASE WHEN Operational_Status IN ('Active', 'On-Call') THEN 0 ELSE 1 END,
    Last_Name ASC;
"""

SQL_CHECK_PATIENT_ACTIVE = """
SELECT Patient_ID, CONCAT(First_Name, ' ', Last_Name) AS Patient_Name, Is_Active, Signed_Consent_Form_Status
FROM Patient
WHERE Patient_ID = ?;
"""

SQL_CHECK_DOCTOR_AVAILABILITY = """
SELECT Doctor_ID, CONCAT('Dr. ', First_Name, ' ', Last_Name) AS Doctor_Name, Operational_Status, Is_Active
FROM Doctor
WHERE Doctor_ID = ?;
"""

SQL_INSERT_APPOINTMENT = """
INSERT INTO Appointment (
    Patient_ID, Doctor_ID, Appointment_DateTime, Reason_For_Visit, Status, Record_Status
)
VALUES (?, ?, ?, ?, 'Scheduled', 'Draft');
"""

SQL_RECENT_APPOINTMENTS_QUEUE = """
SELECT
    a.Appointment_ID,
    a.Appointment_DateTime,
    a.Reason_For_Visit,
    a.Status AS Appointment_Status,
    a.Record_Status,
    CONCAT(p.First_Name, ' ', p.Last_Name) AS Patient_Name,
    CONCAT('Dr. ', d.First_Name, ' ', d.Last_Name) AS Doctor_Name,
    d.Specialty,
    i.Invoice_ID
FROM Appointment a
INNER JOIN Patient p ON a.Patient_ID = p.Patient_ID
INNER JOIN Doctor d  ON a.Doctor_ID = d.Doctor_ID
LEFT OUTER JOIN Invoice i ON a.Appointment_ID = i.Appointment_ID
ORDER BY a.Appointment_DateTime DESC;
"""

SQL_GET_APPOINTMENT_DETAIL = """
SELECT
    a.Appointment_ID,
    a.Patient_ID,
    a.Doctor_ID,
    a.Appointment_DateTime,
    a.Reason_For_Visit,
    a.Status AS Appointment_Status,
    a.Doctor_Notes,
    a.Diagnosis,
    a.Treatment_Plan,
    a.Record_Status,
    CONCAT(p.First_Name, ' ', p.Last_Name) AS Patient_Name,
    p.DOB,
    p.Phone,
    p.Signed_Consent_Form_Status,
    CONCAT('Dr. ', d.First_Name, ' ', d.Last_Name) AS Doctor_Name,
    d.Specialty,
    d.Operational_Status AS Doctor_Status,
    i.Invoice_ID
FROM Appointment a
INNER JOIN Patient p ON a.Patient_ID = p.Patient_ID
INNER JOIN Doctor d  ON a.Doctor_ID = d.Doctor_ID
LEFT OUTER JOIN Invoice i ON a.Appointment_ID = i.Appointment_ID
WHERE a.Appointment_ID = ?;
"""

SQL_UPDATE_CLINICAL_RECORD = """
UPDATE Appointment
SET Doctor_Notes = ?, Diagnosis = ?, Treatment_Plan = ?, Record_Status = ?, Status = ?
WHERE Appointment_ID = ?;
"""

SQL_UNBILLED_APPOINTMENTS_FOR_CHECKOUT = """
SELECT
    a.Appointment_ID,
    a.Appointment_DateTime,
    a.Reason_For_Visit,
    a.Status AS Appointment_Status,
    a.Record_Status,
    p.Patient_ID,
    CONCAT(p.First_Name, ' ', p.Last_Name) AS Patient_Name,
    CONCAT('Dr. ', d.First_Name, ' ', d.Last_Name) AS Doctor_Name,
    SUM(CASE WHEN pi.Verification_Status = 'Verified' THEN 1 ELSE 0 END) AS Verified_Insurance_Count
FROM Appointment a
INNER JOIN Patient p ON a.Patient_ID = p.Patient_ID
INNER JOIN Doctor d  ON a.Doctor_ID = d.Doctor_ID
LEFT OUTER JOIN Invoice i ON a.Appointment_ID = i.Appointment_ID
LEFT OUTER JOIN Patient_Insurance pi ON p.Patient_ID = pi.Patient_ID
WHERE i.Invoice_ID IS NULL
  AND a.Status <> 'Canceled'
GROUP BY
    a.Appointment_ID, a.Appointment_DateTime, a.Reason_For_Visit, a.Status,
    a.Record_Status, p.Patient_ID, p.First_Name, p.Last_Name, d.First_Name, d.Last_Name
ORDER BY a.Appointment_DateTime DESC;
"""

SQL_ACTIVE_SERVICES_FOR_CHECKOUT = """
SELECT Service_ID, Service_Name, Standard_Price
FROM Service_Item
WHERE Is_Active = 1
ORDER BY Service_Name ASC;
"""

SQL_GET_SERVICE_PRICE = """
SELECT Service_ID, Service_Name, Standard_Price, Is_Active
FROM Service_Item
WHERE Service_ID = ?;
"""

SQL_INSERT_INVOICE = """
INSERT INTO Invoice (
    Appointment_ID, Total_Amount, Insurance_Adjustment, Amount_Paid, Invoice_Status
)
VALUES (?, ?, ?, ?, ?);
"""

SQL_INSERT_INVOICE_LINE_ITEM = """
INSERT INTO Invoice_Line_Item (Invoice_ID, Service_ID, Quantity, Historical_Price)
VALUES (?, ?, ?, ?);
"""

SQL_MARK_APPOINTMENT_COMPLETED = """
UPDATE Appointment
SET Status = 'Completed'
WHERE Appointment_ID = ?;
"""

SQL_GET_INVOICE_FOR_PAYMENT = """
SELECT
    i.Invoice_ID,
    i.Appointment_ID,
    i.Billed_Date,
    i.Total_Amount,
    i.Insurance_Adjustment,
    i.Amount_Paid,
    i.Invoice_Status,
    CONCAT(p.First_Name, ' ', p.Last_Name) AS Patient_Name,
    a.Reason_For_Visit
FROM Invoice i
INNER JOIN Appointment a ON i.Appointment_ID = a.Appointment_ID
INNER JOIN Patient p ON a.Patient_ID = p.Patient_ID
WHERE i.Invoice_ID = ?;
"""

SQL_UPDATE_INVOICE_PAYMENT = """
UPDATE Invoice
SET Insurance_Adjustment = ?, Amount_Paid = ?, Invoice_Status = ?
WHERE Invoice_ID = ?;
"""
