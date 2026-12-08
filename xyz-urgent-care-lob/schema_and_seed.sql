-- ============================================================================
-- XYZ Urgent Care - Enterprise Line-of-Business (LOB) Database Schema & Seed
-- Target Dialect: Microsoft Azure SQL Database / T-SQL (Phase 1 3NF Upgrade)
-- ============================================================================
-- Includes:
--   1. All 7 Phase 1 3NF Tables with PKs, FKs (ON DELETE NO ACTION), UNIQUE, CHECKs
--   2. Soft-Delete Support (Is_Active BIT) on Master Tables (Patient, Doctor, Service_Item)
--   3. Operational Views (INNER JOIN Manifest, LEFT OUTER JOIN Utilization Audits, KPIs)
--   4. Parameterized Stored Procedures enforcing Domain Integrity Rules 1-5
--   5. Realistic Seed Data (12-15 rows per master table, 20-38 rows in transactional tables)
-- ============================================================================

-- Clean drop in reverse dependency order (idempotent setup)
IF OBJECT_ID('dbo.sp_SettleInvoicePayment', 'P') IS NOT NULL DROP PROCEDURE dbo.sp_SettleInvoicePayment;
IF OBJECT_ID('dbo.sp_CreateAtomicInvoice', 'P') IS NOT NULL DROP PROCEDURE dbo.sp_CreateAtomicInvoice;
IF OBJECT_ID('dbo.sp_FinalizeMedicalRecord', 'P') IS NOT NULL DROP PROCEDURE dbo.sp_FinalizeMedicalRecord;
IF OBJECT_ID('dbo.sp_ScheduleAppointment', 'P') IS NOT NULL DROP PROCEDURE dbo.sp_ScheduleAppointment;

IF OBJECT_ID('dbo.vw_DoctorKPIs', 'V') IS NOT NULL DROP VIEW dbo.vw_DoctorKPIs;
IF OBJECT_ID('dbo.vw_UnusedServicesAudit', 'V') IS NOT NULL DROP VIEW dbo.vw_UnusedServicesAudit;
IF OBJECT_ID('dbo.vw_IdleDoctorsAudit', 'V') IS NOT NULL DROP VIEW dbo.vw_IdleDoctorsAudit;
IF OBJECT_ID('dbo.vw_ActiveOperationsManifest', 'V') IS NOT NULL DROP VIEW dbo.vw_ActiveOperationsManifest;

IF OBJECT_ID('dbo.Invoice_Line_Item', 'U') IS NOT NULL DROP TABLE dbo.Invoice_Line_Item;
IF OBJECT_ID('dbo.Invoice', 'U') IS NOT NULL DROP TABLE dbo.Invoice;
IF OBJECT_ID('dbo.Service_Item', 'U') IS NOT NULL DROP TABLE dbo.Service_Item;
IF OBJECT_ID('dbo.Appointment', 'U') IS NOT NULL DROP TABLE dbo.Appointment;
IF OBJECT_ID('dbo.Doctor', 'U') IS NOT NULL DROP TABLE dbo.Doctor;
IF OBJECT_ID('dbo.Patient_Insurance', 'U') IS NOT NULL DROP TABLE dbo.Patient_Insurance;
IF OBJECT_ID('dbo.Patient', 'U') IS NOT NULL DROP TABLE dbo.Patient;
GO

-- ============================================================================
-- 1. MASTER TABLES (with Enterprise Soft-Delete Is_Active flag)
-- ============================================================================

CREATE TABLE dbo.Patient (
    Patient_ID                  INT IDENTITY(1,1) NOT NULL,
    First_Name                  VARCHAR(50)       NOT NULL,
    Last_Name                   VARCHAR(50)       NOT NULL,
    Street_Address              VARCHAR(100)      NOT NULL,
    City                        VARCHAR(50)       NOT NULL,
    State                       CHAR(2)           NOT NULL,
    Zip_Code                    VARCHAR(10)       NOT NULL,
    DOB                         DATE              NOT NULL,
    Phone                       VARCHAR(15)       NOT NULL,
    Email                       VARCHAR(100)      NULL,
    Signed_Consent_Form_Status  VARCHAR(20)       NOT NULL CONSTRAINT DF_Patient_Consent DEFAULT 'Pending',
    Is_Active                   BIT               NOT NULL CONSTRAINT DF_Patient_IsActive DEFAULT 1,
    CONSTRAINT PK_Patient PRIMARY KEY (Patient_ID),
    CONSTRAINT CK_Patient_Consent CHECK (Signed_Consent_Form_Status IN ('Active', 'Pending'))
);
GO

