"""
User authentication routes:
- POST /users/register - User registration
- POST /users/login - User login with JWT token
- GET /users/me - Get current user info (authenticated)
"""

import os
import re
from datetime import datetime, timedelta
from typing import Optional, Annotated, List, Union
from fastapi import APIRouter, Depends, HTTPException, status, Form, Request as FastAPIRequest
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials, OAuth2PasswordRequestForm
import bcrypt
from jose import JWTError, jwt
import psycopg
from psycopg.rows import dict_row

from api.schemas import (
    UserRegisterRequest,
    UserRegisterResponse,
    LoginRequest,
    LoginResponse,
    UserInfo,
    DiagnosisData,
    DiagnosisResponse,
    UserWithDiagnosis,
    UserRegisterWithDiagnosisRequest,
)
from src.solara_ds.db_guard import get_db_url

router = APIRouter()

# Security configuration
security = HTTPBearer()

# JWT configuration
SECRET_KEY = os.getenv("JWT_SECRET_KEY", "your-secret-key-change-in-production-please")
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = int(os.getenv("JWT_EXPIRE_MINUTES", "43200"))  # 30 days default


def get_password_hash(password: str) -> str:
    """Hash a password using bcrypt directly."""
    # Convert password to bytes and generate salt
    password_bytes = password.encode('utf-8')
    salt = bcrypt.gensalt()
    # Hash the password
    hashed = bcrypt.hashpw(password_bytes, salt)
    # Return as string for database storage
    return hashed.decode('utf-8')


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a plain password against its hash using bcrypt directly."""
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
    """Open/close DB connection per request.
    Test-friendly: if hostname 'db' cannot be resolved (outside Docker),
    transparently retry with 'localhost'. Also honours DATABASE_URL if set.
    """
    db_url = get_db_url()
    try:
        conn = psycopg.connect(db_url, row_factory=dict_row)
    except Exception as e:
        # common on pytest outside docker: host 'db' not known
        if isinstance(e, psycopg.OperationalError) and "@db:" in db_url:
            alt = re.sub(r"@db:(?=\d)", "@localhost:", db_url)
            conn = psycopg.connect(alt, row_factory=dict_row)
        else:
            raise
    try:
        yield conn
    finally:
        conn.close()


async def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials, Depends(security)],
    conn=Depends(get_db_connection),
) -> dict:
    """Dependency to get current authenticated user from JWT token."""
    token = credentials.credentials
    payload = decode_token(token)

    user_id: str = payload.get("sub")
    if user_id is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not validate credentials",
        )

    # Fetch user from database
    with conn.cursor() as cur:
        cur.execute(
            "SELECT user_id, email, display_name, hospital_id, created_at FROM users WHERE user_id = %s",
            (user_id,),
        )
        user = cur.fetchone()

    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found",
        )

    return user


@router.post("/register", response_model=UserRegisterResponse, status_code=status.HTTP_201_CREATED)
async def register_user(
    request: UserRegisterRequest,
    conn=Depends(get_db_connection),
):
    """
    Register a new user with email and password.
    Password will be hashed before storage.
    """
    try:
        # Validate tenant exists if hospital_id is provided
        if request.hospital_id:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT 1 FROM tenants WHERE tenant_id = %s",
                    (request.hospital_id,),
                )
                if not cur.fetchone():
                    raise HTTPException(
                        status_code=400,
                        detail=f"Hospital/tenant '{request.hospital_id}' does not exist",
                    )

        # Check for duplicate email (handle NULL hospital_id case)
        with conn.cursor() as cur:
            if request.hospital_id:
                cur.execute(
                    "SELECT 1 FROM users WHERE email = %s AND hospital_id = %s",
                    (request.email, request.hospital_id),
                )
            else:
                cur.execute(
                    "SELECT 1 FROM users WHERE email = %s AND hospital_id IS NULL",
                    (request.email,),
                )
            if cur.fetchone():
                raise HTTPException(
                    status_code=400,
                    detail="User with this email already exists in this hospital/tenant",
                )

        # Hash the password
        password_hash = get_password_hash(request.password)

        # Insert user into database
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO users (email, password_hash, display_name, hospital_id)
                VALUES (%s, %s, %s, %s)
                RETURNING user_id, email, display_name, hospital_id, created_at
                """,
                (
                    request.email,
                    password_hash,
                    request.display_name,
                    request.hospital_id,
                ),
            )
            user = cur.fetchone()
            conn.commit()

        return UserRegisterResponse(
            user_id=str(user["user_id"]),
            email=user["email"],
            display_name=user["display_name"],
            hospital_id=user["hospital_id"],
            created_at=user["created_at"].isoformat(),
        )

    except psycopg.errors.UniqueViolation:
        conn.rollback()
        raise HTTPException(
            status_code=400,
            detail="User with this email already exists in this hospital/tenant",
        )
    except HTTPException:
        conn.rollback()
        raise
    except Exception as e:
        conn.rollback()
        raise HTTPException(
            status_code=500,
            detail=f"Failed to register user: {str(e)}",
        )


