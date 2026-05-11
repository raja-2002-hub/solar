"""
Doctor authentication and management routes:
- POST /doctors/register - Doctor registration
- POST /doctors/login - Doctor login with JWT token
- GET /doctors/me - Get current doctor info (authenticated)
- GET /doctors/{doctor_id}/patients - Get all patients of a doctor
- POST /doctors/{doctor_id}/patients - Assign a patient to a doctor
- GET /patients/{patient_id}/doctors - Get all doctors of a patient
"""

import os
import re
from datetime import datetime, timedelta
from typing import Optional, Annotated, List
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
import bcrypt
from jose import JWTError, jwt
import psycopg
from psycopg.rows import dict_row

from api.schemas import (
    DoctorRegisterRequest,
    DoctorRegisterResponse,
    DoctorLoginRequest,
    DoctorLoginResponse,
    DoctorInfo,
    DoctorPatientCreateRequest,
    DoctorPatientResponse,
    DoctorPatientWithDetails,
    DoctorCreatePatientRequest,
    DoctorCreatePatientResponse,
    UserInfo,
    TenantInfo,
    DiagnosisResponse,
    UserRegisterResponse,
)
from src.solara_ds.db_guard import get_db_url

router = APIRouter()

# Security configuration
security = HTTPBearer()

# JWT configuration (shared with users)
SECRET_KEY = os.getenv("JWT_SECRET_KEY", "your-secret-key-change-in-production-please")
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = int(os.getenv("JWT_EXPIRE_MINUTES", "43200"))  # 30 days default


def get_password_hash(password: str) -> str:
    """Hash a password using bcrypt."""
    password_bytes = password.encode('utf-8')
    salt = bcrypt.gensalt()
    hashed = bcrypt.hashpw(password_bytes, salt)
    return hashed.decode('utf-8')


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a plain password against its hash using bcrypt."""
    password_bytes = plain_password.encode('utf-8')
    hashed_bytes = hashed_password.encode('utf-8')
    return bcrypt.checkpw(password_bytes, hashed_bytes)


def create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    """Create a JWT access token."""
    to_encode = data.copy()
    if expires_delta:
        expire = datetime.utcnow() + expires_delta
    else:
        expire = datetime.utcnow() + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    to_encode.update({"exp": expire})
    encoded_jwt = jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)
    return encoded_jwt


def decode_token(token: str) -> dict:
    """Decode and validate a JWT token."""
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        return payload
    except JWTError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not validate credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )


async def get_db_connection():
    """Get database connection."""
    db_url = get_db_url()
    try:
        conn = psycopg.connect(db_url, row_factory=dict_row)
    except Exception as e:
        if isinstance(e, psycopg.OperationalError) and "@db:" in db_url:
            alt = re.sub(r"@db:(?=\d)", "@localhost:", db_url)
            conn = psycopg.connect(alt, row_factory=dict_row)
        else:
            raise
    try:
        yield conn
    finally:
        conn.close()


async def get_current_doctor(
    credentials: Annotated[HTTPAuthorizationCredentials, Depends(security)],
    conn: Annotated[psycopg.Connection, Depends(get_db_connection)]
) -> dict:
    """Get current authenticated doctor from JWT token."""
    token = credentials.credentials
    payload = decode_token(token)

    doctor_id = payload.get("doctor_id")
    if not doctor_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication credentials"
        )

    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT doctor_id, email, display_name, tenant_id, specialty,
                   license_number, phone, status, created_at
            FROM doctors
            WHERE doctor_id = %s
            """,
            (doctor_id,)
        )
        doctor = cur.fetchone()

    if not doctor:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Doctor not found"
        )

    return doctor


# ============================================
# Doctor Registration & Authentication
# ============================================