CREATE TABLE dbo.Patient_Insurance (
    Policy_ID           INT IDENTITY(1,1) NOT NULL,
    Patient_ID          INT               NOT NULL,
    Insurance_Provider  VARCHAR(100)      NOT NULL,
    Policy_Number       VARCHAR(50)       NOT NULL,
    Verification_Status VARCHAR(20)       NOT NULL CONSTRAINT DF_Insurance_Verify DEFAULT 'Pending',
    CONSTRAINT PK_Patient_Insurance PRIMARY KEY (Policy_ID),
    CONSTRAINT FK_PatientInsurance_Patient FOREIGN KEY (Patient_ID)
        REFERENCES dbo.Patient(Patient_ID) ON DELETE NO ACTION,
    CONSTRAINT UQ_Insurance_Provider_Policy UNIQUE (Insurance_Provider, Policy_Number),
    CONSTRAINT CK_Insurance_Verification CHECK (Verification_Status IN ('Pending', 'Verified', 'Failed'))
);
GO

CREATE TABLE dbo.Doctor (
    Doctor_ID          INT IDENTITY(1,1) NOT NULL,
    First_Name         VARCHAR(50)       NOT NULL,
    Last_Name          VARCHAR(50)       NOT NULL,
    Specialty          VARCHAR(50)       NOT NULL,
    Operational_Status VARCHAR(20)       NOT NULL CONSTRAINT DF_Doctor_Status DEFAULT 'Active',
    Is_Active          BIT               NOT NULL CONSTRAINT DF_Doctor_IsActive DEFAULT 1,
    CONSTRAINT PK_Doctor PRIMARY KEY (Doctor_ID),
    CONSTRAINT CK_Doctor_OperationalStatus CHECK (Operational_Status IN ('Active', 'On-Call', 'Off-Duty', 'On-Leave'))
);
GO

CREATE TABLE dbo.Service_Item (
    Service_ID     INT IDENTITY(1,1) NOT NULL,
    Service_Name   VARCHAR(100)      NOT NULL,
    Standard_Price DECIMAL(10,2)     NOT NULL,
    Is_Active      BIT               NOT NULL CONSTRAINT DF_Service_IsActive DEFAULT 1,
    CONSTRAINT PK_Service_Item PRIMARY KEY (Service_ID),
    CONSTRAINT UQ_Service_Name UNIQUE (Service_Name),
    CONSTRAINT CK_Service_StandardPrice CHECK (Standard_Price >= 0)
);
GO

-- ============================================================================
-- 2. TRANSACTIONAL / OPERATIONAL TABLES
-- ============================================================================