@router.post("/login", response_model=LoginResponse)
async def login_user(
    http_request: FastAPIRequest,
    conn=Depends(get_db_connection),
):
    """
    Authenticate a user and return a JWT access token.
    Supports both JSON body and OAuth2 form data (username/password).
    """
    try:
        # Determine content type and parse accordingly
        content_type = http_request.headers.get("content-type", "")

        if "application/json" in content_type:
            # Handle JSON request
            body = await http_request.json()
            user_email = body.get("email")
            user_password = body.get("password")
            user_hospital_id = body.get("hospital_id")
        elif "application/x-www-form-urlencoded" in content_type:
            # Handle form data
            form_data = await http_request.form()
            # Support both 'username' (OAuth2) and 'email' fields
            user_email = form_data.get("username") or form_data.get("email")
            user_password = form_data.get("password")
            user_hospital_id = form_data.get("hospital_id")
        else:
            raise HTTPException(
                status_code=400,
                detail="Content-Type must be application/json or application/x-www-form-urlencoded",
            )

        if not user_email or not user_password:
            raise HTTPException(
                status_code=400,
                detail="Email/username and password are required",
            )

        # Fetch user from database
        with conn.cursor() as cur:
            # First, try to find user by email only
            cur.execute(
                """
                SELECT user_id, email, password_hash, display_name, hospital_id, created_at
                FROM users
                WHERE email = %s
                """,
                (user_email,),
            )
            users = cur.fetchall()

        # Check if multiple users exist with same email (different hospitals)
        if len(users) > 1:
            # Multiple users found, hospital_id is required to disambiguate
            if not user_hospital_id:
                raise HTTPException(
                    status_code=400,
                    detail="Multiple accounts found with this email. Please select your hospital.",
                )
            # Filter by hospital_id
            user = next((u for u in users if u["hospital_id"] == user_hospital_id), None)
        elif len(users) == 1:
            user = users[0]
            # If hospital_id was provided, verify it matches
            if user_hospital_id and user["hospital_id"] != user_hospital_id:
                user = None  # Hospital mismatch
        else:
            user = None  # No user found

        # Verify user exists and password is correct
        if not user or not verify_password(user_password, user["password_hash"]):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Incorrect email or password",
                headers={"WWW-Authenticate": "Bearer"},
            )

        # Create access token
        access_token = create_access_token(
            data={
                "sub": str(user["user_id"]),
                "email": user["email"],
                "hospital_id": user["hospital_id"],
            }
        )

        return LoginResponse(
            access_token=access_token,
            token_type="bearer",
            user_id=str(user["user_id"]),
            email=user["email"],
            display_name=user["display_name"],
            hospital_id=user["hospital_id"],
        )

    except HTTPException:
        raise
    except Exception as e:
        import traceback
        traceback.print_exc()  # Print full traceback to logs
        raise HTTPException(
            status_code=500,
            detail="Failed to login. Please check your credentials.",
        )


@router.get("/me", response_model=UserInfo)
async def get_current_user_info(
    current_user: dict = Depends(get_current_user),
):
    """
    Get current authenticated user information.
    Requires valid JWT token in Authorization header.
    """
    return UserInfo(
        user_id=str(current_user["user_id"]),
        email=current_user["email"],
        display_name=current_user["display_name"],
        hospital_id=current_user["hospital_id"],
        created_at=current_user["created_at"].isoformat(),
    )


# ============================================
# Diagnosis Management Endpoints
# ============================================

