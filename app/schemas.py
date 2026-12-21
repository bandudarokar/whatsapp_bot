"""Pydantic schemas for Meta WhatsApp Cloud API webhooks, simulator, and clinic data."""

from typing import Any
from pydantic import BaseModel, ConfigDict, Field


# ---------------------------------------------------------------------------
# Meta WhatsApp Cloud API Webhook Schemas
# ---------------------------------------------------------------------------


class WhatsAppText(BaseModel):
    body: str


class WhatsAppInteractiveReply(BaseModel):
    id: str | None = None
    title: str | None = None


class WhatsAppInteractive(BaseModel):
    type: str | None = None
    button_reply: WhatsAppInteractiveReply | None = None
    list_reply: WhatsAppInteractiveReply | None = None


class WhatsAppButton(BaseModel):
    text: str | None = None
    payload: str | None = None


class WhatsAppMessage(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: str
    from_: str = Field(alias="from")
    timestamp: str | None = None
    type: str
    text: WhatsAppText | None = None
    interactive: WhatsAppInteractive | None = None
    button: WhatsAppButton | None = None


class WhatsAppProfile(BaseModel):
    name: str | None = None


class WhatsAppContact(BaseModel):
    profile: WhatsAppProfile | None = None
    wa_id: str | None = None


class WhatsAppMetadata(BaseModel):
    display_phone_number: str | None = None
    phone_number_id: str


class WhatsAppValue(BaseModel):
    messaging_product: str | None = None
    metadata: WhatsAppMetadata
    contacts: list[WhatsAppContact] | None = None
    messages: list[WhatsAppMessage] | None = None
    statuses: list[dict[str, Any]] | None = None


class WhatsAppChange(BaseModel):
    value: WhatsAppValue
    field: str


class WhatsAppEntry(BaseModel):
    id: str
    changes: list[WhatsAppChange]


class WhatsAppWebhookPayload(BaseModel):
    object: str
    entry: list[WhatsAppEntry]


# ---------------------------------------------------------------------------
# Simulator & API Schemas
# ---------------------------------------------------------------------------


class SimulatorMessageRequest(BaseModel):
    clinic_id: int
    patient_phone: str = Field(min_length=5, max_length=32)
    patient_name: str = Field(default="Test Patient", max_length=120)
    message: str = Field(min_length=1, max_length=2000)


class SimulatorMessageResponse(BaseModel):
    clinic_id: int
    clinic_name: str
    patient_phone: str
    reply: str
    history: list[dict[str, str]]


class SimulatorResetRequest(BaseModel):
    clinic_id: int
    patient_phone: str


class ClinicSummary(BaseModel):
    id: int
    name: str
    clinic_type: str = "general"
    phone_number_id: str
    city: str
    phone: str
    address: str


class HealthResponse(BaseModel):
    status: str
    app_name: str
    environment: str
    clinics_count: int