CREATE TABLE dbo.Appointment (
    Appointment_ID       INT IDENTITY(1,1) NOT NULL,
    Patient_ID           INT               NOT NULL,
    Doctor_ID            INT               NOT NULL,
    Appointment_DateTime DATETIME2(0)      NOT NULL,
    Reason_For_Visit     VARCHAR(255)      NOT NULL,
    Status               VARCHAR(20)       NOT NULL CONSTRAINT DF_Appointment_Status DEFAULT 'Scheduled',
    Doctor_Notes         VARCHAR(2000)     NULL,
    Diagnosis            VARCHAR(255)      NULL,
    Treatment_Plan       VARCHAR(1000)     NULL,
    Record_Status        VARCHAR(20)       NOT NULL CONSTRAINT DF_Appointment_RecordStatus DEFAULT 'Draft',
    CONSTRAINT PK_Appointment PRIMARY KEY (Appointment_ID),
    CONSTRAINT FK_Appointment_Patient FOREIGN KEY (Patient_ID)
        REFERENCES dbo.Patient(Patient_ID) ON DELETE NO ACTION,
    CONSTRAINT FK_Appointment_Doctor FOREIGN KEY (Doctor_ID)
        REFERENCES dbo.Doctor(Doctor_ID) ON DELETE NO ACTION,
    CONSTRAINT CK_Appointment_Status CHECK (Status IN ('Scheduled', 'Completed', 'Canceled')),
    CONSTRAINT CK_Appointment_RecordStatus CHECK (Record_Status IN ('Draft', 'Finalized')),
    -- Phase 1 Rule 3: Medical Record Completion Constraint
    CONSTRAINT CK_Appointment_Rule3_FinalizedRecord CHECK (
        Record_Status = 'Draft'
        OR (
            Doctor_Notes IS NOT NULL AND LEN(LTRIM(RTRIM(Doctor_Notes))) > 0
            AND Diagnosis IS NOT NULL AND LEN(LTRIM(RTRIM(Diagnosis))) > 0
            AND Treatment_Plan IS NOT NULL AND LEN(LTRIM(RTRIM(Treatment_Plan))) > 0
        )
    )
);
GO

CREATE TABLE dbo.Invoice (
    Invoice_ID           INT IDENTITY(1,1) NOT NULL,
    Appointment_ID       INT               NOT NULL,
    Billed_Date          DATETIME2(0)      NOT NULL CONSTRAINT DF_Invoice_BilledDate DEFAULT CURRENT_TIMESTAMP,
    Total_Amount         DECIMAL(10,2)     NOT NULL,
    Insurance_Adjustment DECIMAL(10,2)     NOT NULL CONSTRAINT DF_Invoice_InsAdj DEFAULT 0.00,
    Amount_Paid          DECIMAL(10,2)     NOT NULL CONSTRAINT DF_Invoice_Paid DEFAULT 0.00,
    Invoice_Status       VARCHAR(20)       NOT NULL CONSTRAINT DF_Invoice_Status DEFAULT 'Unpaid',
    CONSTRAINT PK_Invoice PRIMARY KEY (Invoice_ID),
    CONSTRAINT UQ_Invoice_Appointment UNIQUE (Appointment_ID),
    CONSTRAINT FK_Invoice_Appointment FOREIGN KEY (Appointment_ID)
        REFERENCES dbo.Appointment(Appointment_ID) ON DELETE NO ACTION,
    CONSTRAINT CK_Invoice_TotalAmount CHECK (Total_Amount >= 0),
    CONSTRAINT CK_Invoice_InsAdj CHECK (Insurance_Adjustment >= 0),
    CONSTRAINT CK_Invoice_AmountPaid CHECK (Amount_Paid >= 0),
    CONSTRAINT CK_Invoice_Status CHECK (Invoice_Status IN ('Unpaid', 'Paid', 'Insurance Pending')),
    -- Phase 1 Rule 5: Invoice Balance Validation Rule
    CONSTRAINT CK_Invoice_Rule5_PaidBalance CHECK (
        Invoice_Status <> 'Paid'
        OR Amount_Paid >= (Total_Amount - Insurance_Adjustment)
    )
);
GO

CREATE TABLE dbo.Invoice_Line_Item (
    Invoice_ID       INT           NOT NULL,
    Service_ID       INT           NOT NULL,
    Quantity         INT           NOT NULL CONSTRAINT DF_LineItem_Qty DEFAULT 1,
    Historical_Price DECIMAL(10,2) NOT NULL,
    CONSTRAINT PK_Invoice_Line_Item PRIMARY KEY (Invoice_ID, Service_ID),
    CONSTRAINT FK_LineItem_Invoice FOREIGN KEY (Invoice_ID)
        REFERENCES dbo.Invoice(Invoice_ID) ON DELETE NO ACTION,
    CONSTRAINT FK_LineItem_Service FOREIGN KEY (Service_ID)
        REFERENCES dbo.Service_Item(Service_ID) ON DELETE NO ACTION,
    CONSTRAINT CK_LineItem_Quantity CHECK (Quantity > 0),
    CONSTRAINT CK_LineItem_HistoricalPrice CHECK (Historical_Price >= 0)
);
GO

