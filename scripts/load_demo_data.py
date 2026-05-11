#!/usr/bin/env python3
"""
Complete Demo Data Loader - Doctors, Patients, and Relationships

This script creates a comprehensive demo dataset including:
- Tenants (Hospitals)
- Doctors with specialties
- Patients with medical histories
- Doctor-Patient relationships
- Patient-Tenant relationships
- Diagnoses with doctor and hospital references

Usage:
    python scripts/load_demo_data.py              # Create all demo data
    python scripts/load_demo_data.py --clear      # Delete all demo data
    python scripts/load_demo_data.py --list       # List created demo data

Examples:
    # Create complete demo dataset
    python scripts/load_demo_data.py

    # Clear all demo data
    python scripts/load_demo_data.py --clear

    # List all demo data
    python scripts/load_demo_data.py --list
"""

import sys
import argparse
import uuid
from pathlib import Path
from typing import List, Dict, Any
import psycopg
from psycopg.rows import dict_row
from datetime import datetime, timedelta

# Add project root to path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

from src.solara_ds.db_guard import get_db_url
import bcrypt


# Password hashing using bcrypt
def hash_password(password: str) -> str:
    """Hash a password using bcrypt."""
    password_bytes = password.encode('utf-8')
    salt = bcrypt.gensalt()
    return bcrypt.hashpw(password_bytes, salt).decode('utf-8')


# ============================================
# Demo Data Definitions
# ============================================

DEMO_TENANTS = [
    {
        "tenant_id": "peter_mac",
        "display_name": "Peter MacCallum Cancer Centre",
        "status": "active",
        "region": "VIC"
    },
    {
        "tenant_id": "rch",
        "display_name": "Royal Children's Hospital",
        "status": "active",
        "region": "VIC"
    }
]

DEMO_DOCTORS = [
    # ===== Peter MacCallum Cancer Centre Doctors =====
    {
        "email": "emily.chen@petermac.org",
        "password": "DoctorPass123!",
        "display_name": "Dr. Emily Chen",
        "tenant_id": "peter_mac",
        "specialty": "Medical Oncology",
        "license_number": "MED12345",
        "phone": "+61-3-8559-5000"
    },
    {
        "email": "sarah.martinez@petermac.org",
        "password": "DoctorPass123!",
        "display_name": "Dr. Sarah Martinez",
        "tenant_id": "peter_mac",
        "specialty": "Radiation Oncology",
        "license_number": "MED12346",
        "phone": "+61-3-8559-5001"
    },
    {
        "email": "michael.brown@petermac.org",
        "password": "DoctorPass123!",
        "display_name": "Dr. Michael Brown",
        "tenant_id": "peter_mac",
        "specialty": "Surgical Oncology",
        "license_number": "MED12350",
        "phone": "+61-3-8559-5002"
    },
    {
        "email": "lisa.thompson@petermac.org",
        "password": "DoctorPass123!",
        "display_name": "Dr. Lisa Thompson",
        "tenant_id": "peter_mac",
        "specialty": "Palliative Care",
        "license_number": "MED12351",
        "phone": "+61-3-8559-5003"
    },

    # ===== Royal Children's Hospital Doctors =====
    {
        "email": "patricia.kumar@rch.org",
        "password": "DoctorPass123!",
        "display_name": "Dr. Patricia Kumar",
        "tenant_id": "rch",
        "specialty": "Pediatric Nephrology",
        "license_number": "MED12349",
        "phone": "+61-3-9345-5522"
    },
    {
        "email": "robert.nguyen@rch.org",
        "password": "DoctorPass123!",
        "display_name": "Dr. Robert Nguyen",
        "tenant_id": "rch",
        "specialty": "Pediatric Cardiology",
        "license_number": "MED12352",
        "phone": "+61-3-9345-5523"
    },
    {
        "email": "anna.williams@rch.org",
        "password": "DoctorPass123!",
        "display_name": "Dr. Anna Williams",
        "tenant_id": "rch",
        "specialty": "Pediatric Endocrinology",
        "license_number": "MED12353",
        "phone": "+61-3-9345-5524"
    },
    {
        "email": "david.lee@rch.org",
        "password": "DoctorPass123!",
        "display_name": "Dr. David Lee",
        "tenant_id": "rch",
        "specialty": "Pediatric Neurology",
        "license_number": "MED12354",
        "phone": "+61-3-9345-5525"
    }
]

