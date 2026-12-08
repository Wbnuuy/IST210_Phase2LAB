-- ============================================================================
-- XYZ Urgent Care - Enterprise Line-of-Business (LOB) Database Schema & Seed
-- Target Dialect: SQLite 3 (Local Zero-Config Demo Mirror of Phase 1 3NF)
-- ============================================================================

PRAGMA foreign_keys = OFF;

DROP VIEW IF EXISTS vw_DoctorKPIs;
DROP VIEW IF EXISTS vw_UnusedServicesAudit;
DROP VIEW IF EXISTS vw_IdleDoctorsAudit;
DROP VIEW IF EXISTS vw_ActiveOperationsManifest;

DROP TABLE IF EXISTS Invoice_Line_Item;
DROP TABLE IF EXISTS Invoice;
DROP TABLE IF EXISTS Service_Item;
DROP TABLE IF EXISTS Appointment;
DROP TABLE IF EXISTS Doctor;
DROP TABLE IF EXISTS Patient_Insurance;
DROP TABLE IF EXISTS Patient;

PRAGMA foreign_keys = ON;

-- ============================================================================
-- 1. MASTER TABLES (with Enterprise Soft-Delete Is_Active flag)
-- ============================================================================

CREATE TABLE Patient (
    Patient_ID                  INTEGER PRIMARY KEY AUTOINCREMENT,
    First_Name                  VARCHAR(50)  NOT NULL,
    Last_Name                   VARCHAR(50)  NOT NULL,
    Street_Address              VARCHAR(100) NOT NULL,
    City                        VARCHAR(50)  NOT NULL,
    State                       CHAR(2)      NOT NULL,
    Zip_Code                    VARCHAR(10)  NOT NULL,
    DOB                         DATE         NOT NULL,
    Phone                       VARCHAR(15)  NOT NULL,
    Email                       VARCHAR(100) NULL,
    Signed_Consent_Form_Status  VARCHAR(20)  NOT NULL DEFAULT 'Pending' CHECK (Signed_Consent_Form_Status IN ('Active', 'Pending')),
    Is_Active                   INTEGER      NOT NULL DEFAULT 1 CHECK (Is_Active IN (0, 1))
);

CREATE TABLE Patient_Insurance (
    Policy_ID           INTEGER PRIMARY KEY AUTOINCREMENT,
    Patient_ID          INTEGER      NOT NULL,
    Insurance_Provider  VARCHAR(100) NOT NULL,
    Policy_Number       VARCHAR(50)  NOT NULL,
    Verification_Status VARCHAR(20)  NOT NULL DEFAULT 'Pending' CHECK (Verification_Status IN ('Pending', 'Verified', 'Failed')),
    FOREIGN KEY (Patient_ID) REFERENCES Patient(Patient_ID) ON DELETE RESTRICT,
    UNIQUE (Insurance_Provider, Policy_Number)
);

CREATE TABLE Doctor (
    Doctor_ID          INTEGER PRIMARY KEY AUTOINCREMENT,
    First_Name         VARCHAR(50) NOT NULL,
    Last_Name          VARCHAR(50) NOT NULL,
    Specialty          VARCHAR(50) NOT NULL,
    Operational_Status VARCHAR(20) NOT NULL DEFAULT 'Active' CHECK (Operational_Status IN ('Active', 'On-Call', 'Off-Duty', 'On-Leave')),
    Is_Active          INTEGER     NOT NULL DEFAULT 1 CHECK (Is_Active IN (0, 1))
);

CREATE TABLE Service_Item (
    Service_ID     INTEGER PRIMARY KEY AUTOINCREMENT,
    Service_Name   VARCHAR(100)   NOT NULL UNIQUE,
    Standard_Price DECIMAL(10,2)  NOT NULL CHECK (Standard_Price >= 0),
    Is_Active      INTEGER        NOT NULL DEFAULT 1 CHECK (Is_Active IN (0, 1))
);

-- ============================================================================
-- 2. TRANSACTIONAL / OPERATIONAL TABLES
-- ============================================================================