@router.post("/register", response_model=DoctorRegisterResponse)
async def register_doctor(
    request: DoctorRegisterRequest,
    conn: Annotated[psycopg.Connection, Depends(get_db_connection)]
):
    """Register a new doctor account."""
    # Hash password
    password_hash = get_password_hash(request.password)

    try:
        with conn.cursor() as cur:
            # Check if tenant exists
            cur.execute(
                "SELECT tenant_id FROM tenants WHERE tenant_id = %s",
                (request.tenant_id,)
            )
            if not cur.fetchone():
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Tenant {request.tenant_id} does not exist"
                )

            # Insert doctor
            cur.execute(
                """
                INSERT INTO doctors (email, password_hash, display_name, tenant_id,
                                    specialty, license_number, phone)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                RETURNING doctor_id, email, display_name, tenant_id, specialty,
                          license_number, phone, status, created_at
                """,
                (
                    request.email,
                    password_hash,
                    request.display_name,
                    request.tenant_id,
                    request.specialty,
                    request.license_number,
                    request.phone
                )
            )
            doctor = cur.fetchone()
            conn.commit()

            return DoctorRegisterResponse(
                doctor_id=str(doctor["doctor_id"]),
                email=doctor["email"],
                display_name=doctor["display_name"],
                tenant_id=doctor["tenant_id"],
                specialty=doctor["specialty"],
                license_number=doctor["license_number"],
                phone=doctor["phone"],
                status=doctor["status"],
                created_at=doctor["created_at"].isoformat()
            )

    except psycopg.errors.UniqueViolation:
        conn.rollback()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email already registered"
        )
    except Exception as e:
        conn.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Registration failed: {str(e)}"
        )


