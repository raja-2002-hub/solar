#!/usr/bin/env python3
"""
Quick diagnostic script to check patient data integrity for frontend display.

Usage:
    python scripts/diagnose_patient_data.py sarah.johnson@example.com
"""

import sys
from pathlib import Path
import psycopg
from psycopg.rows import dict_row

# Add project root to path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

from src.solara_ds.db_guard import get_db_url


def diagnose_patient(email: str):
    """Diagnose patient data issues."""
    db_url = get_db_url()
    conn = psycopg.connect(db_url, row_factory=dict_row)

    print(f"\n{'='*60}")
    print(f"Diagnosing Patient Data: {email}")
    print(f"{'='*60}\n")

    try:
        with conn.cursor() as cur:
            # 1. Check user record
            print("1️⃣  Checking User Record...")
            cur.execute(
                "SELECT user_id, email, display_name, hospital_id, created_at FROM users WHERE email = %s",
                (email,)
            )
            user = cur.fetchone()

            if not user:
                print(f"   ❌ User not found: {email}")
                return

            print(f"   ✅ User found: {user['display_name']}")
            print(f"      User ID: {user['user_id']}")
            print(f"      Hospital ID: {user['hospital_id'] or '❌ NULL'}")

            if not user['hospital_id']:
                print(f"      ⚠️  WARNING: hospital_id is NULL! This should be set.")

            user_id = user['user_id']

            # 2. Check primary hospital exists
            if user['hospital_id']:
                print(f"\n2️⃣  Checking Primary Hospital...")
                cur.execute(
                    "SELECT tenant_id, display_name, region, status FROM tenants WHERE tenant_id = %s",
                    (user['hospital_id'],)
                )
                hospital = cur.fetchone()

                if hospital:
                    print(f"   ✅ Primary hospital found: {hospital['display_name']}")
                    print(f"      Region: {hospital['region']}, Status: {hospital['status']}")
                else:
                    print(f"   ❌ Primary hospital NOT found: {user['hospital_id']}")
            else:
                print(f"\n2️⃣  Skipping Primary Hospital Check (hospital_id is NULL)")

            # 3. Check diagnoses
            print(f"\n3️⃣  Checking Diagnoses...")
            cur.execute(
                """
                SELECT diagnosis_id, diagnosis_text, tenant_id, doctor_id,
                       diagnosis_date, created_at, created_by
                FROM diagnosis
                WHERE user_id = %s
                ORDER BY COALESCE(diagnosis_date, created_at) DESC
                """,
                (user_id,)
            )
            diagnoses = cur.fetchall()

            if not diagnoses:
                print(f"   ⚠️  No diagnoses found for this patient")
            else:
                print(f"   ✅ Found {len(diagnoses)} diagnosis records:\n")

                issues_found = False
                for i, diag in enumerate(diagnoses, 1):
                    print(f"   [{i}] {diag['diagnosis_text']}")

                    # Check tenant_id
                    if diag['tenant_id']:
                        # Verify tenant exists
                        cur.execute(
                            "SELECT display_name FROM tenants WHERE tenant_id = %s",
                            (diag['tenant_id'],)
                        )
                        tenant = cur.fetchone()
                        if tenant:
                            print(f"       ✅ Hospital: {tenant['display_name']} ({diag['tenant_id']})")
                        else:
                            print(f"       ❌ Hospital: {diag['tenant_id']} (NOT FOUND IN DATABASE)")
                            issues_found = True
                    else:
                        print(f"       ❌ Hospital: NULL (MISSING)")
                        issues_found = True

                    # Check doctor_id
                    if diag['doctor_id']:
                        cur.execute(
                            "SELECT display_name, specialty FROM doctors WHERE doctor_id = %s",
                            (diag['doctor_id'],)
                        )
                        doctor = cur.fetchone()
                        if doctor:
                            print(f"       ✅ Doctor: {doctor['display_name']} ({doctor['specialty']})")
                        else:
                            print(f"       ❌ Doctor ID exists but doctor NOT FOUND: {diag['doctor_id']}")
                            issues_found = True
                    else:
                        if diag['created_by']:
                            print(f"       ⚠️  Doctor ID: NULL (but created_by: {diag['created_by']})")
                        else:
                            print(f"       ⚠️  Doctor ID: NULL")

                    # Check diagnosis_date
                    if diag['diagnosis_date']:
                        print(f"       ✅ Date: {diag['diagnosis_date'].strftime('%Y-%m-%d')}")
                    else:
                        print(f"       ⚠️  Diagnosis Date: NULL (using created_at: {diag['created_at'].strftime('%Y-%m-%d')})")

                    print()

                if issues_found:
                    print(f"   ⚠️  ISSUES FOUND: Some diagnoses are missing tenant_id or doctor_id")

            # 4. Count by hospital
            if diagnoses:
                print(f"4️⃣  Diagnosis Distribution by Hospital...")
                cur.execute(
                    """
                    SELECT
                        COALESCE(d.tenant_id, 'NULL') as hospital,
                        COUNT(*) as count,
                        t.display_name
                    FROM diagnosis d
                    LEFT JOIN tenants t ON d.tenant_id = t.tenant_id
                    WHERE d.user_id = %s
                    GROUP BY d.tenant_id, t.display_name
                    ORDER BY count DESC
                    """,
                    (user_id,)
                )
                distribution = cur.fetchall()

                for row in distribution:
                    hospital_name = row['display_name'] or row['hospital']
                    count = row['count']
                    is_primary = row['hospital'] == user['hospital_id']
                    marker = "👑 PRIMARY" if is_primary else ""

                    if row['hospital'] == 'NULL':
                        print(f"   ❌ {hospital_name}: {count} diagnoses {marker}")
                    else:
                        print(f"   ✅ {hospital_name}: {count} diagnoses {marker}")

            # 5. Check doctor-patient relationships
            print(f"\n5️⃣  Checking Doctor-Patient Relationships...")
            cur.execute(
                """
                SELECT
                    dp.doctor_patient_id, dp.tenant_id, dp.relationship_type, dp.status,
                    d.display_name as doctor_name, d.specialty,
                    t.display_name as hospital_name
                FROM doctor_patient dp
                JOIN doctors d ON dp.doctor_id = d.doctor_id
                JOIN tenants t ON dp.tenant_id = t.tenant_id
                WHERE dp.patient_id = %s
                ORDER BY dp.created_at DESC
                """,
                (user_id,)
            )
            relationships = cur.fetchall()

            if not relationships:
                print(f"   ⚠️  No doctor-patient relationships found")
            else:
                print(f"   ✅ Found {len(relationships)} doctor-patient relationships:\n")

                for i, rel in enumerate(relationships, 1):
                    print(f"   [{i}] {rel['doctor_name']} ({rel['specialty']})")
                    print(f"       Hospital: {rel['hospital_name']} ({rel['tenant_id']})")
                    print(f"       Type: {rel['relationship_type']}, Status: {rel['status']}")
                    print()

            # 6. Check patient-tenant relationships
            print(f"6️⃣  Checking Patient-Tenant Relationships...")
            cur.execute(
                """
                SELECT
                    pt.tenant_id, pt.status, pt.first_visit, pt.visit_count,
                    t.display_name as hospital_name
                FROM patient_tenant pt
                JOIN tenants t ON pt.tenant_id = t.tenant_id
                WHERE pt.patient_id = %s
                ORDER BY pt.first_visit DESC
                """,
                (user_id,)
            )
            patient_tenants = cur.fetchall()

            if not patient_tenants:
                print(f"   ⚠️  No patient-tenant relationships found")
            else:
                print(f"   ✅ Found {len(patient_tenants)} hospital relationships:\n")

                for i, pt in enumerate(patient_tenants, 1):
                    is_primary = pt['tenant_id'] == user['hospital_id']
                    marker = "👑 PRIMARY" if is_primary else ""
                    print(f"   [{i}] {pt['hospital_name']} {marker}")
                    print(f"       Status: {pt['status']}, Visits: {pt['visit_count']}")
                    print(f"       First Visit: {pt['first_visit'].strftime('%Y-%m-%d')}")
                    print()

            # 7. Summary
            print(f"\n{'='*60}")
            print(f"SUMMARY")
            print(f"{'='*60}\n")

            # Calculate expected vs actual
            expected_hospitals = set()
            if user['hospital_id']:
                expected_hospitals.add(user['hospital_id'])
            for diag in diagnoses:
                if diag['tenant_id']:
                    expected_hospitals.add(diag['tenant_id'])

            actual_hospitals = set(pt['tenant_id'] for pt in patient_tenants)

            print(f"User: {user['display_name']} ({email})")
            print(f"Primary Hospital: {user['hospital_id'] or '❌ NOT SET'}")
            print(f"Total Diagnoses: {len(diagnoses)}")
            print(f"Diagnoses with Hospital: {sum(1 for d in diagnoses if d['tenant_id'])}")
            print(f"Diagnoses WITHOUT Hospital: {sum(1 for d in diagnoses if not d['tenant_id'])}")
            print(f"Total Doctors: {len(relationships)}")
            print(f"Hospitals Visited: {len(patient_tenants)}")

            # Issues
            issues = []
            if not user['hospital_id']:
                issues.append("❌ User's hospital_id is NULL")
            if sum(1 for d in diagnoses if not d['tenant_id']) > 0:
                issues.append(f"❌ {sum(1 for d in diagnoses if not d['tenant_id'])} diagnoses missing tenant_id")
            if sum(1 for d in diagnoses if not d['doctor_id']) > 0:
                issues.append(f"⚠️  {sum(1 for d in diagnoses if not d['doctor_id'])} diagnoses missing doctor_id")
            if len(expected_hospitals) != len(actual_hospitals):
                issues.append(f"⚠️  Hospital mismatch: expected {len(expected_hospitals)}, have {len(actual_hospitals)} patient_tenant records")

            if issues:
                print(f"\n⚠️  ISSUES FOUND:")
                for issue in issues:
                    print(f"   {issue}")

                print(f"\n💡 RECOMMENDED FIX:")
                print(f"   1. Clear demo data: python scripts/load_demo_data.py --clear")
                print(f"   2. Run migrations: alembic upgrade head")
                print(f"   3. Reload demo data: python scripts/load_demo_data.py")
            else:
                print(f"\n✅ No issues found! Data looks good.")

    except Exception as e:
        print(f"\n❌ Error: {e}")
        import traceback
        traceback.print_exc()
    finally:
        conn.close()


def main():
    if len(sys.argv) < 2:
        print("Usage: python scripts/diagnose_patient_data.py <patient_email>")
        print("\nExample:")
        print("  python scripts/diagnose_patient_data.py sarah.johnson@example.com")
        sys.exit(1)

    email = sys.argv[1]
    diagnose_patient(email)


if __name__ == "__main__":
    main()