-- ============================================================================
-- 3. SEED DATA (Minimum 10-15 rows/master table, 20+ rows/transactional)
-- ============================================================================

SET IDENTITY_INSERT dbo.Patient ON;
INSERT INTO dbo.Patient (Patient_ID, First_Name, Last_Name, Street_Address, City, State, Zip_Code, DOB, Phone, Email, Signed_Consent_Form_Status, Is_Active) VALUES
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
SET IDENTITY_INSERT dbo.Patient OFF;
GO

SET IDENTITY_INSERT dbo.Patient_Insurance ON;
INSERT INTO dbo.Patient_Insurance (Policy_ID, Patient_ID, Insurance_Provider, Policy_Number, Verification_Status) VALUES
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
-- Note: Patients 4, 8, 12, 15 intentionally have NO insurance policy (Self-Pay audit)
SET IDENTITY_INSERT dbo.Patient_Insurance OFF;
GO

SET IDENTITY_INSERT dbo.Doctor ON;
INSERT INTO dbo.Doctor (Doctor_ID, First_Name, Last_Name, Specialty, Operational_Status, Is_Active) VALUES
(1,  'Sarah',   'Jenkins',   'Emergency Medicine', 'Active',   1),
(2,  'David',   'Alvarez',   'Urgent Care',        'Active',   1),
(3,  'Priya',   'Nair',      'Family Medicine',    'Active',   1),
(4,  'Michael', 'Chang',     'Emergency Medicine', 'Active',   1),
(5,  'Rachel',  'Goldstein', 'Pediatrics',         'On-Call',  1),
(6,  'Samuel',  'Boateng',   'Internal Medicine',  'Active',   1),
(7,  'Hannah',  'Kowalski',  'Orthopedic Urgent',  'Active',   1),
(8,  'Omar',    'Farooq',    'Urgent Care',        'On-Call',  1),
(9,  'Claire',  'Bennett',   'Family Medicine',    'Active',   1), -- Zero appointments (Utilization Audit)
(10, 'Elena',   'Vance',     'Emergency Medicine', 'Off-Duty', 1), -- Off-Duty (Rule 1 test target)
(11, 'Marcus',  'Thorne',    'Internal Medicine',  'On-Leave', 1), -- On-Leave + Zero appointments (Rule 1 & Audit)
(12, 'Arthur',  'Pendelton', 'Urgent Care',        'Off-Duty', 0); -- Soft-Deleted / Archived master record
SET IDENTITY_INSERT dbo.Doctor OFF;
GO

SET IDENTITY_INSERT dbo.Service_Item ON;
INSERT INTO dbo.Service_Item (Service_ID, Service_Name, Standard_Price, Is_Active) VALUES
(1,  'Urgent Care Office Visit - Level 3',    150.00, 1), -- Older invoices billed at $135.00 (Rule 2 demo)
(2,  'Urgent Care Office Visit - Level 4',    210.00, 1),
(3,  'Rapid Strep & Flu Panel',                85.00, 1), -- Older invoices billed at $75.00 (Rule 2 demo)
(4,  'COVID-19 PCR Swab Test',                 95.00, 1),
(5,  'Digital X-Ray (2 Views)',               175.00, 1),
(6,  'Simple Laceration Repair (Sutures)',    240.00, 1),
(7,  'IV Hydration & Electrolyte Therapy',    160.00, 1),
(8,  'Urinalysis & Culture Screen',            55.00, 1),
(9,  '12-Lead Electrocardiogram (ECG)',       125.00, 1),
(10, 'Tetanus / Tdap Booster Injection',       65.00, 1),
(11, 'Splint & Orthopedic Immobilization',    140.00, 1),
(12, 'Travel Vaccine Consultation',           110.00, 1), -- Never ordered (Audit view)
(13, 'DOT Commercial Driver Physical',        130.00, 1), -- Never ordered (Audit view)
(14, 'Legacy Paper Chart Copy Fee',            25.00, 0); -- Soft-Deleted catalog item
SET IDENTITY_INSERT dbo.Service_Item OFF;
GO