@router.post("/login", response_model=DoctorLoginResponse)
async def login_doctor(
    request: DoctorLoginRequest,
    conn: Annotated[psycopg.Connection, Depends(get_db_connection)]
):
    """Authenticate doctor and return JWT token."""
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT doctor_id, email, password_hash, display_name, tenant_id, specialty, status
            FROM doctors
            WHERE email = %s
            """,
            (request.email,)
        )
        doctor = cur.fetchone()

    if not doctor:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password"
        )

    if doctor["status"] != "active":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Doctor account is {doctor['status']}"
        )

    # Verify password
    if not verify_password(request.password, doctor["password_hash"]):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password"
        )

    # Create JWT token
    access_token = create_access_token(
        data={
            "doctor_id": str(doctor["doctor_id"]),
            "email": doctor["email"],
            "tenant_id": doctor["tenant_id"],
            "type": "doctor"
        }
    )

    return DoctorLoginResponse(
        access_token=access_token,
        token_type="bearer",
        doctor_id=str(doctor["doctor_id"]),
        email=doctor["email"],
        display_name=doctor["display_name"],
        tenant_id=doctor["tenant_id"],
        specialty=doctor["specialty"]
    )


@router.get("/me", response_model=DoctorInfo)
async def get_current_doctor_info(
    current_doctor: Annotated[dict, Depends(get_current_doctor)]
):
    """Get current authenticated doctor information."""
    return DoctorInfo(
        doctor_id=str(current_doctor["doctor_id"]),
        email=current_doctor["email"],
        display_name=current_doctor["display_name"],
        tenant_id=current_doctor["tenant_id"],
        specialty=current_doctor["specialty"],
        license_number=current_doctor["license_number"],
        phone=current_doctor["phone"],
        status=current_doctor["status"],
        created_at=current_doctor["created_at"].isoformat()
    )


# ============================================
# Doctor-Patient Relationships
# ============================================

@router.get("/{doctor_id}/patients", response_model=List[DoctorPatientWithDetails])
async def get_doctor_patients(
    doctor_id: str,
    conn: Annotated[psycopg.Connection, Depends(get_db_connection)],
    status_filter: Optional[str] = "active"
):
    """Get all patients assigned to a doctor."""
    with conn.cursor() as cur:
        query = """
            SELECT
                dp.doctor_patient_id, dp.doctor_id, dp.patient_id, dp.tenant_id,
                dp.relationship_type, dp.start_date, dp.end_date, dp.status,
                dp.notes, dp.created_at,
                u.email as patient_email, u.display_name as patient_name, u.hospital_id as patient_hospital_id,
                t.display_name as tenant_name, t.region as tenant_region
            FROM doctor_patient dp
            JOIN users u ON dp.patient_id = u.user_id
            LEFT JOIN tenants t ON dp.tenant_id = t.tenant_id
            WHERE dp.doctor_id = %s
        """
        params = [doctor_id]

        if status_filter:
            query += " AND dp.status = %s"
            params.append(status_filter)

        query += " ORDER BY dp.created_at DESC"

        cur.execute(query, params)
        relationships = cur.fetchall()

    result = []
    for rel in relationships:
        # Handle cases where patient has no hospital/tenant
        tenant_info = None
        if rel["tenant_id"] and rel["tenant_name"]:
            tenant_info = TenantInfo(
                tenant_id=rel["tenant_id"],
                display_name=rel["tenant_name"],
                region=rel["tenant_region"],
                status="active"
            )

        result.append(DoctorPatientWithDetails(
            relationship=DoctorPatientResponse(
                doctor_patient_id=str(rel["doctor_patient_id"]),
                doctor_id=str(rel["doctor_id"]),
                patient_id=str(rel["patient_id"]),
                tenant_id=rel["tenant_id"],
                relationship_type=rel["relationship_type"],
                start_date=rel["start_date"].isoformat(),
                end_date=rel["end_date"].isoformat() if rel["end_date"] else None,
                status=rel["status"],
                notes=rel["notes"],
                created_at=rel["created_at"].isoformat()
            ),
            patient=UserInfo(
                user_id=str(rel["patient_id"]),
                email=rel["patient_email"],
                display_name=rel["patient_name"],
                hospital_id=rel["patient_hospital_id"],  # Use actual patient hospital_id
                created_at=""
            ),
            tenant=tenant_info
        ))

    return result


@router.post("/{doctor_id}/patients", response_model=DoctorPatientResponse)
async def assign_patient_to_doctor(
    doctor_id: str,
    request: DoctorPatientCreateRequest,
    conn: Annotated[psycopg.Connection, Depends(get_db_connection)],
    current_doctor: Annotated[dict, Depends(get_current_doctor)]
):
    """Assign a patient to a doctor (create doctor-patient relationship)."""
    # Verify the requesting doctor matches the doctor_id
    if str(current_doctor["doctor_id"]) != doctor_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can only manage your own patient relationships"
        )

    try:
        with conn.cursor() as cur:
            # Verify patient exists
            cur.execute(
                "SELECT user_id FROM users WHERE user_id = %s",
                (request.patient_id,)
            )
            if not cur.fetchone():
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Patient not found"
                )

            # Verify tenant exists
            cur.execute(
                "SELECT tenant_id FROM tenants WHERE tenant_id = %s",
                (request.tenant_id,)
            )
            if not cur.fetchone():
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Tenant not found"
                )

            # Create relationship
            cur.execute(
                """
                INSERT INTO doctor_patient (doctor_id, patient_id, tenant_id,
                                           relationship_type, notes)
                VALUES (%s, %s, %s, %s, %s)
                RETURNING doctor_patient_id, doctor_id, patient_id, tenant_id,
                          relationship_type, start_date, end_date, status,
                          notes, created_at
                """,
                (
                    doctor_id,
                    request.patient_id,
                    request.tenant_id,
                    request.relationship_type,
                    request.notes
                )
            )
            relationship = cur.fetchone()
            conn.commit()

            return DoctorPatientResponse(
                doctor_patient_id=str(relationship["doctor_patient_id"]),
                doctor_id=str(relationship["doctor_id"]),
                patient_id=str(relationship["patient_id"]),
                tenant_id=relationship["tenant_id"],
                relationship_type=relationship["relationship_type"],
                start_date=relationship["start_date"].isoformat(),
                end_date=relationship["end_date"].isoformat() if relationship["end_date"] else None,
                status=relationship["status"],
                notes=relationship["notes"],
                created_at=relationship["created_at"].isoformat()
            )

    except psycopg.errors.UniqueViolation:
        conn.rollback()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This doctor-patient relationship already exists"
        )
    except Exception as e:
        conn.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to create relationship: {str(e)}"
        )


@router.get("/patients/{patient_id}/doctors", response_model=List[DoctorPatientWithDetails])
async def get_patient_doctors(
    patient_id: str,
    conn: Annotated[psycopg.Connection, Depends(get_db_connection)],
    status_filter: Optional[str] = "active"
):
    """Get all doctors assigned to a patient."""
    with conn.cursor() as cur:
        query = """
            SELECT
                dp.doctor_patient_id, dp.doctor_id, dp.patient_id, dp.tenant_id,
                dp.relationship_type, dp.start_date, dp.end_date, dp.status,
                dp.notes, dp.created_at,
                d.email as doctor_email, d.display_name as doctor_name,
                d.specialty as doctor_specialty,
                t.display_name as tenant_name, t.region as tenant_region
            FROM doctor_patient dp
            JOIN doctors d ON dp.doctor_id = d.doctor_id
            JOIN tenants t ON dp.tenant_id = t.tenant_id
            WHERE dp.patient_id = %s
        """
        params = [patient_id]

        if status_filter:
            query += " AND dp.status = %s"
            params.append(status_filter)

        query += " ORDER BY dp.created_at DESC"

        cur.execute(query, params)
        relationships = cur.fetchall()

    result = []
    for rel in relationships:
        result.append(DoctorPatientWithDetails(
            relationship=DoctorPatientResponse(
                doctor_patient_id=str(rel["doctor_patient_id"]),
                doctor_id=str(rel["doctor_id"]),
                patient_id=str(rel["patient_id"]),
                tenant_id=rel["tenant_id"],
                relationship_type=rel["relationship_type"],
                start_date=rel["start_date"].isoformat(),
                end_date=rel["end_date"].isoformat() if rel["end_date"] else None,
                status=rel["status"],
                notes=rel["notes"],
                created_at=rel["created_at"].isoformat()
            ),
            doctor=DoctorInfo(
                doctor_id=str(rel["doctor_id"]),
                email=rel["doctor_email"],
                display_name=rel["doctor_name"],
                tenant_id=rel["tenant_id"],
                specialty=rel["doctor_specialty"],
                status="active",
                created_at=""
            ),
            tenant=TenantInfo(
                tenant_id=rel["tenant_id"],
                display_name=rel["tenant_name"],
                region=rel["tenant_region"],
                status="active"
            )
        ))

    return result


@router.post("/{doctor_id}/create-patient", response_model=DoctorCreatePatientResponse)
async def doctor_create_patient(
    doctor_id: str,
    request: DoctorCreatePatientRequest,
    conn: Annotated[psycopg.Connection, Depends(get_db_connection)],
    current_doctor: Annotated[dict, Depends(get_current_doctor)]
):
    """
    Create a new patient account and automatically establish doctor-patient relationship.

    This endpoint allows a doctor to:
    1. Create a new patient account with default password "123456"
    2. Add initial diagnosis information
    3. Automatically establish the doctor-patient relationship

    The patient will be created in the same tenant as the doctor.
    """
    # Verify the requesting doctor matches the doctor_id
    if str(current_doctor["doctor_id"]) != doctor_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can only create patients for yourself"
        )

    try:
        # Get doctor's tenant_id
        doctor_tenant_id = current_doctor["tenant_id"]

        # Hash the password (default: 123456)
        password_hash = get_password_hash(request.password)

        with conn.cursor() as cur:
            # Verify tenant exists
            cur.execute(
                "SELECT tenant_id FROM tenants WHERE tenant_id = %s",
                (doctor_tenant_id,)
            )
            if not cur.fetchone():
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Doctor's tenant not found"
                )

            # Create patient user account
            cur.execute(
                """
                INSERT INTO users (email, password_hash, display_name, hospital_id)
                VALUES (%s, %s, %s, %s)
                RETURNING user_id, email, display_name, hospital_id, created_at
                """,
                (request.email, password_hash, request.display_name, doctor_tenant_id)
            )
            user = cur.fetchone()
            user_id = str(user["user_id"])

            # Store diagnosis records if provided
            created_diagnoses = []
            if request.diagnoses:
                for diag in request.diagnoses:
                    cur.execute(
                        """
                        INSERT INTO diagnosis (
                            user_id, diagnosis_text, symptoms, prescribed_treatment,
                            notes, created_by, doctor_id, tenant_id
                        )
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                        RETURNING diagnosis_id, user_id, diagnosis_text, symptoms,
                                  prescribed_treatment, notes, created_by,
                                  doctor_id, tenant_id, diagnosis_date, created_at, updated_at
                        """,
                        (
                            user_id,
                            diag.diagnosis_text,
                            diag.symptoms,
                            diag.prescribed_treatment,
                            diag.notes,
                            diag.created_by or current_doctor.get("display_name", "Unknown Doctor"),
                            doctor_id,
                            doctor_tenant_id
                        )
                    )
                    diag_record = cur.fetchone()
                    created_diagnoses.append(DiagnosisResponse(
                        diagnosis_id=str(diag_record["diagnosis_id"]),
                        user_id=str(diag_record["user_id"]),
                        diagnosis_text=diag_record["diagnosis_text"],
                        symptoms=diag_record["symptoms"],
                        prescribed_treatment=diag_record["prescribed_treatment"],
                        notes=diag_record["notes"],
                        created_by=diag_record["created_by"],
                        doctor_id=str(diag_record["doctor_id"]) if diag_record["doctor_id"] else None,
                        tenant_id=diag_record["tenant_id"],
                        diagnosis_date=diag_record["diagnosis_date"].isoformat(),
                        created_at=diag_record["created_at"].isoformat(),
                        updated_at=diag_record["updated_at"].isoformat()
                    ))

            # Create doctor-patient relationship
            cur.execute(
                """
                INSERT INTO doctor_patient (doctor_id, patient_id, tenant_id,
                                           relationship_type, notes)
                VALUES (%s, %s, %s, %s, %s)
                RETURNING doctor_patient_id, doctor_id, patient_id, tenant_id,
                          relationship_type, start_date, end_date, status,
                          notes, created_at
                """,
                (
                    doctor_id,
                    user_id,
                    doctor_tenant_id,
                    request.relationship_type,
                    request.notes
                )
            )
            relationship = cur.fetchone()

            conn.commit()

            return DoctorCreatePatientResponse(
                user=UserRegisterResponse(
                    user_id=user_id,
                    email=user["email"],
                    display_name=user["display_name"],
                    hospital_id=user["hospital_id"],
                    created_at=user["created_at"].isoformat()
                ),
                diagnoses=created_diagnoses,
                relationship=DoctorPatientResponse(
                    doctor_patient_id=str(relationship["doctor_patient_id"]),
                    doctor_id=str(relationship["doctor_id"]),
                    patient_id=str(relationship["patient_id"]),
                    tenant_id=relationship["tenant_id"],
                    relationship_type=relationship["relationship_type"],
                    start_date=relationship["start_date"].isoformat(),
                    end_date=relationship["end_date"].isoformat() if relationship["end_date"] else None,
                    status=relationship["status"],
                    notes=relationship["notes"],
                    created_at=relationship["created_at"].isoformat()
                )
            )

    except psycopg.errors.UniqueViolation:
        conn.rollback()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Patient with this email already exists in this hospital"
        )
    except HTTPException:
        conn.rollback()
        raise
    except Exception as e:
        conn.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to create patient: {str(e)}"
        )