DEMO_PATIENTS = [
    # ========== Peter MacCallum Cancer Centre Patients ==========

    # Patient 1: Sarah Johnson (Multiple hospitals - Peter Mac + RCH)
    {
        "email": "sarah.johnson@example.com",
        "password": "PatientPass123!",
        "display_name": "Sarah Johnson",
        "hospital_id": "peter_mac",
        "diagnoses": [
            {
                "diagnosis_text": "Stage II Breast Cancer (Ductal Carcinoma)",
                "symptoms": "Palpable lump in right breast, no pain, slight skin dimpling",
                "prescribed_treatment": "Lumpectomy completed. AC-T chemo regimen. Herceptin therapy planned.",
                "notes": "ER+/PR+, HER2+. Tolerating chemo well. Regular cardiac monitoring.",
                "doctor_email": "emily.chen@petermac.org",
                "tenant_id": "peter_mac",
                "diagnosis_days_ago": 120
            },
            {
                "diagnosis_text": "Chemotherapy-induced anemia",
                "symptoms": "Fatigue, pallor, shortness of breath",
                "prescribed_treatment": "Epoetin alfa injections, iron supplementation, monitor CBC weekly",
                "notes": "Hgb dropped to 9.2 g/dL. Responded well to erythropoietin therapy.",
                "doctor_email": "emily.chen@petermac.org",
                "tenant_id": "peter_mac",
                "diagnosis_days_ago": 60
            }
        ]
    },

    # Patient 2: Michael Rodriguez (Dr. Emily Chen)
    {
        "email": "michael.rodriguez@example.com",
        "password": "PatientPass123!",
        "display_name": "Michael Rodriguez",
        "hospital_id": "peter_mac",
        "diagnoses": [
            {
                "diagnosis_text": "Stage III Colon Cancer",
                "symptoms": "Change in bowel habits, blood in stool, abdominal pain, weight loss",
                "prescribed_treatment": "Surgical resection completed. FOLFOX chemotherapy protocol for 6 months.",
                "notes": "Post-operative pathology: 3/12 lymph nodes positive. CEA levels trending down.",
                "doctor_email": "emily.chen@petermac.org",
                "tenant_id": "peter_mac",
                "diagnosis_days_ago": 90
            }
        ]
    },

    # Patient 3: Robert Chen (Dr. Emily Chen)
    {
        "email": "robert.chen@example.com",
        "password": "PatientPass123!",
        "display_name": "Robert Chen",
        "hospital_id": "peter_mac",
        "diagnoses": [
            {
                "diagnosis_text": "Chronic Myeloid Leukemia (CML)",
                "symptoms": "Fatigue, night sweats, splenomegaly detected on exam",
                "prescribed_treatment": "Imatinib (Gleevec) 400mg daily. Excellent response achieved.",
                "notes": "BCR-ABL1 positive. Molecular response excellent. 3-month monitoring.",
                "doctor_email": "emily.chen@petermac.org",
                "tenant_id": "peter_mac",
                "diagnosis_days_ago": 180
            }
        ]
    },

    # Patient 4: Amanda White (Dr. Sarah Martinez - Radiation Oncology)
    {
        "email": "amanda.white@example.com",
        "password": "PatientPass123!",
        "display_name": "Amanda White",
        "hospital_id": "peter_mac",
        "diagnoses": [
            {
                "diagnosis_text": "Stage IIA Cervical Cancer",
                "symptoms": "Abnormal vaginal bleeding, pelvic pain",
                "prescribed_treatment": "Concurrent chemoradiotherapy. External beam radiation + brachytherapy.",
                "notes": "HPV 18 positive. Completed 25 fractions EBRT + 3 HDR brachytherapy sessions.",
                "doctor_email": "sarah.martinez@petermac.org",
                "tenant_id": "peter_mac",
                "diagnosis_days_ago": 75
            }
        ]
    },

    # Patient 5: Thomas Anderson (Dr. Sarah Martinez)
    {
        "email": "thomas.anderson@example.com",
        "password": "PatientPass123!",
        "display_name": "Thomas Anderson",
        "hospital_id": "peter_mac",
        "diagnoses": [
            {
                "diagnosis_text": "Prostate Cancer - Gleason 7 (3+4)",
                "symptoms": "Elevated PSA on routine screening, no urinary symptoms",
                "prescribed_treatment": "Definitive radiation therapy (IMRT) 78 Gy in 39 fractions. ADT for 6 months.",
                "notes": "PSA pre-treatment: 9.2 ng/mL. Currently on treatment, tolerating well.",
                "doctor_email": "sarah.martinez@petermac.org",
                "tenant_id": "peter_mac",
                "diagnosis_days_ago": 45
            }
        ]
    },

    # Patient 6: Jennifer Moore (Dr. Michael Brown - Surgical Oncology)
    {
        "email": "jennifer.moore@example.com",
        "password": "PatientPass123!",
        "display_name": "Jennifer Moore",
        "hospital_id": "peter_mac",
        "diagnoses": [
            {
                "diagnosis_text": "Pancreatic Adenocarcinoma - Stage II",
                "symptoms": "Jaundice, weight loss, upper abdominal pain radiating to back",
                "prescribed_treatment": "Whipple procedure completed. Adjuvant gemcitabine + capecitabine.",
                "notes": "Margins negative. Tumor 3.5cm. Recovery complicated by delayed gastric emptying.",
                "doctor_email": "michael.brown@petermac.org",
                "tenant_id": "peter_mac",
                "diagnosis_days_ago": 60
            }
        ]
    },

    # Patient 7: David Kim (Dr. Michael Brown)
    {
        "email": "david.kim@example.com",
        "password": "PatientPass123!",
        "display_name": "David Kim",
        "hospital_id": "peter_mac",
        "diagnoses": [
            {
                "diagnosis_text": "Melanoma Stage IIIB",
                "symptoms": "Enlarging pigmented lesion on back, satellite lesions",
                "prescribed_treatment": "Wide local excision + sentinel lymph node biopsy. 2 positive nodes. Adjuvant immunotherapy with pembrolizumab.",
                "notes": "BRAF wild-type. PD-L1 positive. Surgical margins clear.",
                "doctor_email": "michael.brown@petermac.org",
                "tenant_id": "peter_mac",
                "diagnosis_days_ago": 100
            }
        ]
    },

    # Patient 8: Patricia Davis (Dr. Lisa Thompson - Palliative Care + multiple hospitals)
    {
        "email": "patricia.davis@example.com",
        "password": "PatientPass123!",
        "display_name": "Patricia Davis",
        "hospital_id": "peter_mac",
        "diagnoses": [
            {
                "diagnosis_text": "Stage IV Ovarian Cancer - Palliative Care",
                "symptoms": "Severe pain, cachexia, ascites, dyspnea",
                "prescribed_treatment": "Pain management: Oxycodone ER + PRN doses. Palliative chemotherapy. Paracentesis as needed.",
                "notes": "Goals of care discussion completed. Focus on comfort. Home hospice arranged.",
                "doctor_email": "lisa.thompson@petermac.org",
                "tenant_id": "peter_mac",
                "diagnosis_days_ago": 30
            }
        ]
    },

    # Patient 9: Kevin Brown (Dr. Lisa Thompson)
    {
        "email": "kevin.brown@example.com",
        "password": "PatientPass123!",
        "display_name": "Kevin Brown",
        "hospital_id": "peter_mac",
        "diagnoses": [
            {
                "diagnosis_text": "End-stage Gastric Cancer",
                "symptoms": "Severe nausea, unable to eat, weight loss 20kg",
                "prescribed_treatment": "Symptom management. Metoclopramide, ondansetron. NG tube consideration.",
                "notes": "Patient declined further chemotherapy. Focus on quality of life.",
                "doctor_email": "lisa.thompson@petermac.org",
                "tenant_id": "peter_mac",
                "diagnosis_days_ago": 20
            }
        ]
    },

    # ========== Royal Children's Hospital Patients ==========

    # Patient 10: Emma Wilson (Dr. Patricia Kumar - Pediatric Nephrology + multiple hospitals)
    {
        "email": "emma.wilson@example.com",
        "password": "PatientPass123!",
        "display_name": "Emma Wilson",
        "hospital_id": "rch",
        "diagnoses": [
            {
                "diagnosis_text": "Chronic Kidney Disease Stage 3 (Pediatric)",
                "symptoms": "Mild proteinuria, elevated creatinine for age",
                "prescribed_treatment": "ACE inhibitor (age-appropriate dose), low-sodium diet, regular monitoring",
                "notes": "11-year-old with congenital kidney dysplasia. eGFR 55 mL/min/1.73m². Stable.",
                "doctor_email": "patricia.kumar@rch.org",
                "tenant_id": "rch",
                "diagnosis_days_ago": 365
            },
            {
                "diagnosis_text": "Anemia of chronic kidney disease",
                "symptoms": "Fatigue, pale appearance, reduced exercise tolerance",
                "prescribed_treatment": "Erythropoietin injections weekly, iron supplementation",
                "notes": "Hgb improved from 9.5 to 11.2 g/dL. Tolerating treatment well.",
                "doctor_email": "patricia.kumar@rch.org",
                "tenant_id": "rch",
                "diagnosis_days_ago": 180
            },
            {
                "diagnosis_text": "Growth delay secondary to CKD",
                "symptoms": "Height below 5th percentile for age",
                "prescribed_treatment": "Growth hormone therapy initiated. Nutritional support.",
                "notes": "Endocrine consultation. Coordinated care with Dr. Williams.",
                "doctor_email": "anna.williams@rch.org",
                "tenant_id": "rch",
                "diagnosis_days_ago": 90
            }
        ]
    },

    # Patient 11: Oliver Martinez (Dr. Patricia Kumar)
    {
        "email": "oliver.martinez@example.com",
        "password": "PatientPass123!",
        "display_name": "Oliver Martinez",
        "hospital_id": "rch",
        "diagnoses": [
            {
                "diagnosis_text": "Nephrotic Syndrome (Minimal Change Disease)",
                "symptoms": "Severe edema, proteinuria, hypoalbuminemia",
                "prescribed_treatment": "Prednisone 60mg/m²/day. Achieved remission. Tapering dose.",
                "notes": "8-year-old. First presentation. Responded excellently to steroids.",
                "doctor_email": "patricia.kumar@rch.org",
                "tenant_id": "rch",
                "diagnosis_days_ago": 60
            }
        ]
    },

    # Patient 12: Sophie Taylor (Dr. Robert Nguyen - Pediatric Cardiology)
    {
        "email": "sophie.taylor@example.com",
        "password": "PatientPass123!",
        "display_name": "Sophie Taylor",
        "hospital_id": "rch",
        "diagnoses": [
            {
                "diagnosis_text": "Tetralogy of Fallot - Post-surgical",
                "symptoms": "Cyanosis at birth, heart murmur detected",
                "prescribed_treatment": "Complete surgical repair at 6 months. Regular echocardiogram monitoring.",
                "notes": "Now 5 years old. Excellent post-op recovery. Mild pulmonary regurgitation.",
                "doctor_email": "robert.nguyen@rch.org",
                "tenant_id": "rch",
                "diagnosis_days_ago": 1460  # 4 years ago
            }
        ]
    },

    # Patient 13: Lucas Anderson (Dr. Robert Nguyen)
    {
        "email": "lucas.anderson@example.com",
        "password": "PatientPass123!",
        "display_name": "Lucas Anderson",
        "hospital_id": "rch",
        "diagnoses": [
            {
                "diagnosis_text": "Ventricular Septal Defect (VSD) - Small",
                "symptoms": "Heart murmur on routine exam, no symptoms",
                "prescribed_treatment": "Observation only. No intervention needed currently.",
                "notes": "3mm VSD. Hemodynamically insignificant. Annual follow-up.",
                "doctor_email": "robert.nguyen@rch.org",
                "tenant_id": "rch",
                "diagnosis_days_ago": 730  # 2 years ago
            }
        ]
    },

    # Patient 14: Chloe Roberts (Dr. Anna Williams - Pediatric Endocrinology + multiple hospitals)
    {
        "email": "chloe.roberts@example.com",
        "password": "PatientPass123!",
        "display_name": "Chloe Roberts",
        "hospital_id": "rch",
        "diagnoses": [
            {
                "diagnosis_text": "Type 1 Diabetes Mellitus",
                "symptoms": "Polyuria, polydipsia, weight loss, DKA at presentation",
                "prescribed_treatment": "Insulin pump therapy. Continuous glucose monitoring. Diabetes education ongoing.",
                "notes": "10-year-old. Diagnosed 2 years ago. HbA1c: 7.2%. Good glycemic control.",
                "doctor_email": "anna.williams@rch.org",
                "tenant_id": "rch",
                "diagnosis_days_ago": 730  # 2 years ago
            },
            {
                "diagnosis_text": "Diabetic Ketoacidosis (DKA) - Recent episode",
                "symptoms": "Nausea, vomiting, abdominal pain, altered consciousness",
                "prescribed_treatment": "IV fluids, insulin infusion, electrolyte correction. Resolved.",
                "notes": "Episode triggered by viral illness. Family re-educated on sick day management.",
                "doctor_email": "anna.williams@rch.org",
                "tenant_id": "rch",
                "diagnosis_days_ago": 45
            },
            {
                "diagnosis_text": "Celiac Disease (commonly associated with T1DM)",
                "symptoms": "Abdominal bloating, diarrhea, poor growth",
                "prescribed_treatment": "Strict gluten-free diet. Nutritional counseling.",
                "notes": "Diagnosed on screening. Tissue transglutaminase IgA positive. Biopsy confirmed.",
                "doctor_email": "anna.williams@rch.org",
                "tenant_id": "rch",
                "diagnosis_days_ago": 180
            }
        ]
    },

    # Patient 15: Ethan Cooper (Dr. Anna Williams)
    {
        "email": "ethan.cooper@example.com",
        "password": "PatientPass123!",
        "display_name": "Ethan Cooper",
        "hospital_id": "rch",
        "diagnoses": [
            {
                "diagnosis_text": "Growth Hormone Deficiency",
                "symptoms": "Short stature, height < 3rd percentile, delayed bone age",
                "prescribed_treatment": "Recombinant growth hormone injections daily",
                "notes": "7-year-old. Growth velocity improved significantly after 6 months treatment.",
                "doctor_email": "anna.williams@rch.org",
                "tenant_id": "rch",
                "diagnosis_days_ago": 180
            }
        ]
    },

    # Patient 16: Mia Johnson (Dr. David Lee - Pediatric Neurology)
    {
        "email": "mia.johnson@example.com",
        "password": "PatientPass123!",
        "display_name": "Mia Johnson",
        "hospital_id": "rch",
        "diagnoses": [
            {
                "diagnosis_text": "Childhood Absence Epilepsy",
                "symptoms": "Brief staring spells, impaired awareness, 10-20 episodes per day",
                "prescribed_treatment": "Ethosuximide therapy. Seizures now well-controlled (< 1 per week).",
                "notes": "9-year-old. EEG shows 3-Hz spike-and-wave. Excellent response to medication.",
                "doctor_email": "david.lee@rch.org",
                "tenant_id": "rch",
                "diagnosis_days_ago": 120
            }
        ]
    },

    # Patient 17: Noah Williams (Dr. David Lee)
    {
        "email": "noah.williams@example.com",
        "password": "PatientPass123!",
        "display_name": "Noah Williams",
        "hospital_id": "rch",
        "diagnoses": [
            {
                "diagnosis_text": "Cerebral Palsy - Spastic Diplegia",
                "symptoms": "Lower limb spasticity, toe-walking, scissoring gait",
                "prescribed_treatment": "Physiotherapy, botox injections, orthotic devices. Serial casting.",
                "notes": "6-year-old. Birth history: premature at 28 weeks. Ambulates with walker.",
                "doctor_email": "david.lee@rch.org",
                "tenant_id": "rch",
                "diagnosis_days_ago": 1825  # 5 years ago
            }
        ]
    }
]



