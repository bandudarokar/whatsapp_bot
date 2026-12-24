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


# ---------------------------------------------------------------------------
# Clinic Staff Dashboard Schemas
# ---------------------------------------------------------------------------


class StaffLoginRequest(BaseModel):
    username: str = Field(min_length=2, max_length=80)
    password: str = Field(min_length=1, max_length=128)


class StaffAppointmentStatusRequest(BaseModel):
    status: str = Field(pattern="^(confirmed|completed|cancelled)$")
    notes: str | None = Field(default=None, max_length=1000)


class StaffCreateAppointmentRequest(BaseModel):
    patient_name: str = Field(min_length=1, max_length=120)
    patient_phone: str = Field(min_length=5, max_length=32)
    treatment: str = Field(min_length=1, max_length=150)
    appointment_date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    appointment_time: str = Field(pattern=r"^\d{2}:\d{2}$")
    doctor_id: int | None = None
    notes: str = Field(default="", max_length=1000)


class StaffHandoffStatusRequest(BaseModel):
    status: str = Field(pattern="^(open|resolved)$")


class StaffUpdateCredentialsRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_username: str | None = Field(default=None, min_length=3, max_length=80)
    new_password: str | None = Field(default=None, min_length=6, max_length=128)


class StaffConsultAppointmentRequest(BaseModel):
    diagnosis: str = Field(default="", max_length=2000)
    prescription: str = Field(default="", max_length=2000)
    notes: str = Field(default="", max_length=1000)
    follow_up_date: str = Field(default="", pattern=r"^(\d{4}-\d{2}-\d{2})?$")
    mark_completed: bool = True


class BillItemSchema(BaseModel):
    description: str = Field(min_length=1, max_length=200)
    amount: float = Field(ge=0)


class StaffSaveBillRequest(BaseModel):
    items: list[BillItemSchema] = Field(min_length=1)
    discount: float = Field(default=0.0, ge=0)
    payment_mode: str = Field(default="cash", pattern="^(cash|upi|card|pending)$")
    payment_status: str = Field(default="paid", pattern="^(paid|unpaid)$")
    notes: str = Field(default="", max_length=500)