def _store_diagnosis_records(
    conn, user_id: str, diagnoses: List[DiagnosisData],
    doctor_id: str = None, tenant_id: str = None
) -> List[DiagnosisResponse]:
    """
    Helper function to store diagnosis records for a user.
    Returns list of created diagnosis records.

    Args:
        conn: Database connection
        user_id: Patient's user ID
        diagnoses: List of diagnosis data to store
        doctor_id: Optional doctor ID (if diagnosis is created by a doctor)
        tenant_id: Optional hospital ID (if diagnosis is created by a doctor)
    """
    created_diagnoses = []

    with conn.cursor() as cur:
        for diagnosis in diagnoses:
            cur.execute(
                """
                INSERT INTO diagnosis (
                    user_id, diagnosis_text, symptoms,
                    prescribed_treatment, notes, created_by,
                    doctor_id, tenant_id, diagnosis_date
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, NOW())
                RETURNING diagnosis_id, user_id, diagnosis_text, symptoms,
                          prescribed_treatment, notes, created_by,
                          doctor_id, tenant_id, diagnosis_date,
                          created_at, updated_at
                """,
                (
                    user_id,
                    diagnosis.diagnosis_text,
                    diagnosis.symptoms,
                    diagnosis.prescribed_treatment,
                    diagnosis.notes,
                    diagnosis.created_by,
                    doctor_id,
                    tenant_id,
                ),
            )
            record = cur.fetchone()
            created_diagnoses.append(
                DiagnosisResponse(
                    diagnosis_id=str(record["diagnosis_id"]),
                    user_id=str(record["user_id"]),
                    diagnosis_text=record["diagnosis_text"],
                    symptoms=record["symptoms"],
                    prescribed_treatment=record["prescribed_treatment"],
                    notes=record["notes"],
                    created_by=record["created_by"],
                    doctor_id=str(record["doctor_id"]) if record["doctor_id"] else None,
                    tenant_id=record["tenant_id"],
                    diagnosis_date=record["diagnosis_date"].isoformat() if record["diagnosis_date"] else None,
                    created_at=record["created_at"].isoformat(),
                    updated_at=record["updated_at"].isoformat(),
                )
            )

    return created_diagnoses


@router.post(
    "/register-with-diagnosis",
    response_model=UserWithDiagnosis,
    status_code=status.HTTP_201_CREATED,
)
async def register_user_with_diagnosis(
    request: UserRegisterWithDiagnosisRequest,
    conn=Depends(get_db_connection),
):
    """
    Register a new user with pre-populated diagnosis/symptom data.

    This endpoint allows healthcare providers to create patient accounts
    with their medical history already populated. The user and all diagnosis
    records are created in a single transaction.

    Example:
    ```json
    {
      "email": "patient@example.com",
      "password": "SecurePass123!",
      "display_name": "John Doe",
      "hospital_id": "HOSPITAL_A",
      "diagnoses": [
        {
          "diagnosis_text": "Type 2 Diabetes Mellitus",
          "symptoms": "Increased thirst, frequent urination",
          "prescribed_treatment": "Metformin 500mg twice daily",
          "notes": "HbA1c: 7.8%",
          "created_by": "Dr. Smith"
        }
      ]
    }
    ```
    """
    try:
        # Validate tenant exists if hospital_id is provided
        if request.hospital_id:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT 1 FROM tenants WHERE tenant_id = %s",
                    (request.hospital_id,),
                )
                if not cur.fetchone():
                    raise HTTPException(
                        status_code=400,
                        detail=f"Hospital/tenant '{request.hospital_id}' does not exist",
                    )

        # Hash the password
        password_hash = get_password_hash(request.password)

        # Insert user into database
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO users (email, password_hash, display_name, hospital_id)
                VALUES (%s, %s, %s, %s)
                RETURNING user_id, email, display_name, hospital_id, created_at
                """,
                (
                    request.email,
                    password_hash,
                    request.display_name,
                    request.hospital_id,
                ),
            )
            user = cur.fetchone()

        user_id = str(user["user_id"])

        # Store diagnosis records if provided
        created_diagnoses = []
        if request.diagnoses:
            created_diagnoses = _store_diagnosis_records(
                conn, user_id, request.diagnoses
            )

        # Commit transaction
        conn.commit()

        return UserWithDiagnosis(
            user=UserRegisterResponse(
                user_id=user_id,
                email=user["email"],
                display_name=user["display_name"],
                hospital_id=user["hospital_id"],
                created_at=user["created_at"].isoformat(),
            ),
            diagnoses=created_diagnoses,
        )

    except psycopg.errors.UniqueViolation:
        conn.rollback()
        raise HTTPException(
            status_code=400,
            detail="User with this email already exists in this hospital/tenant",
        )
    except HTTPException:
        conn.rollback()
        raise
    except Exception as e:
        conn.rollback()
        raise HTTPException(
            status_code=500,
            detail=f"Failed to register user with diagnosis: {str(e)}",
        )


@router.get("/me/diagnoses", response_model=List[DiagnosisResponse])
async def get_current_user_diagnoses(
    current_user: dict = Depends(get_current_user),
    conn=Depends(get_db_connection),
):
    """
    Get all diagnosis records for the current authenticated user.

    Returns diagnosis history ordered by creation date (most recent first).
    Requires valid JWT token in Authorization header.
    """
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT diagnosis_id, user_id, diagnosis_text, symptoms,
                       prescribed_treatment, notes, created_by,
                       doctor_id, tenant_id, diagnosis_date,
                       created_at, updated_at
                FROM diagnosis
                WHERE user_id = %s
                ORDER BY COALESCE(diagnosis_date, created_at) DESC
                """,
                (current_user["user_id"],),
            )
            records = cur.fetchall()

        return [
            DiagnosisResponse(
                diagnosis_id=str(record["diagnosis_id"]),
                user_id=str(record["user_id"]),
                diagnosis_text=record["diagnosis_text"],
                symptoms=record["symptoms"],
                prescribed_treatment=record["prescribed_treatment"],
                notes=record["notes"],
                created_by=record["created_by"],
                doctor_id=str(record["doctor_id"]) if record["doctor_id"] else None,
                tenant_id=record["tenant_id"],
                diagnosis_date=record["diagnosis_date"].isoformat() if record["diagnosis_date"] else None,
                created_at=record["created_at"].isoformat(),
                updated_at=record["updated_at"].isoformat(),
            )
            for record in records
        ]

    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Failed to retrieve diagnoses: {str(e)}",
        )