# ============================================
# Database Functions
# ============================================

def get_db_connection():
    """Get database connection."""
    db_url = get_db_url()
    try:
        return psycopg.connect(db_url, row_factory=dict_row)
    except Exception as e:
        print(f"❌ Database connection failed: {e}")
        sys.exit(1)


def create_tenants(conn) -> Dict[str, str]:
    """Create demo tenants."""
    print("\n🏥 Creating tenants...")
    tenant_map = {}

    with conn.cursor() as cur:
        for tenant in DEMO_TENANTS:
            cur.execute(
                """
                INSERT INTO tenants (tenant_id, display_name, status, region)
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (tenant_id) DO UPDATE
                SET display_name = EXCLUDED.display_name,
                    status = EXCLUDED.status,
                    region = EXCLUDED.region
                RETURNING tenant_id
                """,
                (tenant["tenant_id"], tenant["display_name"],
                 tenant["status"], tenant["region"])
            )
            result = cur.fetchone()
            tenant_map[tenant["tenant_id"]] = tenant["display_name"]
            print(f"   ✅ {tenant['display_name']} ({tenant['tenant_id']})")

    conn.commit()
    return tenant_map


def create_doctors(conn) -> Dict[str, Dict]:
    """Create demo doctors."""
    print("\n👨‍⚕️ Creating doctors...")
    doctor_map = {}

    with conn.cursor() as cur:
        for doctor in DEMO_DOCTORS:
            password_hash = hash_password(doctor["password"])

            try:
                cur.execute(
                    """
                    INSERT INTO doctors (email, password_hash, display_name, tenant_id,
                                        specialty, license_number, phone)
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                    RETURNING doctor_id, email, display_name, tenant_id, specialty
                    """,
                    (doctor["email"], password_hash, doctor["display_name"],
                     doctor["tenant_id"], doctor["specialty"],
                     doctor["license_number"], doctor["phone"])
                )
                result = cur.fetchone()
                doctor_map[doctor["email"]] = {
                    "doctor_id": str(result["doctor_id"]),
                    "display_name": result["display_name"],
                    "tenant_id": result["tenant_id"],
                    "specialty": result["specialty"]
                }
                print(f"   ✅ {result['display_name']} - {result['specialty']} @ {result['tenant_id']}")
            except psycopg.errors.UniqueViolation:
                conn.rollback()
                # Get existing doctor
                cur.execute(
                    "SELECT doctor_id, display_name, tenant_id, specialty FROM doctors WHERE email = %s",
                    (doctor["email"],)
                )
                result = cur.fetchone()
                doctor_map[doctor["email"]] = {
                    "doctor_id": str(result["doctor_id"]),
                    "display_name": result["display_name"],
                    "tenant_id": result["tenant_id"],
                    "specialty": result["specialty"]
                }
                print(f"   ⚠️  {result['display_name']} already exists")

    conn.commit()
    return doctor_map