CREATE TABLE Appointment (
    Appointment_ID       INTEGER PRIMARY KEY AUTOINCREMENT,
    Patient_ID           INTEGER       NOT NULL,
    Doctor_ID            INTEGER       NOT NULL,
    Appointment_DateTime DATETIME      NOT NULL,
    Reason_For_Visit     VARCHAR(255)  NOT NULL,
    Status               VARCHAR(20)   NOT NULL DEFAULT 'Scheduled' CHECK (Status IN ('Scheduled', 'Completed', 'Canceled')),
    Doctor_Notes         VARCHAR(2000) NULL,
    Diagnosis            VARCHAR(255)  NULL,
    Treatment_Plan       VARCHAR(1000) NULL,
    Record_Status        VARCHAR(20)   NOT NULL DEFAULT 'Draft' CHECK (Record_Status IN ('Draft', 'Finalized')),
    FOREIGN KEY (Patient_ID) REFERENCES Patient(Patient_ID) ON DELETE RESTRICT,
    FOREIGN KEY (Doctor_ID)  REFERENCES Doctor(Doctor_ID)   ON DELETE RESTRICT,
    -- Phase 1 Rule 3: Medical Record Completion Constraint
    CHECK (
        Record_Status = 'Draft'
        OR (
            Doctor_Notes IS NOT NULL AND LENGTH(TRIM(Doctor_Notes)) > 0
            AND Diagnosis IS NOT NULL AND LENGTH(TRIM(Diagnosis)) > 0
            AND Treatment_Plan IS NOT NULL AND LENGTH(TRIM(Treatment_Plan)) > 0
        )
    )
);

CREATE TABLE Invoice (
    Invoice_ID           INTEGER PRIMARY KEY AUTOINCREMENT,
    Appointment_ID       INTEGER       NOT NULL UNIQUE,
    Billed_Date          DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
    Total_Amount         DECIMAL(10,2) NOT NULL CHECK (Total_Amount >= 0),
    Insurance_Adjustment DECIMAL(10,2) NOT NULL DEFAULT 0.00 CHECK (Insurance_Adjustment >= 0),
    Amount_Paid          DECIMAL(10,2) NOT NULL DEFAULT 0.00 CHECK (Amount_Paid >= 0),
    Invoice_Status       VARCHAR(20)   NOT NULL DEFAULT 'Unpaid' CHECK (Invoice_Status IN ('Unpaid', 'Paid', 'Insurance Pending')),
    FOREIGN KEY (Appointment_ID) REFERENCES Appointment(Appointment_ID) ON DELETE RESTRICT,
    -- Phase 1 Rule 5: Invoice Balance Validation Rule
    CHECK (
        Invoice_Status <> 'Paid'
        OR Amount_Paid >= (Total_Amount - Insurance_Adjustment)
    )
);

CREATE TABLE Invoice_Line_Item (
    Invoice_ID       INTEGER       NOT NULL,
    Service_ID       INTEGER       NOT NULL,
    Quantity         INTEGER       NOT NULL DEFAULT 1 CHECK (Quantity > 0),
    Historical_Price DECIMAL(10,2) NOT NULL CHECK (Historical_Price >= 0),
    PRIMARY KEY (Invoice_ID, Service_ID),
    FOREIGN KEY (Invoice_ID) REFERENCES Invoice(Invoice_ID) ON DELETE RESTRICT,
    FOREIGN KEY (Service_ID) REFERENCES Service_Item(Service_ID) ON DELETE RESTRICT
);

-- ============================================================================
-- 3. SEED DATA
-- ============================================================================

