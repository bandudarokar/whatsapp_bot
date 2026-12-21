"""SQLAlchemy ORM models for multi-tenant dental clinic WhatsApp bot."""

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def utc_now() -> datetime:
    """Return timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


class Clinic(Base):
    """Clinic tenant isolated by clinic_id and Meta phone_number_id."""

    __tablename__ = "clinics"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    clinic_type: Mapped[str] = mapped_column(
        String(50), default="general"
    )  # e.g., dental, polyclinic, ivf, dermatology, general
    phone_number_id: Mapped[str] = mapped_column(
        String(64), unique=True, index=True, nullable=False
    )
    whatsapp_display_number: Mapped[str] = mapped_column(String(32), default="")
    whatsapp_access_token: Mapped[str | None] = mapped_column(Text, nullable=True)
    address: Mapped[str] = mapped_column(Text, default="")
    city: Mapped[str] = mapped_column(String(100), default="")
    phone: Mapped[str] = mapped_column(String(32), default="")
    email: Mapped[str] = mapped_column(String(120), default="")
    timezone: Mapped[str] = mapped_column(String(64), default="Asia/Kolkata")
    working_hours: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    services_faq: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    custom_instructions: Mapped[str] = mapped_column(Text, default="")
    slot_duration_minutes: Mapped[int] = mapped_column(Integer, default=30)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now
    )

    doctors: Mapped[list["Doctor"]] = relationship(
        back_populates="clinic", cascade="all, delete-orphan"
    )
    appointments: Mapped[list["Appointment"]] = relationship(
        back_populates="clinic", cascade="all, delete-orphan"
    )
    chat_sessions: Mapped[list["ChatSession"]] = relationship(
        back_populates="clinic", cascade="all, delete-orphan"
    )
    lead_handoffs: Mapped[list["LeadHandoff"]] = relationship(
        back_populates="clinic", cascade="all, delete-orphan"
    )


class Doctor(Base):
    """Doctor/specialist belonging to a specific clinic."""

    __tablename__ = "doctors"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    clinic_id: Mapped[int] = mapped_column(
        ForeignKey("clinics.id", ondelete="CASCADE"), index=True, nullable=False
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    department: Mapped[str] = mapped_column(String(100), default="")
    specialization: Mapped[str] = mapped_column(String(150), nullable=False)
    qualification: Mapped[str] = mapped_column(String(150), default="")
    available_days: Mapped[list[str]] = mapped_column(JSON, default=list)
    start_time: Mapped[str] = mapped_column(String(5), default="10:00")
    end_time: Mapped[str] = mapped_column(String(5), default="19:00")
    break_start: Mapped[str | None] = mapped_column(String(5), default="13:30")
    break_end: Mapped[str | None] = mapped_column(String(5), default="14:30")
    slot_duration_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    clinic: Mapped["Clinic"] = relationship(back_populates="doctors")
    appointments: Mapped[list["Appointment"]] = relationship(back_populates="doctor")


class Appointment(Base):
    """Patient appointment scoped strictly to a clinic."""

    __tablename__ = "appointments"
    __table_args__ = (
        Index(
            "ix_appointments_clinic_date_status",
            "clinic_id",
            "appointment_date",
            "status",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    clinic_id: Mapped[int] = mapped_column(
        ForeignKey("clinics.id", ondelete="CASCADE"), index=True, nullable=False
    )
    doctor_id: Mapped[int | None] = mapped_column(
        ForeignKey("doctors.id", ondelete="SET NULL"), nullable=True
    )
    booking_code: Mapped[str] = mapped_column(String(24), unique=True, index=True)
    patient_name: Mapped[str] = mapped_column(String(120), nullable=False)
    patient_phone: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    treatment: Mapped[str] = mapped_column(String(150), nullable=False)
    appointment_date: Mapped[str] = mapped_column(
        String(10), index=True, nullable=False
    )  # YYYY-MM-DD
    appointment_time: Mapped[str] = mapped_column(
        String(5), nullable=False
    )  # HH:MM (24-hour)
    status: Mapped[str] = mapped_column(
        String(20), default="confirmed", index=True
    )  # confirmed, cancelled, completed
    notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )

    clinic: Mapped["Clinic"] = relationship(back_populates="appointments")
    doctor: Mapped["Doctor | None"] = relationship(back_populates="appointments")


class ChatSession(Base):
    """Persistent conversation history per (clinic_id, patient_phone)."""

    __tablename__ = "chat_sessions"
    __table_args__ = (
        UniqueConstraint(
            "clinic_id", "patient_phone", name="uq_chat_session_clinic_phone"
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    clinic_id: Mapped[int] = mapped_column(
        ForeignKey("clinics.id", ondelete="CASCADE"), index=True, nullable=False
    )
    patient_phone: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    patient_name: Mapped[str] = mapped_column(String(120), default="")
    history_json: Mapped[list[dict[str, str]]] = mapped_column(JSON, default=list)
    last_message_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now
    )

    clinic: Mapped["Clinic"] = relationship(back_populates="chat_sessions")


class LeadHandoff(Base):
    """Escalation / callback request for human front-desk staff."""

    __tablename__ = "lead_handoffs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    clinic_id: Mapped[int] = mapped_column(
        ForeignKey("clinics.id", ondelete="CASCADE"), index=True, nullable=False
    )
    patient_phone: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    patient_name: Mapped[str] = mapped_column(String(120), default="")
    reason: Mapped[str] = mapped_column(String(255), nullable=False)
    urgency: Mapped[str] = mapped_column(String(20), default="normal")
    summary: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(20), default="open")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now
    )

    clinic: Mapped["Clinic"] = relationship(back_populates="lead_handoffs")


class ProcessedMessage(Base):
    """Idempotency log for Meta WhatsApp message IDs to prevent duplicate replies."""

    __tablename__ = "processed_messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    message_id: Mapped[str] = mapped_column(String(128), unique=True, index=True)
    clinic_id: Mapped[int] = mapped_column(
        ForeignKey("clinics.id", ondelete="CASCADE"), index=True, nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now
    )