def create_patients(conn, doctor_map: Dict) -> Dict[str, Dict]:
    """Create demo patients with diagnoses."""
    print("\n👥 Creating patients...")
    patient_map = {}

    with conn.cursor() as cur:
        for patient in DEMO_PATIENTS:
            password_hash = hash_password(patient["password"])

            try:
                # Create patient
                cur.execute(
                    """
                    INSERT INTO users (email, password_hash, display_name, hospital_id)
                    VALUES (%s, %s, %s, %s)
                    RETURNING user_id, email, display_name, hospital_id
                    """,
                    (patient["email"], password_hash, patient["display_name"],
                     patient["hospital_id"])
                )
                user = cur.fetchone()
                patient_id = str(user["user_id"])
                patient_map[patient["email"]] = {
                    "patient_id": patient_id,
                    "display_name": user["display_name"],
                    "hospital_id": user["hospital_id"]
                }

                print(f"   ✅ {user['display_name']} ({user['email']})")

                # Create diagnoses
                diagnosis_count = 0
                hospitals_visited = set()
                for diagnosis in patient["diagnoses"]:
                    doctor_email = diagnosis.get("doctor_email")
                    doctor_info = doctor_map.get(doctor_email)
                    doctor_id = doctor_info["doctor_id"] if doctor_info else None
                    tenant_id = diagnosis.get("tenant_id")

                    # Track hospitals for this patient
                    if tenant_id:
                        hospitals_visited.add(tenant_id)

                    # Use custom days_ago if provided, otherwise default to 30 days
                    days_ago = diagnosis.get("diagnosis_days_ago", 30)
                    diagnosis_date = datetime.now() - timedelta(days=days_ago)

                    cur.execute(
                        """
                        INSERT INTO diagnosis (
                            user_id, diagnosis_text, symptoms, prescribed_treatment,
                            notes, created_by, doctor_id, tenant_id, diagnosis_date
                        )
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                        RETURNING diagnosis_id
                        """,
                        (
                            patient_id,
                            diagnosis["diagnosis_text"],
                            diagnosis.get("symptoms"),
                            diagnosis.get("prescribed_treatment"),
                            diagnosis.get("notes"),
                            doctor_info["display_name"] if doctor_info else None,
                            doctor_id,
                            tenant_id,
                            diagnosis_date
                        )
                    )
                    diagnosis_count += 1

                # Show if patient visited multiple hospitals
                if len(hospitals_visited) > 1:
                    print(f"      📋 {diagnosis_count} diagnosis record(s) across {len(hospitals_visited)} hospitals: {', '.join(hospitals_visited)}")
                else:
                    print(f"      📋 {diagnosis_count} diagnosis record(s)")

            except psycopg.errors.UniqueViolation:
                conn.rollback()
                cur.execute(
                    "SELECT user_id, display_name, hospital_id FROM users WHERE email = %s",
                    (patient["email"],)
                )
                user = cur.fetchone()
                patient_map[patient["email"]] = {
                    "patient_id": str(user["user_id"]),
                    "display_name": user["display_name"],
                    "hospital_id": user["hospital_id"]
                }
                print(f"   ⚠️  {user['display_name']} already exists")

    conn.commit()
    return patient_map