INSERT INTO Patient (Patient_ID, First_Name, Last_Name, Street_Address, City, State, Zip_Code, DOB, Phone, Email, Signed_Consent_Form_Status, Is_Active) VALUES
(1,  'Sophia',   'Martinez',   '412 Oak Ridge Rd',     'State College', 'PA', '16801', '1991-04-18', '814-555-0101', 'sophia.martinez@email.com',   'Active',  1),
(2,  'Liam',     'OConnor',    '88 Nittany Ave',       'State College', 'PA', '16802', '1985-09-22', '814-555-0102', 'liam.oconnor@email.com',      'Active',  1),
(3,  'Ava',      'Chen',       '1905 Atherton St',     'State College', 'PA', '16803', '1998-01-11', '814-555-0103', 'ava.chen@email.com',          'Active',  1),
(4,  'Noah',     'Patel',      '77 College Ave',       'Bellefonte',    'PA', '16823', '1979-11-30', '814-555-0104', 'noah.patel@email.com',        'Active',  1),
(5,  'Isabella', 'Brooks',     '302 Beaver Ave',       'State College', 'PA', '16801', '2002-07-05', '814-555-0105', 'isabella.brooks@email.com',   'Active',  1),
(6,  'Ethan',    'Kim',        '640 Blue Course Dr',   'State College', 'PA', '16803', '1994-03-14', '814-555-0106', 'ethan.kim@email.com',         'Active',  1),
(7,  'Mia',      'Rodriguez',  '125 Waupelani Dr',     'State College', 'PA', '16801', '1988-12-09', '814-555-0107', 'mia.rodriguez@email.com',     'Active',  1),
(8,  'Lucas',    'Washington', '519 Pugh St',          'State College', 'PA', '16801', '1973-06-27', '814-555-0108', NULL,                          'Pending', 1),
(9,  'Amelia',   'Nguyen',     '942 Park Ave',         'Boalsburg',     'PA', '16827', '1996-08-19', '814-555-0109', 'amelia.nguyen@email.com',     'Active',  1),
(10, 'Mason',    'Gallagher',  '210 Whitehall Rd',     'State College', 'PA', '16801', '1981-02-03', '814-555-0110', 'mason.gallagher@email.com',   'Active',  1),
(11, 'Harper',   'Singh',      '1504 Science Park Rd', 'State College', 'PA', '16803', '2000-10-15', '814-555-0111', 'harper.singh@email.com',      'Active',  1),
(12, 'Elijah',   'Foster',     '331 High St',          'Bellefonte',    'PA', '16823', '1967-05-21', '814-555-0112', 'elijah.foster@email.com',     'Active',  1),
(13, 'Charlotte','Hayes',      '708 Westerly Pkwy',    'State College', 'PA', '16801', '1993-09-02', '814-555-0113', 'charlotte.hayes@email.com',   'Active',  1),
(14, 'Benjamin', 'Morales',    '455 Martin St',        'State College', 'PA', '16803', '1990-04-28', '814-555-0114', 'benjamin.morales@email.com',  'Pending', 1),
(15, 'Evelyn',   'Carter',     '819 Vairo Blvd',       'State College', 'PA', '16803', '1958-11-12', '814-555-0115', NULL,                          'Active',  0);

INSERT INTO Patient_Insurance (Policy_ID, Patient_ID, Insurance_Provider, Policy_Number, Verification_Status) VALUES
(1,  1,  'BlueCross BlueShield', 'BCBS-994012', 'Verified'),
(2,  1,  'Aetna Supplemental',   'AET-220194',  'Verified'),
(3,  2,  'UnitedHealthcare',     'UHC-551823',  'Verified'),
(4,  3,  'Cigna Health',         'CIG-778310',  'Verified'),
(5,  5,  'Highmark PPO',         'HMK-440219',  'Verified'),
(6,  6,  'Aetna Choice',         'AET-661904',  'Pending'),
(7,  7,  'Geisinger Health',     'GHS-338120',  'Verified'),
(8,  9,  'UPMC Health Plan',     'UPM-882341',  'Verified'),
(9,  10, 'BlueCross BlueShield', 'BCBS-112940', 'Verified'),
(10, 11, 'UnitedHealthcare',     'UHC-904112',  'Pending'),
(11, 13, 'Cigna Health',         'CIG-612098',  'Verified'),
(12, 13, 'MetLife Accident',     'MET-304911',  'Failed'),
(13, 14, 'Highmark PPO',         'HMK-719002',  'Pending'),
(14, 2,  'Humana Vision/Med',    'HUM-501293',  'Verified');