@router.post("/{user_id}/diagnoses", response_model=DiagnosisResponse, status_code=status.HTTP_201_CREATED)
async def add_diagnosis_to_user(
    user_id: str,
    diagnosis: DiagnosisData,
    credentials: Annotated[HTTPAuthorizationCredentials, Depends(security)],
    conn=Depends(get_db_connection),
):
    """
    Add a new diagnosis record to an existing user.

    Authorization:
    - User can add diagnoses to their own account
    - Doctor can add diagnoses to their patients (at their hospital only)
    """
    try:
        # Decode token
        token = credentials.credentials
        payload = decode_token(token)
        token_type = payload.get("type")

        doctor_id = None
        tenant_id = None

        if token_type == "doctor":
            # Doctor token - verify access and set doctor_id/tenant_id
            doctor_id = payload.get("doctor_id")
            if not doctor_id:
                raise HTTPException(status_code=401, detail="Invalid doctor token")

            with conn.cursor() as cur:
                # Verify doctor exists and get their hospital
                cur.execute(
                    "SELECT doctor_id, tenant_id, display_name FROM doctors WHERE doctor_id = %s",
                    (doctor_id,),
                )
                doctor_record = cur.fetchone()

                if not doctor_record:
                    raise HTTPException(status_code=401, detail="Doctor not found")

                tenant_id = doctor_record["tenant_id"]

                # Verify doctor has a relationship with this patient at their hospital
                cur.execute(
                    """
                    SELECT 1 FROM doctor_patient
                    WHERE doctor_id = %s AND patient_id = %s AND tenant_id = %s AND status = 'active'
                    """,
                    (doctor_id, user_id, tenant_id),
                )
                relationship = cur.fetchone()

                if not relationship:
                    raise HTTPException(
                        status_code=403,
                        detail="You do not have access to add diagnoses for this patient",
                    )

                # Override created_by with doctor's name
                diagnosis.created_by = doctor_record["display_name"]

                # If patient has no hospital_id, update it to doctor's tenant_id
                cur.execute(
                    "SELECT hospital_id FROM users WHERE user_id = %s",
                    (user_id,)
                )
                patient = cur.fetchone()
                if patient and patient["hospital_id"] is None:
                    # Update patient's hospital_id
                    cur.execute(
                        "UPDATE users SET hospital_id = %s WHERE user_id = %s",
                        (tenant_id, user_id)
                    )

                    # Also update consulting relationship to primary since patient now belongs to this hospital
                    cur.execute(
                        """
                        UPDATE doctor_patient
                        SET relationship_type = 'primary'
                        WHERE doctor_id = %s
                          AND patient_id = %s
                          AND tenant_id = %s
                          AND relationship_type = 'consulting'
                        """,
                        (doctor_id, user_id, tenant_id)
                    )
        else:
            # Patient token - can only add to their own account
            token_user_id = payload.get("sub")
            if not token_user_id:
                raise HTTPException(status_code=401, detail="Invalid patient token")

            if str(token_user_id) != user_id:
                raise HTTPException(
                    status_code=403,
                    detail="You can only add diagnoses to your own account",
                )

        # Store the diagnosis with doctor_id and tenant_id if from doctor
        diagnosis_with_metadata = DiagnosisData(
            diagnosis_text=diagnosis.diagnosis_text,
            symptoms=diagnosis.symptoms,
            prescribed_treatment=diagnosis.prescribed_treatment,
            notes=diagnosis.notes,
            created_by=diagnosis.created_by,
        )

        diagnoses = _store_diagnosis_records(
            conn,
            user_id,
            [diagnosis_with_metadata],
            doctor_id=doctor_id,
            tenant_id=tenant_id
        )
        conn.commit()

        return diagnoses[0]

    except HTTPException:
        conn.rollback()
        raise
    except Exception as e:
        conn.rollback()
        raise HTTPException(
            status_code=500,
            detail=f"Failed to add diagnosis: {str(e)}",
        )