def create_relationships(conn, doctor_map: Dict, patient_map: Dict):
    """Create doctor-patient and patient-tenant relationships."""
    print("\n🔗 Creating relationships...")

    with conn.cursor() as cur:
        for patient_data in DEMO_PATIENTS:
            patient_email = patient_data["email"]
            patient_info = patient_map.get(patient_email)

            if not patient_info:
                continue

            patient_id = patient_info["patient_id"]
            primary_hospital = patient_info["hospital_id"]

            # Track hospitals this patient has visited
            hospitals_visited = set()
            hospitals_visited.add(primary_hospital)

            # Collect all hospitals from diagnoses
            for diagnosis in patient_data["diagnoses"]:
                tenant_id = diagnosis.get("tenant_id")
                if tenant_id:
                    hospitals_visited.add(tenant_id)

            # Create patient-tenant relationships for all visited hospitals
            for hospital_id in hospitals_visited:
                try:
                    status = "active" if hospital_id == primary_hospital else "active"
                    cur.execute(
                        """
                        INSERT INTO patient_tenant (patient_id, tenant_id, medical_record_number, status)
                        VALUES (%s, %s, %s, %s)
                        ON CONFLICT (patient_id, tenant_id) DO NOTHING
                        """,
                        (patient_id, hospital_id, f"MRN-{hospital_id.upper()}-{patient_id[:8]}", status)
                    )
                except Exception as e:
                    pass  # Already exists

            if len(hospitals_visited) > 1:
                print(f"   ✅ {patient_info['display_name']} ↔ {len(hospitals_visited)} hospitals: {', '.join(sorted(hospitals_visited))}")
            else:
                print(f"   ✅ {patient_info['display_name']} ↔ {primary_hospital}")

            # Create doctor-patient relationships based on diagnoses
            for diagnosis in patient_data["diagnoses"]:
                doctor_email = diagnosis.get("doctor_email")
                if doctor_email and doctor_email in doctor_map:
                    doctor_info = doctor_map[doctor_email]
                    tenant_id = diagnosis.get("tenant_id", primary_hospital)

                    try:
                        cur.execute(
                            """
                            INSERT INTO doctor_patient (doctor_id, patient_id, tenant_id, relationship_type)
                            VALUES (%s, %s, %s, 'primary')
                            ON CONFLICT (doctor_id, patient_id, tenant_id, relationship_type) DO NOTHING
                            """,
                            (doctor_info["doctor_id"], patient_id, tenant_id)
                        )
                        print(f"      👨‍⚕️ {doctor_info['display_name']} → {patient_info['display_name']} @ {tenant_id}")
                    except Exception as e:
                        pass  # Already exists

            # Handle transfer history
            if "transfer_history" in patient_data:
                for transfer in patient_data["transfer_history"]:
                    from_tenant = transfer["from_tenant"]
                    to_tenant = transfer["to_tenant"]
                    prev_doctor_email = transfer.get("previous_doctor")

                    # Create patient-tenant for previous hospital
                    try:
                        cur.execute(
                            """
                            INSERT INTO patient_tenant (patient_id, tenant_id, status, notes)
                            VALUES (%s, %s, 'transferred', %s)
                            ON CONFLICT (patient_id, tenant_id) DO NOTHING
                            """,
                            (patient_id, from_tenant, transfer.get("reason"))
                        )
                        print(f"   ✅ {patient_info['display_name']} transferred: {from_tenant} → {to_tenant}")
                    except Exception as e:
                        print(f"   ⚠️  Transfer relationship error: {e}")

                    # Create historical doctor-patient relationship
                    if prev_doctor_email and prev_doctor_email in doctor_map:
                        prev_doctor = doctor_map[prev_doctor_email]
                        try:
                            cur.execute(
                                """
                                INSERT INTO doctor_patient (doctor_id, patient_id, tenant_id,
                                                           relationship_type, status, end_date)
                                VALUES (%s, %s, %s, 'transferred', 'inactive', %s)
                                ON CONFLICT (doctor_id, patient_id, tenant_id, relationship_type) DO NOTHING
                                """,
                                (prev_doctor["doctor_id"], patient_id, from_tenant,
                                 datetime.now() - timedelta(days=60))
                            )
                        except Exception as e:
                            print(f"   ⚠️  Historical relationship error: {e}")

    conn.commit()