INSERT INTO Doctor (Doctor_ID, First_Name, Last_Name, Specialty, Operational_Status, Is_Active) VALUES
(1,  'Sarah',   'Jenkins',   'Emergency Medicine', 'Active',   1),
(2,  'David',   'Alvarez',   'Urgent Care',        'Active',   1),
(3,  'Priya',   'Nair',      'Family Medicine',    'Active',   1),
(4,  'Michael', 'Chang',     'Emergency Medicine', 'Active',   1),
(5,  'Rachel',  'Goldstein', 'Pediatrics',         'On-Call',  1),
(6,  'Samuel',  'Boateng',   'Internal Medicine',  'Active',   1),
(7,  'Hannah',  'Kowalski',  'Orthopedic Urgent',  'Active',   1),
(8,  'Omar',    'Farooq',    'Urgent Care',        'On-Call',  1),
(9,  'Claire',  'Bennett',   'Family Medicine',    'Active',   1),
(10, 'Elena',   'Vance',     'Emergency Medicine', 'Off-Duty', 1),
(11, 'Marcus',  'Thorne',    'Internal Medicine',  'On-Leave', 1),
(12, 'Arthur',  'Pendelton', 'Urgent Care',        'Off-Duty', 0);

INSERT INTO Service_Item (Service_ID, Service_Name, Standard_Price, Is_Active) VALUES
(1,  'Urgent Care Office Visit - Level 3',    150.00, 1),
(2,  'Urgent Care Office Visit - Level 4',    210.00, 1),
(3,  'Rapid Strep & Flu Panel',                85.00, 1),
(4,  'COVID-19 PCR Swab Test',                 95.00, 1),
(5,  'Digital X-Ray (2 Views)',               175.00, 1),
(6,  'Simple Laceration Repair (Sutures)',    240.00, 1),
(7,  'IV Hydration & Electrolyte Therapy',    160.00, 1),
(8,  'Urinalysis & Culture Screen',            55.00, 1),
(9,  '12-Lead Electrocardiogram (ECG)',       125.00, 1),
(10, 'Tetanus / Tdap Booster Injection',       65.00, 1),
(11, 'Splint & Orthopedic Immobilization',    140.00, 1),
(12, 'Travel Vaccine Consultation',           110.00, 1),
(13, 'DOT Commercial Driver Physical',        130.00, 1),
(14, 'Legacy Paper Chart Copy Fee',            25.00, 0);