SET IDENTITY_INSERT dbo.Appointment ON;
INSERT INTO dbo.Appointment (Appointment_ID, Patient_ID, Doctor_ID, Appointment_DateTime, Reason_For_Visit, Status, Doctor_Notes, Diagnosis, Treatment_Plan, Record_Status) VALUES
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
-- Operational active/unbilled appointments for live demo workflows:
(21, 6,  2, '2026-12-07 13:00:00', 'Sprained left thumb after minor fall',            'Scheduled', 'Initial triage complete; awaiting X-ray review.',                 NULL,                                 NULL,                                                       'Draft'),
(22, 11, 5, '2026-12-07 14:30:00', 'Persistent fever and cough x3 days',              'Scheduled', NULL,                                                             NULL,                                 NULL,                                                       'Draft'),
(23, 13, 1, '2026-12-06 16:00:00', 'Acute allergic rash on arms',                   'Completed', 'Maculopapular urticaria on bilateral forearms, airway clear.',   'Acute Contact Urticaria',            'Cetirizine 10mg daily + hydrocortisone 1% cream.',         'Finalized'),
(24, 12, 8, '2026-12-05 09:00:00', 'Routine earwax check (patient canceled)',         'Canceled',  NULL,                                                             NULL,                                 NULL,                                                       'Draft');
-- Note: Patients 14 and 15 intentionally have ZERO appointments (Patient Audit)
SET IDENTITY_INSERT dbo.Appointment OFF;
GO

SET IDENTITY_INSERT dbo.Invoice ON;
INSERT INTO dbo.Invoice (Invoice_ID, Appointment_ID, Billed_Date, Total_Amount, Insurance_Adjustment, Amount_Paid, Invoice_Status) VALUES
(1,  1,  '2026-11-02 10:05:00', 210.00, 140.00,  70.00, 'Paid'),    -- Historical prices: 135 + 75 = 210
(2,  2,  '2026-11-02 11:30:00', 450.00, 320.00, 130.00, 'Paid'),    -- 135 + 175 + 140 = 450
(3,  3,  '2026-11-03 11:45:00', 135.00,  95.00,  40.00, 'Paid'),    -- Historical price: 135
(4,  4,  '2026-11-03 15:25:00', 440.00,   0.00, 440.00, 'Paid'),    -- Self-pay: 135 + 240 + 65 = 440
(5,  5,  '2026-11-04 10:30:00', 150.00, 100.00,  50.00, 'Paid'),    -- 150
(6,  6,  '2026-11-05 14:15:00', 335.00,   0.00, 335.00, 'Paid'),    -- 210 + 125 = 335
(7,  7,  '2026-11-06 15:50:00', 205.00, 145.00,  60.00, 'Paid'),    -- 150 + 55 = 205
(8,  8,  '2026-11-07 11:20:00', 370.00,   0.00, 370.00, 'Paid'),    -- Self-pay: 210 + 160 = 370
(9,  9,  '2026-11-08 17:30:00', 465.00, 340.00, 125.00, 'Paid'),    -- 150 + 175 + 140 = 465
(10, 10, '2026-11-09 09:35:00', 235.00, 175.00,  60.00, 'Paid'),    -- 150 + 85 = 235
(11, 11, '2026-11-10 13:00:00', 150.00,   0.00, 150.00, 'Paid'),    -- 150
(12, 12, '2026-11-11 15:35:00', 275.00,   0.00, 275.00, 'Paid'),    -- Self-pay: 150 + 125 = 275
(13, 13, '2026-11-12 12:30:00', 525.00, 390.00, 135.00, 'Paid'),    -- 210 + 175 + 140 = 525
(14, 14, '2026-11-14 10:15:00', 150.00, 110.00,  40.00, 'Paid'),    -- 150
(15, 15, '2026-11-15 17:50:00', 215.00, 150.00,  65.00, 'Paid'),    -- 150 + 65 = 215
(16, 16, '2026-11-18 14:30:00', 245.00, 160.00,  25.00, 'Unpaid'),  -- 150 + 95 = 245 (Balance due $60)
(17, 17, '2026-11-20 11:00:00', 150.00, 100.00,   0.00, 'Unpaid'),  -- 150 (Balance due $50)
(18, 18, '2026-11-22 16:40:00', 370.00, 220.00,  50.00, 'Unpaid'),  -- 210 + 160 = 370 (Balance due $100)
(19, 19, '2026-11-25 12:30:00', 235.00, 180.00,   0.00, 'Insurance Pending'), -- 150 + 85 = 235
(20, 20, '2026-11-28 14:55:00', 275.00, 200.00,   0.00, 'Insurance Pending'); -- 150 + 125 = 275
SET IDENTITY_INSERT dbo.Invoice OFF;
GO