def clear_demo_data(conn):
    """Clear all demo data."""
    print("\n🗑️  Clearing demo data...")

    with conn.cursor() as cur:
        # Get demo emails
        demo_patient_emails = [p["email"] for p in DEMO_PATIENTS]
        demo_doctor_emails = [d["email"] for d in DEMO_DOCTORS]
        demo_tenant_ids = [t["tenant_id"] for t in DEMO_TENANTS]

        # Delete in reverse order of dependencies
        print("   Deleting relationships...")
        cur.execute("DELETE FROM doctor_patient WHERE patient_id IN (SELECT user_id FROM users WHERE email = ANY(%s))",
                   (demo_patient_emails,))
        cur.execute("DELETE FROM patient_tenant WHERE patient_id IN (SELECT user_id FROM users WHERE email = ANY(%s))",
                   (demo_patient_emails,))

        print("   Deleting diagnoses...")
        cur.execute("DELETE FROM diagnosis WHERE user_id IN (SELECT user_id FROM users WHERE email = ANY(%s))",
                   (demo_patient_emails,))

        print("   Deleting patients...")
        cur.execute("DELETE FROM users WHERE email = ANY(%s) RETURNING email", (demo_patient_emails,))
        deleted_patients = cur.fetchall()

        print("   Deleting doctors...")
        cur.execute("DELETE FROM doctors WHERE email = ANY(%s) RETURNING email", (demo_doctor_emails,))
        deleted_doctors = cur.fetchall()

        # Note: We don't delete tenants as they might be used by other data

        conn.commit()
        print(f"   ✅ Deleted {len(deleted_patients)} patients, {len(deleted_doctors)} doctors")


