"""
Pydantic v2 request and response schemas for DermaScan AI REST API.
"""

from datetime import datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field, field_validator


class PredictionItem(BaseModel):
    category: str
    category_name: str
    short_name: str
    clinical_group: str
    probability: float = Field(..., ge=0.0, le=1.0)
    percentage: float = Field(..., ge=0.0, le=100.0)


class QualityAssessment(BaseModel):
    status: str  # "good", "warning", "unsuitable"
    is_suitable: bool
    warnings: List[str] = Field(default_factory=list)
    metrics: Dict[str, Any] = Field(default_factory=dict)


class UncertaintyAssessment(BaseModel):
    normalized_entropy: float = Field(..., ge=0.0, le=1.0)
    top2_margin: float = Field(..., ge=0.0, le=1.0)
    level: str  # "low" | "moderate" | "high"
    is_uncertain: bool
    message: str


class AnalysisResponse(BaseModel):
    id: int
    user_id: int
    analysis_mode: str = "dermoscopic"
    original_filename: Optional[str] = None
    image_url: str
    gradcam_url: Optional[str] = None
    prediction_status: str = "POSSIBLE LESION"  # "NORMAL" | "POSSIBLE LESION" | "INCONCLUSIVE"
    predicted_class: str = ""
    confidence: float = 0.0
    warning_message: str = ""
    predicted_category: str
    predicted_category_name: str
    predicted_short_name: str
    simple_name: str = ""
    clinical_group: str
    urgency: str = "routine"
    triage_note: str
    description: str
    clinical_assessment_summary: str = ""
    symptoms: List[str] = Field(default_factory=list)
    possible_causes: List[str] = Field(default_factory=list)
    diagnostic_methods_used_by_doctors: List[str] = Field(default_factory=list)
    differential_diagnoses: List[str] = Field(default_factory=list)
    common_body_sites: str = ""
    contagious_status: str = ""
    self_care_and_prevention: List[str] = Field(default_factory=list)
    when_to_seek_urgent_care: List[str] = Field(default_factory=list)
    recommended_next_steps: List[str] = Field(default_factory=list)
    ui_labels: Dict[str, str] = Field(default_factory=dict)
    confidence_score: float
    confidence_percentage: float
    uncertainty: Optional[UncertaintyAssessment] = None
    screening_assessment: Optional[Dict[str, Any]] = None
    ood_assessment: Optional[Dict[str, Any]] = None
    top_predictions: List[PredictionItem]
    all_predictions: List[PredictionItem]
    analysis_date: datetime
    model_version: str
    image_quality_status: str
    quality_assessment: QualityAssessment
    unsuitable_flag: bool
    general_observations: List[str] = Field(default_factory=list)
    educational_recommendations: List[str] = Field(default_factory=list)
    precautions: List[str] = Field(default_factory=list)
    model_limitations: List[str]
    medical_disclaimer: str
    report_url: str
    research_contribution_id: Optional[int] = None
    clinical_intake: Optional[Dict[str, Any]] = None
    lesion_spot_id: Optional[int] = None
    sbar_summary: Optional[Dict[str, str]] = None
    doctor_questions: List[str] = Field(default_factory=list)
    diagnosis_profile: Optional[Dict[str, Any]] = None
    icd10_codes: List[str] = Field(default_factory=list)
    source_urls: List[str] = Field(default_factory=list)
    live_update_summary: Optional[str] = None
    live_sources: List[Dict[str, Any]] = Field(default_factory=list)
    last_live_refresh_at: Optional[str] = None
    tier: Optional[str] = None


class HistorySummaryItem(BaseModel):
    id: int
    original_filename: Optional[str] = None
    image_url: str
    gradcam_url: Optional[str] = None
    prediction_status: str = "POSSIBLE LESION"
    predicted_class: str = ""
    confidence: float = 0.0
    warning_message: str = ""
    predicted_category: str
    predicted_category_name: str
    predicted_short_name: str
    confidence_score: float
    confidence_percentage: float
    analysis_date: datetime
    model_version: str
    image_quality_status: str
    unsuitable_flag: bool
    report_url: str
    lesion_spot_id: Optional[int] = None
    body_region: Optional[str] = None


class HistoryListResponse(BaseModel):
    total: int
    items: List[HistorySummaryItem]


class DeleteResponse(BaseModel):
    status: str
    deleted_id: int
    message: str


class UnsuitableFlagRequest(BaseModel):
    unsuitable: bool = True


class UserCreateRequest(BaseModel):
    username: str = Field(..., min_length=3, max_length=64)
    email: str = Field(..., min_length=5, max_length=120)
    password: str = Field(..., min_length=6, max_length=128)
    phone_number: Optional[str] = Field(default=None, max_length=32)

    @field_validator("email")
    @classmethod
    def validate_email(cls, v: str) -> str:
        if "@" not in v or "." not in v.split("@")[-1]:
            raise ValueError("Invalid email address format.")
        return v.strip().lower()


class UserLoginRequest(BaseModel):
    username: str
    password: str


class UserResponse(BaseModel):
    id: int
    username: str
    email: str
    phone_number: Optional[str] = None
    email_verified: bool = False
    phone_verified: bool = False
    google_linked: bool = False
    google_email: Optional[str] = None
    auth_provider: str = "password"
    created_at: datetime

    @field_validator("email_verified", "phone_verified", "google_linked", mode="before")
    @classmethod
    def _coerce_bool(cls, v: Any) -> bool:
        return bool(v)


class HealthResponse(BaseModel):
    status: str
    app_name: str
    offline_ready: bool
    database_connected: bool
    database_path: str
    model_loaded: bool
    model_version: Optional[str] = None
    device: str
    external_integrations: Dict[str, bool]
    timestamp: datetime


class StatisticsResponse(BaseModel):
    total_analyses: int
    analyses_today: int
    average_confidence: float
    quality_breakdown: Dict[str, int]
    category_breakdown: List[Dict[str, Any]]
    analysis_trends: List[Dict[str, Any]] = Field(default_factory=list)
    recent_analyses: List[HistorySummaryItem]
    database_status: Dict[str, Any]
