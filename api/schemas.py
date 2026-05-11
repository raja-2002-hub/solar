from pydantic import BaseModel, Field, ConfigDict, EmailStr
from typing import List, Optional, Dict, Any, Literal


# ============================================
# User Authentication Schemas
# ============================================
class UserRegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=8, description="Password must be at least 8 characters")
    display_name: Optional[str] = None
    hospital_id: Optional[str] = None  # tenant_id
    model_config = ConfigDict(extra="forbid")


class UserRegisterResponse(BaseModel):
    user_id: str
    email: str
    display_name: Optional[str] = None
    hospital_id: Optional[str] = None
    created_at: str
    model_config = ConfigDict(extra="allow")


class LoginRequest(BaseModel):
    email: EmailStr
    password: str
    hospital_id: Optional[str] = None
    model_config = ConfigDict(extra="forbid")


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user_id: str
    email: str
    display_name: Optional[str] = None
    hospital_id: Optional[str] = None
    model_config = ConfigDict(extra="allow")


class UserInfo(BaseModel):
    user_id: str
    email: str
    display_name: Optional[str] = None
    hospital_id: Optional[str] = None
    created_at: str
    model_config = ConfigDict(extra="allow")


# ============================================
# Diagnosis Schemas
# ============================================
class DiagnosisData(BaseModel):
    """Schema for pre-populated diagnosis and symptom data."""
    diagnosis_text: str = Field(..., description="Primary diagnosis")
    symptoms: Optional[str] = Field(None, description="Comma-separated symptoms")
    prescribed_treatment: Optional[str] = Field(None, description="Prescribed treatment plan")
    notes: Optional[str] = Field(None, description="Additional clinical notes")
    created_by: Optional[str] = Field(None, description="Doctor/provider who created this diagnosis")
    model_config = ConfigDict(extra="forbid")


class DiagnosisDataForRequest(BaseModel):
    """Diagnosis data structure for passing in message requests."""
    diagnosis_id: str
    diagnosis_text: str
    symptoms: Optional[str] = None
    prescribed_treatment: Optional[str] = None
    notes: Optional[str] = None
    created_by: Optional[str] = None
    model_config = ConfigDict(extra="forbid")


class DiagnosisResponse(BaseModel):
    """Response schema for diagnosis data."""
    diagnosis_id: str
    user_id: str
    diagnosis_text: str
    symptoms: Optional[str] = None
    prescribed_treatment: Optional[str] = None
    notes: Optional[str] = None
    created_by: Optional[str] = None
    doctor_id: Optional[str] = None
    tenant_id: Optional[str] = None
    diagnosis_date: Optional[str] = None
    created_at: str
    updated_at: str
    model_config = ConfigDict(extra="allow")


class UserWithDiagnosis(BaseModel):
    """Extended user registration response including diagnosis data."""
    user: UserRegisterResponse
    diagnoses: List[DiagnosisResponse] = []
    model_config = ConfigDict(extra="allow")


class UserRegisterWithDiagnosisRequest(UserRegisterRequest):
    """Extended registration request that includes pre-populated diagnosis data."""
    diagnoses: Optional[List[DiagnosisData]] = Field(
        default=None,
        description="Pre-populated diagnosis/symptom data provided by healthcare provider"
    )
    model_config = ConfigDict(extra="forbid")


# ============================================
# Tenant Schemas
# ============================================
class TenantInfo(BaseModel):
    """Schema for tenant (hospital) information."""
    tenant_id: str
    display_name: Optional[str] = None
    status: str = "active"
    region: Optional[str] = None
    created_at: Optional[str] = None
    model_config = ConfigDict(extra="allow")


# ============================================
# Doctor Schemas
# ============================================
class DoctorRegisterRequest(BaseModel):
    """Request schema for doctor registration."""
    email: EmailStr
    password: str = Field(..., min_length=8, description="Password must be at least 8 characters")
    display_name: str = Field(..., description="Doctor's full name")
    tenant_id: str = Field(..., description="Hospital/tenant ID where doctor works")
    specialty: Optional[str] = Field(None, description="Medical specialty (e.g., Cardiology, Oncology)")
    license_number: Optional[str] = Field(None, description="Medical license number")
    phone: Optional[str] = Field(None, description="Contact phone number")
    model_config = ConfigDict(extra="forbid")


class DoctorRegisterResponse(BaseModel):
    """Response schema for doctor registration."""
    doctor_id: str
    email: str
    display_name: str
    tenant_id: str
    specialty: Optional[str] = None
    license_number: Optional[str] = None
    phone: Optional[str] = None
    status: str
    created_at: str
    model_config = ConfigDict(extra="allow")


class DoctorLoginRequest(BaseModel):
    """Request schema for doctor login."""
    email: EmailStr
    password: str
    model_config = ConfigDict(extra="forbid")


class DoctorLoginResponse(BaseModel):
    """Response schema for doctor login."""
    access_token: str
    token_type: str = "bearer"
    doctor_id: str
    email: str
    display_name: str
    tenant_id: str
    specialty: Optional[str] = None
    model_config = ConfigDict(extra="allow")