INSERT INTO dbo.Invoice_Line_Item (Invoice_ID, Service_ID, Quantity, Historical_Price) VALUES
-- Invoices 1-4 intentionally store historical prices ($135 / $75) prior to catalog increase ($150 / $85)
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
-- Note: Services 12, 13, 14 intentionally have ZERO line items (Unused Services Audit)
GO

-- ============================================================================
-- 4. VIEWS FOR OPERATIONAL JOINS, UTILIZATION AUDITS & EXECUTIVE KPIS
-- ============================================================================

CREATE VIEW dbo.vw_ActiveOperationsManifest AS
SELECT
    a.Appointment_ID,
    a.Appointment_DateTime,
    a.Reason_For_Visit,
    a.Status AS Appointment_Status,
    a.Record_Status,
    p.Patient_ID,
    CONCAT(p.First_Name, ' ', p.Last_Name) AS Patient_Name,
    p.Phone AS Patient_Phone,
    d.Doctor_ID,
    CONCAT('Dr. ', d.First_Name, ' ', d.Last_Name) AS Doctor_Name,
    d.Specialty,
    d.Operational_Status AS Doctor_Status,
    i.Invoice_ID,
    i.Total_Amount,
    i.Insurance_Adjustment,
    i.Amount_Paid,
    (i.Total_Amount - i.Insurance_Adjustment - i.Amount_Paid) AS Balance_Due,
    i.Invoice_Status
FROM dbo.Appointment a
INNER JOIN dbo.Patient p ON a.Patient_ID = p.Patient_ID
INNER JOIN dbo.Doctor d  ON a.Doctor_ID = d.Doctor_ID
INNER JOIN dbo.Invoice i ON a.Appointment_ID = i.Appointment_ID;
GO

CREATE VIEW dbo.vw_IdleDoctorsAudit AS
SELECT
    d.Doctor_ID,
    CONCAT('Dr. ', d.First_Name, ' ', d.Last_Name) AS Doctor_Name,
    d.Specialty,
    d.Operational_Status,
    d.Is_Active
FROM dbo.Doctor d
LEFT OUTER JOIN dbo.Appointment a ON d.Doctor_ID = a.Doctor_ID
WHERE a.Appointment_ID IS NULL;
GO

CREATE VIEW dbo.vw_UnusedServicesAudit AS
SELECT
    s.Service_ID,
    s.Service_Name,
    s.Standard_Price,
    s.Is_Active
FROM dbo.Service_Item s
LEFT OUTER JOIN dbo.Invoice_Line_Item ili ON s.Service_ID = ili.Service_ID
WHERE ili.Service_ID IS NULL;
GO

CREATE VIEW dbo.vw_DoctorKPIs AS
SELECT
    d.Doctor_ID,
    CONCAT('Dr. ', d.First_Name, ' ', d.Last_Name) AS Doctor_Name,
    d.Specialty,
    d.Operational_Status,
    COUNT(DISTINCT a.Appointment_ID) AS Total_Appointments,
    COALESCE(SUM(i.Total_Amount), 0.00) AS Gross_Billed_Revenue,
    COALESCE(AVG(i.Total_Amount), 0.00) AS Avg_Invoice_Amount,
    COALESCE(SUM(i.Amount_Paid), 0.00) AS Total_Collected