INSERT INTO Appointment (Appointment_ID, Patient_ID, Doctor_ID, Appointment_DateTime, Reason_For_Visit, Status, Doctor_Notes, Diagnosis, Treatment_Plan, Record_Status) VALUES
(1,  1,  1, '2026-11-02 09:15:00', 'High fever, sore throat, chills',                 'Completed', 'Temp 101.8F, exudative pharyngitis noted.',                     'Acute Streptococcal Pharyngitis',    'Amoxicillin 500mg BID x10 days, fluids, rest.',            'Finalized'),
(2,  2,  2, '2026-11-02 10:30:00', 'Right ankle inversion injury during jog',         'Completed', 'Lateral malleolus swelling, tender on palpation, intact pulse.', 'Right Ankle Sprain (Grade II)',      'RICE protocol, air-cast splint, ibuprofen 600mg PRN.',     'Finalized'),
(3,  3,  3, '2026-11-03 11:00:00', 'Persistent dry cough and fatigue x5 days',        'Completed', 'Lungs clear bilaterally, SpO2 98%, mild nasal congestion.',      'Acute Viral Upper Respiratory Inf.', 'Supportive hydration, benzonatate 100mg TID PRN.',         'Finalized'),
(4,  4,  1, '2026-11-03 14:20:00', '2cm laceration on left forearm from kitchen knife','Completed', 'Clean 2cm dermal laceration, no tendon/nerve involvement.',      'Left Forearm Laceration',            'Irrigated, 4 interrupted nylon sutures, Tdap booster.',    'Finalized'),
(5,  5,  5, '2026-11-04 09:45:00', 'Ear pain and low-grade fever',                    'Completed', 'Right tympanic membrane erythematous and bulging.',              'Acute Right Otitis Media',           'Cefdinir 300mg BID x7 days, warm compress.',               'Finalized'),
(6,  6,  4, '2026-11-05 13:10:00', 'Mild chest tightness and palpitations',           'Completed', 'ECG normal sinus rhythm, BP 126/78, no acute distress.',         'Non-cardiac Chest Pain / Anxiety',   'Follow up PCP in 1 week, return if dyspnea worsens.',      'Finalized'),
(7,  7,  6, '2026-11-06 15:00:00', 'Painful urination and frequency x2 days',         'Completed', 'Suprapubic tenderness, positive leukocyte esterase.',            'Uncomplicated Urinary Tract Inf.',   'Nitrofurantoin 100mg BID x5 days, hydrate well.',          'Finalized'),
(8,  8,  2, '2026-11-07 10:00:00', 'Severe dehydration after GI illness',             'Completed', 'Dry mucous membranes, orthostatic pulse +15 bpm.',               'Acute Gastroenteritis w/ Dehydration','1L Normal Saline IV, ondansetron 4mg ODT PRN.',           'Finalized'),
(9,  9,  7, '2026-11-08 16:30:00', 'Fall on outstretched right wrist',                'Completed', 'Snuffbox tenderness negative, distal radius mild edema.',        'Right Wrist Contusion',              'X-ray negative for fracture; wrist brace x2 weeks.',       'Finalized'),
(10, 10, 1, '2026-11-09 08:45:00', 'Sudden fever, myalgia, nasal congestion',         'Completed', 'Rapid Influenza A positive, SpO2 97% on room air.',              'Influenza Type A',                   'Oseltamivir 75mg BID x5 days, isolation precautions.',     'Finalized'),
(11, 11, 3, '2026-11-10 12:15:00', 'Sinus pressure and headache x8 days',             'Completed', 'Maxillary sinus tenderness, purulent rhinorrhea.',               'Acute Bacterial Sinusitis',          'Augmentin 875mg BID x7 days, saline nasal spray.',         'Finalized'),
(12, 12, 6, '2026-11-11 14:40:00', 'Elevated home blood pressure reading',            'Completed', 'Repeat BP 148/92, ECG normal, asymptomatic.',                    'Stage 2 Hypertension (Asymptomatic)','Low-sodium diet counseling, urgent PCP follow-up.',        'Finalized'),
(13, 13, 7, '2026-11-12 11:20:00', 'Twisted left knee playing basketball',            'Completed', 'Mild joint effusion, Lachman negative, X-ray normal.',           'Left Knee Ligament Strain',          'Hinged knee brace, physical therapy referral.',            'Finalized'),
(14, 1,  2, '2026-11-14 09:30:00', 'Follow-up wound check & suture removal',          'Completed', 'Wound well-approximated, no erythema or purulence.',             'Healing Laceration (Resolved)',      'Sutures removed cleanly; apply sunscreen to scar.',        'Finalized'),
(15, 2,  4, '2026-11-15 17:00:00', 'Rusty nail puncture on right heel',               'Completed', 'Superficial 4mm puncture, cleaned thoroughly.',                  'Right Heel Puncture Wound',          'Tdap booster administered, soak BID, monitor redness.',    'Finalized'),
(16, 3,  8, '2026-11-18 13:45:00', 'Fever, cough, known COVID exposure',              'Completed', 'Temp 100.9F, PCR swab collected, lungs clear.',                  'Suspected COVID-19 Infection',       'Quarantine pending PCR, acetaminophen 500mg q6h PRN.',     'Finalized'),
(17, 5,  3, '2026-11-20 10:15:00', 'Acute lower back strain lifting box',             'Completed', 'Paraspinal spasm L4-L5, straight leg raise negative.',           'Lumbar Muscle Strain',               'Cyclobenzaprine 5mg QHS PRN, heat therapy.',               'Finalized'),
(18, 7,  1, '2026-11-22 15:30:00', 'Recurrent migraine with nausea',                  'Completed', 'Neuro exam intact, photophobia present.',                        'Acute Migraine w/o Aura',            'IV hydration + ketorolac, dark quiet room recovery.',      'Finalized'),
(19, 9,  4, '2026-11-25 11:50:00', 'Sore throat and hoarseness',                      'Completed', 'Rapid strep negative, mild pharyngeal erythema.',                'Viral Pharyngitis',                  'Warm saltwater gargles, throat lozenges.',                 'Finalized'),
(20, 10, 6, '2026-11-28 14:00:00', 'Dizziness and mild dehydration',                  'Completed', 'BP 110/70, ECG normal, mild volume depletion.',                  'Dehydration / Orthostasis',          'Oral rehydration solution, avoid sudden standing.',        'Finalized'),
(21, 6,  2, '2026-12-07 13:00:00', 'Sprained left thumb after minor fall',            'Scheduled', 'Initial triage complete; awaiting X-ray review.',                 NULL,                                 NULL,                                                       'Draft'),
(22, 11, 5, '2026-12-07 14:30:00', 'Persistent fever and cough x3 days',              'Scheduled', NULL,                                                             NULL,                                 NULL,                                                       'Draft'),
(23, 13, 1, '2026-12-06 16:00:00', 'Acute allergic rash on arms',                   'Completed', 'Maculopapular urticaria on bilateral forearms, airway clear.',   'Acute Contact Urticaria',            'Cetirizine 10mg daily + hydrocortisone 1% cream.',         'Finalized'),
(24, 12, 8, '2026-12-05 09:00:00', 'Routine earwax check (patient canceled)',         'Canceled',  NULL,                                                             NULL,                                 NULL,                                                       'Draft');

