"""
SQLAlchemy ORM models for DermaScan AI offline SQLite database.

Tables:
- users (USERS)
- analysis_records (ANALYSIS_RECORDS)
- prediction_details (PREDICTION_DETAILS)
"""

from datetime import datetime, timezone
from sqlalchemy import (
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import relationship

from app.database.db import Base


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    username = Column(String(64), unique=True, nullable=False, index=True)
    email = Column(String(120), unique=True, nullable=False, index=True)
    password_hash = Column(String(255), nullable=False)
    created_at = Column(DateTime(timezone=True), default=_utc_now, nullable=False)

    analyses = relationship(
        "AnalysisRecord",
        back_populates="user",
        cascade="all, delete-orphan",
    )


class AnalysisRecord(Base):
    __tablename__ = "analysis_records"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    image_path = Column(String(512), nullable=False)
    gradcam_path = Column(String(512), nullable=True)
    original_filename = Column(String(255), nullable=True)
    predicted_category = Column(String(64), nullable=False, index=True)
    confidence_score = Column(Float, nullable=False)
    analysis_date = Column(DateTime(timezone=True), default=_utc_now, nullable=False, index=True)
    model_version = Column(String(128), nullable=False)
    image_quality_status = Column(String(32), nullable=False, default="good")
    quality_details_json = Column(Text, nullable=True)
    unsuitable_flag = Column(Integer, nullable=False, default=0)

    user = relationship("User", back_populates="analyses")
    prediction_details = relationship(
        "PredictionDetail",
        back_populates="analysis",
        cascade="all, delete-orphan",
        order_by="desc(PredictionDetail.probability)",
    )


class PredictionDetail(Base):
    __tablename__ = "prediction_details"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    analysis_id = Column(
        Integer,
        ForeignKey("analysis_records.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    category = Column(String(64), nullable=False)
    probability = Column(Float, nullable=False)

    analysis = relationship("AnalysisRecord", back_populates="prediction_details")


class ResearchContribution(Base):
    """
    Isolated, anonymized research image contribution with explicit consent,
    expert annotation, and independent label verification workflow.
    AI predictions are stored ONLY as read-only suggestions and NEVER used as
    ground truth for training.
    """

    __tablename__ = "research_contributions"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    analysis_id = Column(
        Integer,
        ForeignKey("analysis_records.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    analysis_mode = Column(String(32), nullable=False, default="dermoscopic", index=True)
    anon_image_path = Column(String(512), nullable=False)
    image_sha256 = Column(String(64), nullable=False, index=True)
    ai_suggested_category = Column(String(64), nullable=True)

    # Explicit opt-in consent & revocation audit trail
    consent_granted = Column(Integer, nullable=False, default=1)
    consent_version = Column(String(32), nullable=False, default="v1.0")
    consent_timestamp = Column(DateTime(timezone=True), default=_utc_now, nullable=False)
    consent_revoked = Column(Integer, nullable=False, default=0)
    revoked_at = Column(DateTime(timezone=True), nullable=True)

    # Two-stage governance: pending_annotation -> annotated -> verified | rejected | revoked
    status = Column(String(32), nullable=False, default="pending_annotation", index=True)

    # Stage 1: Expert annotation
    expert_label = Column(String(64), nullable=True, index=True)
    annotator_name = Column(String(120), nullable=True)
    annotation_notes = Column(Text, nullable=True)
    annotated_at = Column(DateTime(timezone=True), nullable=True)

    # Stage 2: Independent label verification
    verified_by = Column(String(120), nullable=True)
    verification_notes = Column(Text, nullable=True)
    verified_at = Column(DateTime(timezone=True), nullable=True)

    created_at = Column(DateTime(timezone=True), default=_utc_now, nullable=False)


class DatasetVersion(Base):
    """Immutable versioned training dataset snapshot built strictly from verified labels."""

    __tablename__ = "dataset_versions"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    version_tag = Column(String(64), unique=True, nullable=False, index=True)
    mode = Column(String(32), nullable=False, index=True)
    manifest_path = Column(String(512), nullable=False)
    base_dataset_name = Column(String(128), nullable=False)
    added_verified_count = Column(Integer, nullable=False, default=0)
    total_samples = Column(Integer, nullable=False, default=0)
    class_counts_json = Column(Text, nullable=False, default="{}")
    dataset_sha256 = Column(String(64), nullable=False)
    notes = Column(Text, nullable=True)
    created_by = Column(String(120), nullable=False, default="mlops_reviewer")
    created_at = Column(DateTime(timezone=True), default=_utc_now, nullable=False)


class ModelVersion(Base):
    """Local model registry tracking production, candidate, archived, and rolled-back models."""

    __tablename__ = "model_versions"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    version_tag = Column(String(128), unique=True, nullable=False, index=True)
    mode = Column(String(32), nullable=False, index=True)
    architecture = Column(String(128), nullable=False, default="EfficientNet-B0")
    checkpoint_path = Column(String(512), nullable=False)
    metrics_path = Column(String(512), nullable=True)
    dataset_version_id = Column(
        Integer,
        ForeignKey("dataset_versions.id", ondelete="SET NULL"),
        nullable=True,
    )
    parent_version_tag = Column(String(128), nullable=True)

    # active | candidate | archived | training | failed
    status = Column(String(32), nullable=False, default="candidate", index=True)
    is_active = Column(Integer, nullable=False, default=0, index=True)

    accuracy = Column(Float, nullable=True)
    macro_f1 = Column(Float, nullable=True)
    macro_sensitivity = Column(Float, nullable=True)
    macro_specificity = Column(Float, nullable=True)
    calibration_ece = Column(Float, nullable=True)
    training_epochs = Column(Integer, nullable=True)
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=_utc_now, nullable=False)
    promoted_at = Column(DateTime(timezone=True), nullable=True)


class SyncRecord(Base):
    """
    Explicit-consent optional synchronization & backup queue for hybrid mode.
    Personal skin images are NEVER queued or uploaded automatically; every item
    requires explicit user approval (`user_approved = 1`).
    """

    __tablename__ = "sync_records"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    analysis_id = Column(
        Integer,
        ForeignKey("analysis_records.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    user_approved = Column(Integer, nullable=False, default=0)
    include_image = Column(Integer, nullable=False, default=0)
    # pending | synced | failed | cancelled
    sync_status = Column(String(32), nullable=False, default="pending", index=True)
    target_provider = Column(String(64), nullable=False, default="local_backup_vault")
    backup_checksum = Column(String(64), nullable=True)
    backup_path = Column(String(512), nullable=True)
    last_error = Column(Text, nullable=True)
    queued_at = Column(DateTime(timezone=True), default=_utc_now, nullable=False)
    synced_at = Column(DateTime(timezone=True), nullable=True)


class BotKnowledgeItem(Base):
    """
    User-taught personal bot memories, facts, preferences, and custom Q&As.
    Immediately injected into personal bot context and automatically included
    whenever `backend/ml/train_personal_bot.py` re-trains the local LoRA adapter.
    """

    __tablename__ = "bot_knowledge_items"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    topic = Column(String(120), nullable=False, index=True)
    instruction = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), default=_utc_now, nullable=False)