class DoctorInfo(BaseModel):
    """Schema for doctor information."""
    doctor_id: str
    email: str
    display_name: str
    tenant_id: str
    specialty: Optional[str] = None
    license_number: Optional[str] = None
    phone: Optional[str] = None
    status: str
    created_at: str
    model_config = ConfigDict(extra="allow")


# ============================================
# Doctor-Patient Relationship Schemas
# ============================================
class DoctorPatientCreateRequest(BaseModel):
    """Request schema to create doctor-patient relationship."""
    doctor_id: str
    patient_id: str
    tenant_id: str
    relationship_type: Literal["primary", "consulting", "transferred", "historical"] = "primary"
    notes: Optional[str] = None
    model_config = ConfigDict(extra="forbid")


class DoctorPatientResponse(BaseModel):
    """Response schema for doctor-patient relationship."""
    doctor_patient_id: str
    doctor_id: str
    patient_id: str
    tenant_id: str
    relationship_type: str
    start_date: str
    end_date: Optional[str] = None
    status: str
    notes: Optional[str] = None
    created_at: str
    model_config = ConfigDict(extra="allow")


class DoctorPatientWithDetails(BaseModel):
    """Doctor-patient relationship with detailed user/doctor information."""
    relationship: DoctorPatientResponse
    doctor: Optional[DoctorInfo] = None
    patient: Optional[UserInfo] = None


class DoctorCreatePatientRequest(BaseModel):
    """Request schema for doctor to create a new patient with diagnosis."""
    email: EmailStr
    display_name: str
    password: str = "123456"  # Default password
    diagnoses: Optional[List[DiagnosisData]] = Field(
        default=None,
        description="Initial diagnosis/symptom data for the patient"
    )
    relationship_type: Literal["primary", "consulting", "transferred", "historical"] = "primary"
    notes: Optional[str] = Field(default=None, description="Notes about the doctor-patient relationship")
    model_config = ConfigDict(extra="forbid")


class DoctorCreatePatientResponse(BaseModel):
    """Response schema for doctor creating a patient."""
    user: UserRegisterResponse
    diagnoses: List[DiagnosisResponse] = []
    relationship: DoctorPatientResponse
    model_config = ConfigDict(extra="allow")
    tenant: Optional[TenantInfo] = None
    model_config = ConfigDict(extra="allow")


# ============================================
# Patient-Tenant Relationship Schemas
# ============================================
class PatientTenantCreateRequest(BaseModel):
    """Request schema to create patient-tenant relationship."""
    patient_id: str
    tenant_id: str
    medical_record_number: Optional[str] = None
    notes: Optional[str] = None
    model_config = ConfigDict(extra="forbid")


class PatientTenantResponse(BaseModel):
    """Response schema for patient-tenant relationship."""
    patient_tenant_id: str
    patient_id: str
    tenant_id: str
    first_visit: str
    last_visit: Optional[str] = None
    visit_count: int
    status: str
    medical_record_number: Optional[str] = None
    notes: Optional[str] = None
    created_at: str
    updated_at: str
    model_config = ConfigDict(extra="allow")


# ============================================
# Existing Schemas
# ============================================
class ChatTurn(BaseModel):
    role: Literal["user", "assistant", "system"]
    content: str
    model_config = ConfigDict(extra="allow")


class Safety(BaseModel):
    action: Literal["allow", "template_only", "pii_protection", "helpful_response"]
    klass: Literal["allow", "pii_protection", "medical_advice", "crisis", "jailbreak"]
    reasons: List[str] = []
    severity: Literal["low", "high", "critical"] = "low"
    confidence: float = 0.7
    crisis_type: Optional[str] = None
    pii_detected: bool = False
    medical_advice_detected: bool = False
    template: Optional[str] = None
    component: Optional[str] = None  # Which component blocked: "input_guardrails", "fallback_local", "output_guardrails"
    model_config = ConfigDict(extra="allow")


class AnswerRequest(BaseModel):
    query: str
    hospital_id: Optional[str] = None
    tenant_id: Optional[str] = None  # alias accepted by API
    k: int = 20
    history: Optional[list] = None
    session_id: Optional[str] = None  # compat field (treated same as conversation_id)
    no_llm: bool = False
    context_strategy: Optional[str] = Field(default="recent")
    max_context_tokens: Optional[int] = Field(default=2000)
    user_id: Optional[str] = None
    conversation_id: Optional[str] = None
    diagnoses: Optional[List[DiagnosisDataForRequest]] = Field(
        default=None,
        description="User's diagnosis data for personalized responses"
    )
    model_config = ConfigDict(extra="allow")


class AnswerResponse(BaseModel):
    answer: str
    citations: List[Any]
    citation_urls: List[str] = []  # raw URLs for citations
    disclaimer: str
    prompt_id: Optional[str] = None
    latency_ms: Optional[int] = None
    k_used: Optional[int] = None
    moderation: Optional[Dict[str, Any]] = None
    session_id: Optional[str] = None  # mirror == conversation_id (compat)
    conversation_id: Optional[str] = None
    safety: Safety
