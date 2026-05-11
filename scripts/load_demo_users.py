#!/usr/bin/env python3
"""
Demo User Data Loader for DS325

This script creates demo patient accounts with pre-populated diagnosis and symptom data.
Useful for testing and development of personalized chatbot features.

Usage:
    python scripts/load_demo_users.py              # Create demo users
    python scripts/load_demo_users.py --clear      # Delete demo users
    python scripts/load_demo_users.py --list       # List created demo users
    python scripts/load_demo_users.py --tenant HOSPITAL_A  # Specify tenant

Examples:
    # Create demo users in default tenant
    python scripts/load_demo_users.py

    # Clear all demo users
    python scripts/load_demo_users.py --clear

    # Create demo users in specific hospital
    python scripts/load_demo_users.py --tenant HOSPITAL_B
"""

import sys
import argparse
import uuid
from pathlib import Path
from typing import List, Dict, Any
import psycopg
from psycopg.rows import dict_row

# Add project root to path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

from src.solara_ds.db_guard import get_db_url
import bcrypt

# Password hashing using bcrypt directly (more compatible than passlib)
def hash_password(password: str) -> str:
    """Hash a password using bcrypt."""
    password_bytes = password.encode('utf-8')
    salt = bcrypt.gensalt()
    return bcrypt.hashpw(password_bytes, salt).decode('utf-8')

# Demo patient profiles with realistic medical data
DEMO_PATIENTS = [
    {
        "email": "demo_patient1@example.com",
        "password": "DemoPass123!",
        "display_name": "Sarah Johnson",
        "diagnoses": [
            {
                "diagnosis_text": "Type 2 Diabetes Mellitus",
                "symptoms": "Increased thirst, frequent urination, unexplained weight loss, fatigue, blurred vision",
                "prescribed_treatment": "Metformin 500mg twice daily, lifestyle modifications (diet and exercise), regular blood glucose monitoring",
                "notes": "HbA1c: 7.8% (target <7%). Recommended follow-up in 3 months. Patient educated on hypoglycemia symptoms and management.",
                "created_by": "Dr. Emily Chen"
            },
            {
                "diagnosis_text": "Essential Hypertension",
                "symptoms": "Occasional headaches, no other symptoms",
                "prescribed_treatment": "Amlodipine 5mg once daily, low-sodium diet, regular BP monitoring at home",
                "notes": "BP at diagnosis: 145/92 mmHg. Target: <130/80 mmHg. Good medication compliance.",
                "created_by": "Dr. Emily Chen"
            }
        ]
    },
    {
        "email": "demo_patient2@example.com",
        "password": "DemoPass123!",
        "display_name": "Michael Rodriguez",
        "diagnoses": [
            {
                "diagnosis_text": "Invasive Ductal Carcinoma (Breast Cancer) - Stage IIA",
                "symptoms": "Palpable mass in left breast, no pain, no nipple discharge",
                "prescribed_treatment": "Lumpectomy completed 4/2025. Currently receiving adjuvant chemotherapy (AC-T regimen: 4 cycles Doxorubicin/Cyclophosphamide followed by 12 weekly Paclitaxel). Radiation therapy to follow.",
                "notes": "ER/PR positive, HER2 negative. Genetic testing negative for BRCA mutations. Tolerating chemotherapy with manageable side effects (nausea, fatigue). On anti-emetics and G-CSF support.",
                "created_by": "Dr. Sarah Martinez, Oncology"
            },
            {
                "diagnosis_text": "Chemotherapy-Induced Nausea and Vomiting (CINV)",
                "symptoms": "Nausea starting 24-48h post-chemotherapy, occasional vomiting",
                "prescribed_treatment": "Ondansetron 8mg every 8 hours as needed, Dexamethasone 8mg daily, Olanzapine 5mg at bedtime",
                "notes": "CINV well-controlled with current regimen. Patient advised to take antiemetics prophylactically before meals.",
                "created_by": "Dr. Sarah Martinez, Oncology"
            }
        ]
    },
    {
        "email": "demo_patient3@example.com",
        "password": "DemoPass123!",
        "display_name": "Robert Thompson",
        "diagnoses": [
            {
                "diagnosis_text": "Chronic Obstructive Pulmonary Disease (COPD) - GOLD Stage 2 (Moderate)",
                "symptoms": "Chronic cough with sputum production, dyspnea on exertion, wheezing",
                "prescribed_treatment": "Tiotropium/Olodaterol inhaler (Stiolto) 2 puffs daily, Albuterol inhaler PRN for acute symptoms, annual influenza vaccination, pneumococcal vaccination completed",
                "notes": "FEV1: 65% predicted. 45 pack-year smoking history - quit 2 years ago. Pulmonary rehab referral placed. Advised on proper inhaler technique.",
                "created_by": "Dr. James Wilson, Pulmonology"
            },
            {
                "diagnosis_text": "Tobacco Use Disorder, In Sustained Remission",
                "symptoms": "None - quit smoking 2 years ago",
                "prescribed_treatment": "Behavioral support, nicotine replacement therapy discontinued after 6 months",
                "notes": "Patient successfully quit smoking 2 years ago. Continues to use support group resources. Encouraged continued abstinence.",
                "created_by": "Dr. James Wilson, Pulmonology"
            }
        ]
    },
    {
        "email": "demo_patient4@example.com",
        "password": "DemoPass123!",
        "display_name": "Jennifer Lee",
        "diagnoses": [
            {
                "diagnosis_text": "Relapsing-Remitting Multiple Sclerosis (RRMS)",
                "symptoms": "Episodes of optic neuritis (vision loss), numbness and tingling in extremities, fatigue, balance difficulties",
                "prescribed_treatment": "Ocrelizumab (Ocrevus) IV infusion 600mg every 6 months, Modafinil 200mg daily for fatigue, physical therapy twice weekly",
                "notes": "Diagnosed 3 years ago after MRI showing demyelinating lesions. Last relapse 8 months ago. MRI stable on current DMT. Vitamin D 2000 IU daily. Next Ocrevus infusion scheduled 8/2025.",
                "created_by": "Dr. Amanda Foster, Neurology"
            },
            {
                "diagnosis_text": "MS-Related Fatigue",
                "symptoms": "Severe fatigue limiting daily activities, worse in afternoon",
                "prescribed_treatment": "Modafinil 200mg AM, energy conservation techniques, planned rest periods",
                "notes": "Fatigue significantly improved with Modafinil. Patient educated on pacing activities and heat sensitivity management.",
                "created_by": "Dr. Amanda Foster, Neurology"
            }
        ]
    },
    {
        "email": "demo_patient5@example.com",
        "password": "DemoPass123!",
        "display_name": "David Martinez",
        "diagnoses": [
            {
                "diagnosis_text": "Chronic Kidney Disease (CKD) Stage 3b",
                "symptoms": "Usually asymptomatic, mild fatigue",
                "prescribed_treatment": "ACE inhibitor (Lisinopril 20mg daily) for renal protection, low-protein diet, avoid NSAIDs, regular monitoring of kidney function and electrolytes",
                "notes": "eGFR: 38 mL/min/1.73m². Etiology: diabetic nephropathy. Stable kidney function over past year. Nephrology follow-up every 6 months. Patient educated on CKD progression prevention.",
                "created_by": "Dr. Patricia Kumar, Nephrology"
            },
            {
                "diagnosis_text": "Type 2 Diabetes Mellitus with Diabetic Nephropathy",
                "symptoms": "Polyuria, mild peripheral neuropathy (numbness in feet)",
                "prescribed_treatment": "Insulin glargine 24 units at bedtime, Insulin lispro sliding scale with meals, Metformin 1000mg twice daily (dose adjusted for CKD)",
                "notes": "HbA1c: 7.2% (improved from 8.5% six months ago). Tight glycemic control essential for CKD management. Annual diabetic eye exam scheduled. Foot care education provided.",
                "created_by": "Dr. Patricia Kumar, Nephrology"
            },
            {
                "diagnosis_text": "Secondary Hyperparathyroidism due to CKD",
                "symptoms": "Asymptomatic",
                "prescribed_treatment": "Calcitriol 0.25mcg daily, calcium carbonate 500mg with meals, phosphate binders",
                "notes": "PTH: 120 pg/mL (mildly elevated). Calcium and phosphorus levels within target range. Bone density scan scheduled.",
                "created_by": "Dr. Patricia Kumar, Nephrology"
            }
        ]
    }
]


