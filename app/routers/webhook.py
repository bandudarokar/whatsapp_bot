"""Meta WhatsApp Cloud API webhook router (GET verification & POST async message handler)."""

import asyncio
import hmac
import logging

from fastapi import APIRouter, BackgroundTasks, Header, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse
from sqlalchemy import and_, select

from app.config import get_settings
from app.database import SessionLocal
from app.models import Clinic, ProcessedMessage
from app.schemas import WhatsAppMessage, WhatsAppWebhookPayload
from app.services.gemini_agent import generate_clinic_reply
from app.services.whatsapp_service import (
    mark_message_as_read,
    send_whatsapp_text_message,
    verify_webhook_signature,
)

logger = logging.getLogger(__name__)
settings = get_settings()

router = APIRouter(tags=["WhatsApp Webhook"])


def _extract_message_text(msg: WhatsAppMessage) -> str | None:
    """Extract user text from standard text, interactive reply, or quick-reply button."""
    if msg.type == "text" and msg.text:
        return msg.text.body.strip()
    if msg.type == "interactive" and msg.interactive:
        if msg.interactive.button_reply and msg.interactive.button_reply.title:
            return msg.interactive.button_reply.title.strip()
        if msg.interactive.list_reply and msg.interactive.list_reply.title:
            return msg.interactive.list_reply.title.strip()
    if msg.type == "button" and msg.button and msg.button.text:
        return msg.button.text.strip()
    return None


async def _process_incoming_message(
    phone_number_id: str,
    patient_phone: str,
    patient_name: str,
    message: WhatsAppMessage,
) -> None:
    """Process a single inbound WhatsApp message asynchronously in the background."""
    with SessionLocal() as db:
        clinic = db.scalar(
            select(Clinic).where(
                and_(
                    Clinic.phone_number_id == phone_number_id,
                    Clinic.is_active.is_(True),
                )
            )
        )
        if not clinic:
            logger.warning(
                "Received webhook for unknown/inactive phone_number_id=%s",
                phone_number_id,
            )
            return

        # Idempotency check against Meta webhook retries
        already_processed = db.scalar(
            select(ProcessedMessage.id).where(
                ProcessedMessage.message_id == message.id
            )
        )
        if already_processed:
            logger.info("Skipping duplicate WhatsApp message_id=%s", message.id)
            return

        db.add(ProcessedMessage(message_id=message.id, clinic_id=clinic.id))
        db.commit()

        await mark_message_as_read(
            phone_number_id=phone_number_id,
            message_id=message.id,
            access_token=clinic.whatsapp_access_token,
        )

        user_text = _extract_message_text(message)
        if not user_text:
            reply_text = (
                f"Hi {patient_name or 'there'}! I can currently read text messages only. "
                "Please type your question or appointment request and I'll be happy to help."
            )
        else:
            reply_text, _ = await asyncio.to_thread(
                generate_clinic_reply,
                db,
                clinic,
                patient_phone,
                user_text,
                patient_name,
            )

        await send_whatsapp_text_message(
            phone_number_id=clinic.phone_number_id,
            to_phone=patient_phone,
            text=reply_text,
            access_token=clinic.whatsapp_access_token,
        )


@router.get("/webhook", response_class=PlainTextResponse)
async def verify_webhook(
    hub_mode: str = Query(..., alias="hub.mode"),
    hub_verify_token: str = Query(..., alias="hub.verify_token"),
    hub_challenge: str = Query(..., alias="hub.challenge"),
) -> PlainTextResponse:
    """Meta WhatsApp Cloud API webhook verification endpoint."""
    if hub_mode == "subscribe" and hmac.compare_digest(
        hub_verify_token, settings.whatsapp_verify_token
    ):
        logger.info("Meta webhook verified successfully.")
        return PlainTextResponse(content=hub_challenge, status_code=200)

    logger.warning("Meta webhook verification failed (mode=%s).", hub_mode)
    raise HTTPException(status_code=403, detail="Webhook verification failed.")


@router.post("/webhook")
async def receive_webhook(
    request: Request,
    background_tasks: BackgroundTasks,
    x_hub_signature_256: str | None = Header(default=None, alias="X-Hub-Signature-256"),
) -> dict[str, str]:
    """Receive Meta WhatsApp Cloud API events and process messages asynchronously."""
    raw_body = await request.body()

    if settings.verify_webhook_signature:
        if not verify_webhook_signature(raw_body, x_hub_signature_256):
            raise HTTPException(status_code=403, detail="Invalid X-Hub-Signature-256.")

    try:
        payload = WhatsAppWebhookPayload.model_validate_json(raw_body)
    except Exception as exc:
        logger.warning("Invalid webhook payload: %s", exc)
        raise HTTPException(status_code=400, detail="Malformed webhook payload.") from exc

    if payload.object != "whatsapp_business_account":
        return {"status": "ignored"}

    for entry in payload.entry:
        for change in entry.changes:
            if change.field != "messages":
                continue
            value = change.value
            phone_number_id = value.metadata.phone_number_id
            if not value.messages:
                continue

            contacts_map: dict[str, str] = {}
            for contact in value.contacts or []:
                if contact.wa_id and contact.profile and contact.profile.name:
                    contacts_map[contact.wa_id] = contact.profile.name

            for msg in value.messages:
                patient_name = contacts_map.get(msg.from_, "")
                background_tasks.add_task(
                    _process_incoming_message,
                    phone_number_id,
                    msg.from_,
                    patient_name,
                    msg,
                )

    return {"status": "ok"}