FROM dbo.Doctor d
LEFT OUTER JOIN dbo.Appointment a ON d.Doctor_ID = a.Doctor_ID
LEFT OUTER JOIN dbo.Invoice i     ON a.Appointment_ID = i.Appointment_ID
WHERE d.Is_Active = 1
GROUP BY d.Doctor_ID, d.First_Name, d.Last_Name, d.Specialty, d.Operational_Status;
GO

-- ============================================================================
-- 5. STORED PROCEDURES ENFORCING DOMAIN BUSINESS RULES
-- ============================================================================

CREATE PROCEDURE dbo.sp_ScheduleAppointment
    @Patient_ID INT,
    @Doctor_ID INT,
    @Appointment_DateTime DATETIME2(0),
    @Reason_For_Visit VARCHAR(255)
AS
BEGIN
    SET NOCOUNT ON;
    BEGIN TRANSACTION;
    BEGIN TRY
        DECLARE @DocStatus VARCHAR(20), @DocActive BIT, @PatActive BIT;

        SELECT @PatActive = Is_Active FROM dbo.Patient WHERE Patient_ID = @Patient_ID;
        IF @PatActive IS NULL OR @PatActive = 0
            THROW 50001, 'Patient record not found or is archived.', 1;

        SELECT @DocStatus = Operational_Status, @DocActive = Is_Active
        FROM dbo.Doctor WHERE Doctor_ID = @Doctor_ID;

        IF @DocActive IS NULL OR @DocActive = 0
            THROW 50002, 'Doctor record not found or is deactivated.', 1;

        -- Rule 1: Staff Availability Constraint
        IF @DocStatus IN ('Off-Duty', 'On-Leave')
            THROW 50003, 'Rule 1 Violation: Cannot schedule appointment with a doctor who is Off-Duty or On-Leave.', 1;

        INSERT INTO dbo.Appointment (Patient_ID, Doctor_ID, Appointment_DateTime, Reason_For_Visit, Status, Record_Status)
        VALUES (@Patient_ID, @Doctor_ID, @Appointment_DateTime, @Reason_For_Visit, 'Scheduled', 'Draft');

        COMMIT TRANSACTION;
        SELECT SCOPE_IDENTITY() AS New_Appointment_ID;
    END TRY
    BEGIN CATCH
        IF @@TRANCOUNT > 0 ROLLBACK TRANSACTION;
        THROW;
    END CATCH
END;
GO

CREATE PROCEDURE dbo.sp_FinalizeMedicalRecord
    @Appointment_ID INT,
    @Doctor_Notes VARCHAR(2000),
    @Diagnosis VARCHAR(255),
    @Treatment_Plan VARCHAR(1000),
    @Record_Status VARCHAR(20)
AS
BEGIN
    SET NOCOUNT ON;
    BEGIN TRANSACTION;
    BEGIN TRY
        -- Rule 3: Medical Record Completion Constraint
        IF @Record_Status = 'Finalized' AND (
            NULLIF(LTRIM(RTRIM(@Doctor_Notes)), '') IS NULL OR
            NULLIF(LTRIM(RTRIM(@Diagnosis)), '') IS NULL OR
            NULLIF(LTRIM(RTRIM(@Treatment_Plan)), '') IS NULL
        )
            THROW 50004, 'Rule 3 Violation: Doctor Notes, Diagnosis, and Treatment Plan are all required to Finalize a medical record.', 1;

        UPDATE dbo.Appointment
        SET Doctor_Notes = @Doctor_Notes,
            Diagnosis = @Diagnosis,
            Treatment_Plan = @Treatment_Plan,
            Record_Status = @Record_Status
        WHERE Appointment_ID = @Appointment_ID;

        IF @@ROWCOUNT = 0
            THROW 50005, 'Appointment not found.', 1;

        COMMIT TRANSACTION;
    END TRY
    BEGIN CATCH
        IF @@TRANCOUNT > 0 ROLLBACK TRANSACTION;
        THROW;
    END CATCH
END;
GO

CREATE PROCEDURE dbo.sp_CreateAtomicInvoice
    @Appointment_ID INT,
    @Service_ID INT,
    @Quantity INT,
    @Insurance_Adjustment DECIMAL(10,2),
    @Amount_Paid DECIMAL(10,2),
    @Invoice_Status VARCHAR(20)