INSERT INTO Invoice (Invoice_ID, Appointment_ID, Billed_Date, Total_Amount, Insurance_Adjustment, Amount_Paid, Invoice_Status) VALUES
(1,  1,  '2026-11-02 10:05:00', 210.00, 140.00,  70.00, 'Paid'),
(2,  2,  '2026-11-02 11:30:00', 450.00, 320.00, 130.00, 'Paid'),
(3,  3,  '2026-11-03 11:45:00', 135.00,  95.00,  40.00, 'Paid'),
(4,  4,  '2026-11-03 15:25:00', 440.00,   0.00, 440.00, 'Paid'),
(5,  5,  '2026-11-04 10:30:00', 150.00, 100.00,  50.00, 'Paid'),
(6,  6,  '2026-11-05 14:15:00', 335.00,   0.00, 335.00, 'Paid'),
(7,  7,  '2026-11-06 15:50:00', 205.00, 145.00,  60.00, 'Paid'),
(8,  8,  '2026-11-07 11:20:00', 370.00,   0.00, 370.00, 'Paid'),
(9,  9,  '2026-11-08 17:30:00', 465.00, 340.00, 125.00, 'Paid'),
(10, 10, '2026-11-09 09:35:00', 235.00, 175.00,  60.00, 'Paid'),
(11, 11, '2026-11-10 13:00:00', 150.00,   0.00, 150.00, 'Paid'),
(12, 12, '2026-11-11 15:35:00', 275.00,   0.00, 275.00, 'Paid'),
(13, 13, '2026-11-12 12:30:00', 525.00, 390.00, 135.00, 'Paid'),
(14, 14, '2026-11-14 10:15:00', 150.00, 110.00,  40.00, 'Paid'),
(15, 15, '2026-11-15 17:50:00', 215.00, 150.00,  65.00, 'Paid'),
(16, 16, '2026-11-18 14:30:00', 245.00, 160.00,  25.00, 'Unpaid'),
(17, 17, '2026-11-20 11:00:00', 150.00, 100.00,   0.00, 'Unpaid'),
(18, 18, '2026-11-22 16:40:00', 370.00, 220.00,  50.00, 'Unpaid'),
(19, 19, '2026-11-25 12:30:00', 235.00, 180.00,   0.00, 'Insurance Pending'),
(20, 20, '2026-11-28 14:55:00', 275.00, 200.00,   0.00, 'Insurance Pending');

