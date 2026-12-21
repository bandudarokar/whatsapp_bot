"""Meta WhatsApp Cloud API client and webhook signature verification."""

import hashlib
import hmac
import logging
from typing import Any

import httpx

from app.config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()

WHATSAPP_MAX_TEXT_LENGTH = 4096


def verify_webhook_signature(
    payload_body: bytes,
    signature_header: str | None,
    app_secret: str | None = None,
) -> bool:
    """Verify Meta X-Hub-Signature-256 HMAC-SHA256 signature."""
    secret = app_secret if app_secret is not None else settings.whatsapp_app_secret
    if not secret:
        logger.warning("WHATSAPP_APP_SECRET is not configured; cannot verify signature.")
        return False

    if not signature_header or not signature_header.startswith("sha256="):
        return False

    received_sig = signature_header.removeprefix("sha256=").strip()
    expected_sig = hmac.new(
        secret.encode("utf-8"),
        payload_body,
        hashlib.sha256,
    ).hexdigest()

    return hmac.compare_digest(received_sig, expected_sig)


async def send_whatsapp_text_message(
    phone_number_id: str,
    to_phone: str,
    text: str,
    access_token: str | None = None,
) -> dict[str, Any]:
    """Send a WhatsApp text message using the official Meta Cloud API."""
    token = access_token or settings.whatsapp_access_token
    if not token:
        logger.warning(
            "No WhatsApp access token configured for phone_number_id=%s. Skipping outbound API call.",
            phone_number_id,
        )
        return {"skipped": True, "reason": "missing_access_token"}

    url = (
        f"https://graph.facebook.com/{settings.whatsapp_api_version}/"
        f"{phone_number_id}/messages"
    )
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }

    body_text = text.strip()
    if len(body_text) > WHATSAPP_MAX_TEXT_LENGTH:
        body_text = body_text[: WHATSAPP_MAX_TEXT_LENGTH - 3] + "..."

    payload = {
        "messaging_product": "whatsapp",
        "recipient_type": "individual",
        "to": to_phone,
        "type": "text",
        "text": {"preview_url": False, "body": body_text},
    }

    async with httpx.AsyncClient(timeout=15.0) as client:
        response = await client.post(url, headers=headers, json=payload)
        if response.status_code >= 400:
            logger.error(
                "Meta WhatsApp API error (%s): %s",
                response.status_code,
                response.text,
            )
            response.raise_for_status()
        return response.json()


async def mark_message_as_read(
    phone_number_id: str,
    message_id: str,
    access_token: str | None = None,
) -> None:
    """Mark an incoming WhatsApp message as read (best-effort)."""
    token = access_token or settings.whatsapp_access_token
    if not token:
        return

    url = (
        f"https://graph.facebook.com/{settings.whatsapp_api_version}/"
        f"{phone_number_id}/messages"
    )
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }
    payload = {
        "messaging_product": "whatsapp",
        "status": "read",
        "message_id": message_id,
    }

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            await client.post(url, headers=headers, json=payload)
    except Exception as exc:
        logger.debug("Failed to mark message %s as read: %s", message_id, exc)