AS
BEGIN
    SET NOCOUNT ON;
    BEGIN TRANSACTION;
    BEGIN TRY
        DECLARE @Unit_Price DECIMAL(10,2), @Total_Amount DECIMAL(10,2), @New_Invoice_ID INT, @Appt_Status VARCHAR(20);

        SELECT @Appt_Status = Status FROM dbo.Appointment WHERE Appointment_ID = @Appointment_ID;
        IF @Appt_Status IS NULL OR @Appt_Status = 'Canceled'
            THROW 50006, 'Appointment not found or is Canceled.', 1;

        IF @Quantity <= 0
            THROW 50007, 'Quantity must be greater than zero.', 1;

        -- Rule 2: Snapshot current Standard_Price into Historical_Price
        SELECT @Unit_Price = Standard_Price FROM dbo.Service_Item WHERE Service_ID = @Service_ID AND Is_Active = 1;
        IF @Unit_Price IS NULL
            THROW 50008, 'Active service item not found.', 1;

        -- Rule 4: Total_Amount = SUM(Quantity * Historical_Price)
        SET @Total_Amount = ROUND(@Quantity * @Unit_Price, 2);

        -- Rule 5: Invoice Balance Validation Rule
        IF @Invoice_Status = 'Paid' AND @Amount_Paid < (@Total_Amount - @Insurance_Adjustment)
            THROW 50009, 'Rule 5 Violation: Amount_Paid must equal or exceed Total_Amount - Insurance_Adjustment.', 1;

        INSERT INTO dbo.Invoice (Appointment_ID, Total_Amount, Insurance_Adjustment, Amount_Paid, Invoice_Status)
        VALUES (@Appointment_ID, @Total_Amount, @Insurance_Adjustment, @Amount_Paid, @Invoice_Status);

        SET @New_Invoice_ID = CAST(SCOPE_IDENTITY() AS INT);

        INSERT INTO dbo.Invoice_Line_Item (Invoice_ID, Service_ID, Quantity, Historical_Price)
        VALUES (@New_Invoice_ID, @Service_ID, @Quantity, @Unit_Price);

        UPDATE dbo.Appointment SET Status = 'Completed' WHERE Appointment_ID = @Appointment_ID;

        COMMIT TRANSACTION;
        SELECT @New_Invoice_ID AS New_Invoice_ID, @Total_Amount AS Total_Amount;
    END TRY
    BEGIN CATCH
        IF @@TRANCOUNT > 0 ROLLBACK TRANSACTION;
        THROW;
    END CATCH
END;
GO

CREATE PROCEDURE dbo.sp_SettleInvoicePayment
    @Invoice_ID INT,
    @Insurance_Adjustment DECIMAL(10,2),
    @Amount_Paid DECIMAL(10,2),
    @Invoice_Status VARCHAR(20)
AS
BEGIN
    SET NOCOUNT ON;
    BEGIN TRANSACTION;
    BEGIN TRY
        DECLARE @Total_Amount DECIMAL(10,2);
        SELECT @Total_Amount = Total_Amount FROM dbo.Invoice WHERE Invoice_ID = @Invoice_ID;
        IF @Total_Amount IS NULL
            THROW 50010, 'Invoice not found.', 1;

        -- Rule 5: Invoice Balance Validation Rule
        IF @Invoice_Status = 'Paid' AND @Amount_Paid < (@Total_Amount - @Insurance_Adjustment)
            THROW 50011, 'Rule 5 Violation: Cannot mark Paid when Amount_Paid < Total_Amount - Insurance_Adjustment.', 1;

        UPDATE dbo.Invoice
        SET Insurance_Adjustment = @Insurance_Adjustment,
            Amount_Paid = @Amount_Paid,
            Invoice_Status = @Invoice_Status
        WHERE Invoice_ID = @Invoice_ID;

        COMMIT TRANSACTION;
    END TRY
    BEGIN CATCH
        IF @@TRANCOUNT > 0 ROLLBACK TRANSACTION;
        THROW;
    END CATCH
END;
GO