INSERT INTO Invoice_Line_Item (Invoice_ID, Service_ID, Quantity, Historical_Price) VALUES
(1,  1, 1, 135.00), (1,  3, 1,  75.00),
(2,  1, 1, 135.00), (2,  5, 1, 175.00), (2, 11, 1, 140.00),
(3,  1, 1, 135.00),
(4,  1, 1, 135.00), (4,  6, 1, 240.00), (4, 10, 1,  65.00),
(5,  1, 1, 150.00),
(6,  2, 1, 210.00), (6,  9, 1, 125.00),
(7,  1, 1, 150.00), (7,  8, 1,  55.00),
(8,  2, 1, 210.00), (8,  7, 1, 160.00),
(9,  1, 1, 150.00), (9,  5, 1, 175.00), (9, 11, 1, 140.00),
(10, 1, 1, 150.00), (10, 3, 1,  85.00),
(11, 1, 1, 150.00),
(12, 1, 1, 150.00), (12, 9, 1, 125.00),
(13, 2, 1, 210.00), (13, 5, 1, 175.00), (13, 11, 1, 140.00),
(14, 1, 1, 150.00),
(15, 1, 1, 150.00), (15, 10, 1, 65.00),
(16, 1, 1, 150.00), (16, 4, 1,  95.00),
(17, 1, 1, 150.00),
(18, 2, 1, 210.00), (18, 7, 1, 160.00),
(19, 1, 1, 150.00), (19, 3, 1,  85.00),
(20, 1, 1, 150.00), (20, 9, 1, 125.00);

-- ============================================================================
-- 4. VIEWS
-- ============================================================================

CREATE VIEW vw_ActiveOperationsManifest AS
SELECT
    a.Appointment_ID,
    a.Appointment_DateTime,
    a.Reason_For_Visit,
    a.Status AS Appointment_Status,
    a.Record_Status,
    p.Patient_ID,
    p.First_Name || ' ' || p.Last_Name AS Patient_Name,
    p.Phone AS Patient_Phone,
    d.Doctor_ID,
    'Dr. ' || d.First_Name || ' ' || d.Last_Name AS Doctor_Name,
    d.Specialty,
    d.Operational_Status AS Doctor_Status,
    i.Invoice_ID,
    i.Total_Amount,
    i.Insurance_Adjustment,
    i.Amount_Paid,
    (i.Total_Amount - i.Insurance_Adjustment - i.Amount_Paid) AS Balance_Due,
    i.Invoice_Status
FROM Appointment a
INNER JOIN Patient p ON a.Patient_ID = p.Patient_ID
INNER JOIN Doctor d  ON a.Doctor_ID = d.Doctor_ID
INNER JOIN Invoice i ON a.Appointment_ID = i.Appointment_ID;

CREATE VIEW vw_IdleDoctorsAudit AS
SELECT
    d.Doctor_ID,
    'Dr. ' || d.First_Name || ' ' || d.Last_Name AS Doctor_Name,
    d.Specialty,
    d.Operational_Status,
    d.Is_Active
FROM Doctor d
LEFT OUTER JOIN Appointment a ON d.Doctor_ID = a.Doctor_ID
WHERE a.Appointment_ID IS NULL;

CREATE VIEW vw_UnusedServicesAudit AS
SELECT
    s.Service_ID,
    s.Service_Name,
    s.Standard_Price,
    s.Is_Active
FROM Service_Item s
LEFT OUTER JOIN Invoice_Line_Item ili ON s.Service_ID = ili.Service_ID
WHERE ili.Service_ID IS NULL;

CREATE VIEW vw_DoctorKPIs AS
SELECT
    d.Doctor_ID,
    'Dr. ' || d.First_Name || ' ' || d.Last_Name AS Doctor_Name,
    d.Specialty,
    d.Operational_Status,
    COUNT(DISTINCT a.Appointment_ID) AS Total_Appointments,
    COALESCE(SUM(i.Total_Amount), 0.00) AS Gross_Billed_Revenue,
    COALESCE(AVG(i.Total_Amount), 0.00) AS Avg_Invoice_Amount,
    COALESCE(SUM(i.Amount_Paid), 0.00) AS Total_Collected
FROM Doctor d
LEFT OUTER JOIN Appointment a ON d.Doctor_ID = a.Doctor_ID
LEFT OUTER JOIN Invoice i     ON a.Appointment_ID = i.Appointment_ID
WHERE d.Is_Active = 1
GROUP BY d.Doctor_ID, d.First_Name, d.Last_Name, d.Specialty, d.Operational_Status;