def list_demo_data(conn):
    """List all demo data."""
    print("\n📋 Demo Data Summary\n")

    with conn.cursor() as cur:
        # List tenants
        cur.execute("SELECT * FROM tenants WHERE tenant_id = ANY(%s)",
                   ([t["tenant_id"] for t in DEMO_TENANTS],))
        tenants = cur.fetchall()
        print(f"🏥 Tenants ({len(tenants)}):")
        for t in tenants:
            print(f"   {t['display_name']} ({t['tenant_id']}) - {t['status']}")

        # List doctors
        demo_doctor_emails = [d["email"] for d in DEMO_DOCTORS]
        cur.execute(
            """
            SELECT d.*, COUNT(dp.patient_id) as patient_count
            FROM doctors d
            LEFT JOIN doctor_patient dp ON d.doctor_id = dp.doctor_id AND dp.status = 'active'
            WHERE d.email = ANY(%s)
            GROUP BY d.doctor_id
            ORDER BY d.display_name
            """,
            (demo_doctor_emails,)
        )
        doctors = cur.fetchall()
        print(f"\n👨‍⚕️ Doctors ({len(doctors)}):")
        for d in doctors:
            print(f"   {d['display_name']} - {d['specialty']} @ {d['tenant_id']}")
            print(f"      Email: {d['email']} | Patients: {d['patient_count']}")

        # List patients
        demo_patient_emails = [p["email"] for p in DEMO_PATIENTS]
        cur.execute(
            """
            SELECT u.*, COUNT(d.diagnosis_id) as diagnosis_count,
                   COUNT(DISTINCT dp.doctor_id) as doctor_count
            FROM users u
            LEFT JOIN diagnosis d ON u.user_id = d.user_id
            LEFT JOIN doctor_patient dp ON u.user_id = dp.patient_id AND dp.status = 'active'
            WHERE u.email = ANY(%s)
            GROUP BY u.user_id
            ORDER BY u.display_name
            """,
            (demo_patient_emails,)
        )
        patients = cur.fetchall()
        print(f"\n👥 Patients ({len(patients)}):")
        for p in patients:
            print(f"   {p['display_name']} ({p['email']})")
            print(f"      Primary Hospital: {p['hospital_id']} | Diagnoses: {p['diagnosis_count']} | Doctors: {p['doctor_count']}")