def get_db_connection():
    """Get database connection."""
    db_url = get_db_url()
    try:
        return psycopg.connect(db_url, row_factory=dict_row)
    except Exception as e:
        print(f"❌ Database connection failed: {e}")
        sys.exit(1)


def ensure_tenant_exists(conn, tenant_id: str) -> bool:
    """Ensure tenant exists in database."""
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT 1 FROM tenants WHERE tenant_id = %s",
                (tenant_id,)
            )
            if cur.fetchone():
                return True

            # Create tenant if it doesn't exist
            cur.execute(
                """
                INSERT INTO tenants (tenant_id, display_name, status)
                VALUES (%s, %s, %s)
                ON CONFLICT (tenant_id) DO NOTHING
                """,
                (tenant_id, f"Demo {tenant_id}", "active")
            )
            conn.commit()
            print(f"✅ Created tenant: {tenant_id}")
            return True
    except Exception as e:
        print(f"❌ Error ensuring tenant exists: {e}")
        return False


def create_demo_user(conn, patient_data: Dict[str, Any], tenant_id: str = None) -> bool:
    """Create a single demo user with diagnosis data."""
    try:
        # Hash password
        password_hash = hash_password(patient_data["password"])

        with conn.cursor() as cur:
            # Insert user
            cur.execute(
                """
                INSERT INTO users (email, password_hash, display_name, hospital_id)
                VALUES (%s, %s, %s, %s)
                RETURNING user_id, email, display_name
                """,
                (
                    patient_data["email"],
                    password_hash,
                    patient_data["display_name"],
                    tenant_id
                )
            )
            user = cur.fetchone()
            user_id = user["user_id"]

            # Insert diagnosis records
            diagnosis_count = 0
            for diagnosis in patient_data["diagnoses"]:
                cur.execute(
                    """
                    INSERT INTO diagnosis (
                        user_id, diagnosis_text, symptoms,
                        prescribed_treatment, notes, created_by
                    )
                    VALUES (%s, %s, %s, %s, %s, %s)
                    RETURNING diagnosis_id
                    """,
                    (
                        user_id,
                        diagnosis.get("diagnosis_text"),
                        diagnosis.get("symptoms"),
                        diagnosis.get("prescribed_treatment"),
                        diagnosis.get("notes"),
                        diagnosis.get("created_by")
                    )
                )
                diagnosis_count += 1

            conn.commit()
            print(f"✅ Created user: {user['display_name']} ({user['email']}) with {diagnosis_count} diagnosis records")
            return True

    except psycopg.errors.UniqueViolation:
        conn.rollback()
        print(f"⚠️  User already exists: {patient_data['email']}")
        return False
    except Exception as e:
        conn.rollback()
        print(f"❌ Error creating user {patient_data['email']}: {e}")
        return False