@router.get("/{user_id}/diagnoses", response_model=List[DiagnosisResponse])
async def get_user_diagnoses(
    user_id: str,
    credentials: Annotated[HTTPAuthorizationCredentials, Depends(security)],
    conn=Depends(get_db_connection),
):
    """
    Get all diagnosis records for a specific user.

    Authorization:
    - User can view their own diagnoses
    - Doctor can view diagnoses of their patients (at their hospital only)
    """
    try:
        # Decode token
        token = credentials.credentials
        payload = decode_token(token)

        # Check if token is for a doctor or patient
        token_type = payload.get("type")

        with conn.cursor() as cur:
            if token_type == "doctor":
                # Doctor token - uses doctor_id field
                doctor_id = payload.get("doctor_id")
                if not doctor_id:
                    raise HTTPException(status_code=401, detail="Invalid doctor token")

                # Verify doctor exists and get their hospital
                cur.execute(
                    "SELECT doctor_id, tenant_id FROM doctors WHERE doctor_id = %s",
                    (doctor_id,),
                )
                doctor_record = cur.fetchone()

                if not doctor_record:
                    raise HTTPException(status_code=401, detail="Doctor not found")

                # Verify doctor has a relationship with this patient at their hospital
                cur.execute(
                    """
                    SELECT 1 FROM doctor_patient
                    WHERE doctor_id = %s AND patient_id = %s AND tenant_id = %s AND status = 'active'
                    """,
                    (doctor_record["doctor_id"], user_id, doctor_record["tenant_id"]),
                )
                relationship = cur.fetchone()

                if not relationship:
                    raise HTTPException(
                        status_code=403,
                        detail="You do not have access to this patient's records",
                    )
            else:
                # Patient token - uses sub field
                token_user_id = payload.get("sub")
                if not token_user_id:
                    raise HTTPException(status_code=401, detail="Invalid patient token")

                # Verify user is accessing their own records
                if str(token_user_id) != user_id:
                    raise HTTPException(
                        status_code=403,
                        detail="You can only view your own diagnoses",
                    )

        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT diagnosis_id, user_id, diagnosis_text, symptoms,
                       prescribed_treatment, notes, created_by,
                       doctor_id, tenant_id, diagnosis_date,
                       created_at, updated_at
                FROM diagnosis
                WHERE user_id = %s
                ORDER BY COALESCE(diagnosis_date, created_at) DESC
                """,
                (user_id,),
            )
            records = cur.fetchall()

        return [
            DiagnosisResponse(
                diagnosis_id=str(record["diagnosis_id"]),
                user_id=str(record["user_id"]),
                diagnosis_text=record["diagnosis_text"],
                symptoms=record["symptoms"],
                prescribed_treatment=record["prescribed_treatment"],
                notes=record["notes"],
                created_by=record["created_by"],
                doctor_id=str(record["doctor_id"]) if record["doctor_id"] else None,
                tenant_id=record["tenant_id"],
                diagnosis_date=record["diagnosis_date"].isoformat() if record["diagnosis_date"] else None,
                created_at=record["created_at"].isoformat(),
                updated_at=record["updated_at"].isoformat(),
            )
            for record in records
        ]

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Failed to retrieve diagnoses: {str(e)}",
        )