def main():
    parser = argparse.ArgumentParser(
        description="Load complete demo data (doctors, patients, relationships) for testing"
    )
    parser.add_argument(
        "--clear",
        action="store_true",
        help="Delete all demo data"
    )
    parser.add_argument(
        "--list",
        action="store_true",
        help="List all demo data"
    )

    args = parser.parse_args()

    # Get database connection
    conn = get_db_connection()

    try:
        if args.clear:
            clear_demo_data(conn)
        elif args.list:
            list_demo_data(conn)
        else:
            print("=" * 60)
            print("Creating Complete Demo Dataset")
            print("=" * 60)

            # Create data in correct order
            tenant_map = create_tenants(conn)
            doctor_map = create_doctors(conn)
            patient_map = create_patients(conn, doctor_map)
            create_relationships(conn, doctor_map, patient_map)

            print("\n" + "=" * 60)
            print("✅ Demo data created successfully!")
            print("=" * 60)

            print("\n📝 Login Credentials:")
            print("\n👨‍⚕️ Doctors:")
            for doctor in DEMO_DOCTORS[:3]:
                print(f"   Email: {doctor['email']}")
                print(f"   Password: DoctorPass123!")
                print(f"   Specialty: {doctor['specialty']}\n")

            print("👥 Patients:")
            for patient in DEMO_PATIENTS[:4]:
                print(f"   Email: {patient['email']}")
                print(f"   Password: PatientPass123!")
                if patient.get("multiple_hospitals"):
                    hospitals = set(d.get("tenant_id") for d in patient["diagnoses"] if d.get("tenant_id"))
                    print(f"   🏥 Multiple Hospitals: {', '.join(sorted(hospitals))}")
                print()

            print("\n🔍 Key Testing Scenarios:")
            print("\n1️⃣  Patient with Hospitals (Sarah Johnson):")
            print("   - Diagnosed with diabetes at Peter Mac by Dr. Emily Chen")
            print("   - Has diagnoses from 2 different doctors at 2 hospitals")

            print("\n2️⃣  Patient with Hospitals (Jennifer Lee):")
            print("   - Kidney consult at RCH by Dr. Patricia Kumar")
            print("   - Cross-hospital care coordination")

            print("\n3️⃣  Patient with Hospitals (David Martinez):")
            print("   - Kidney disease at RCH by Dr. Patricia Kumar")
            print("   - 4 diagnoses across 2 hospitals")

            print("\n💡 Quick Tests:")
            print("   # List all demo data")
            print("   python scripts/load_demo_data.py --list")
            print()
            print("   # Doctor login")
            print("   curl -X POST http://localhost:8000/ai/doctors/login \\")
            print('     -H "Content-Type: application/json" \\')
            print('     -d \'{"email": "emily.chen@petermac.org", "password": "DoctorPass123!"}\'')
            print()
            print("   # Patient login")
            print("   curl -X POST http://localhost:8000/ai/users/login \\")
            print('     -H "Content-Type: application/json" \\')
            print('     -d \'{"email": "sarah.johnson@example.com", "password": "PatientPass123!"}\'')

    finally:
        conn.close()


if __name__ == "__main__":
    main()