def clear_demo_users(conn):
    """Delete all demo users and their diagnosis records."""
    try:
        with conn.cursor() as cur:
            # Get list of demo user emails
            demo_emails = [p["email"] for p in DEMO_PATIENTS]

            # Delete users (diagnosis records will cascade)
            cur.execute(
                "DELETE FROM users WHERE email = ANY(%s) RETURNING user_id, email, display_name",
                (demo_emails,)
            )
            deleted_users = cur.fetchall()

            conn.commit()

            if deleted_users:
                print(f"✅ Deleted {len(deleted_users)} demo users:")
                for user in deleted_users:
                    print(f"   - {user['display_name']} ({user['email']})")
            else:
                print("ℹ️  No demo users found to delete")

    except Exception as e:
        conn.rollback()
        print(f"❌ Error clearing demo users: {e}")


def list_demo_users(conn):
    """List all demo users and their diagnosis counts."""
    try:
        with conn.cursor() as cur:
            demo_emails = [p["email"] for p in DEMO_PATIENTS]

            cur.execute(
                """
                SELECT
                    u.user_id, u.email, u.display_name, u.hospital_id, u.created_at,
                    COUNT(d.diagnosis_id) as diagnosis_count
                FROM users u
                LEFT JOIN diagnosis d ON u.user_id = d.user_id
                WHERE u.email = ANY(%s)
                GROUP BY u.user_id, u.email, u.display_name, u.hospital_id, u.created_at
                ORDER BY u.created_at DESC
                """,
                (demo_emails,)
            )
            users = cur.fetchall()

            if users:
                print(f"\n📋 Found {len(users)} demo users:\n")
                for user in users:
                    print(f"👤 {user['display_name']}")
                    print(f"   Email: {user['email']}")
                    print(f"   User ID: {user['user_id']}")
                    print(f"   Hospital: {user['hospital_id'] or 'None'}")
                    print(f"   Diagnoses: {user['diagnosis_count']}")
                    print(f"   Created: {user['created_at']}")
                    print()
            else:
                print("ℹ️  No demo users found in database")

    except Exception as e:
        print(f"❌ Error listing demo users: {e}")


def main():
    parser = argparse.ArgumentParser(
        description="Load demo users with pre-populated diagnosis data for DS325 testing"
    )
    parser.add_argument(
        "--clear",
        action="store_true",
        help="Delete all demo users and their data"
    )
    parser.add_argument(
        "--list",
        action="store_true",
        help="List all demo users in the database"
    )
    parser.add_argument(
        "--tenant",
        type=str,
        default=None,
        help="Tenant/Hospital ID to assign demo users to (optional)"
    )

    args = parser.parse_args()

    # Get database connection
    conn = get_db_connection()

    try:
        if args.clear:
            print("🗑️  Clearing demo users...")
            clear_demo_users(conn)
        elif args.list:
            list_demo_users(conn)
        else:
            print("👥 Creating demo users...")
            print(f"   Tenant: {args.tenant or 'None (default)'}\n")

            # Ensure tenant exists if specified
            if args.tenant and not ensure_tenant_exists(conn, args.tenant):
                print(f"❌ Failed to ensure tenant {args.tenant} exists")
                return

            # Create demo users
            success_count = 0
            for patient in DEMO_PATIENTS:
                if create_demo_user(conn, patient, args.tenant):
                    success_count += 1

            print(f"\n✅ Successfully created {success_count}/{len(DEMO_PATIENTS)} demo users")
            print("\n📝 Demo Users:")
            print("   Email: demo_patient[1-5]@example.com")
            print("   Password: DemoPass123!")
            print("\n💡 Test with:")
            print("   python manual_test_auth.py")
            print("   or use POST /ai/users/login with demo credentials")

    finally:
        conn.close()


if __name__ == "__main__":
    main()
