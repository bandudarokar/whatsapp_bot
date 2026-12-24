"""Password hashing and signed cookie session helpers for the clinic staff dashboard."""

import base64
import hashlib
import hmac
import json
import logging
import secrets
import time
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Clinic, Doctor

logger = logging.getLogger(__name__)

SESSION_COOKIE_NAME = "clinic_staff_session"
_PBKDF2_ITERATIONS = 120_000
_PROCESS_FALLBACK_SECRET = secrets.token_urlsafe(32)


def _get_signing_key() -> bytes:
    """Return HMAC signing key from settings, falling back to app secret or process key."""
    settings = get_settings()
    secret = (
        settings.staff_session_secret
        or settings.whatsapp_app_secret
        or settings.whatsapp_verify_token
        or _PROCESS_FALLBACK_SECRET
    )
    return secret.encode("utf-8")


def hash_password(password: str) -> str:
    """Hash a plaintext password using PBKDF2-HMAC-SHA256 with a random salt."""
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt.encode("utf-8"),
        _PBKDF2_ITERATIONS,
    ).hex()
    return f"pbkdf2_sha256${_PBKDF2_ITERATIONS}${salt}${digest}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a plaintext password against a stored PBKDF2 hash."""
    if not password or not stored_hash:
        return False
    parts = stored_hash.split("$")
    if len(parts) != 4 or parts[0] != "pbkdf2_sha256":
        return False
    try:
        iterations = int(parts[1])
    except ValueError:
        return False
    salt = parts[2]
    expected_digest = parts[3]
    actual_digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt.encode("utf-8"),
        iterations,
    ).hex()
    return hmac.compare_digest(actual_digest, expected_digest)


def create_session_token(
    clinic_id: int,
    username: str,
    role: str = "clinic",
    doctor_id: int | None = None,
) -> str:
    """Create a signed, expiring session token scoped to a clinic (and optional doctor)."""
    settings = get_settings()
    exp = int(time.time()) + max(1, settings.staff_session_ttl_hours) * 3600
    payload: dict[str, Any] = {
        "clinic_id": clinic_id,
        "username": username,
        "role": role,
        "doctor_id": doctor_id,
        "exp": exp,
    }
    payload_bytes = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    payload_b64 = base64.urlsafe_b64encode(payload_bytes).decode("ascii").rstrip("=")
    sig = hmac.new(_get_signing_key(), payload_b64.encode("ascii"), hashlib.sha256).digest()
    sig_b64 = base64.urlsafe_b64encode(sig).decode("ascii").rstrip("=")
    return f"{payload_b64}.{sig_b64}"


def verify_session_token(token: str | None) -> dict[str, Any] | None:
    """Verify a signed session token and return its payload if valid and unexpired."""
    if not token or "." not in token:
        return None
    payload_b64, sig_b64 = token.split(".", 1)
    expected_sig = hmac.new(
        _get_signing_key(), payload_b64.encode("ascii"), hashlib.sha256
    ).digest()
    expected_sig_b64 = base64.urlsafe_b64encode(expected_sig).decode("ascii").rstrip("=")
    if not hmac.compare_digest(sig_b64, expected_sig_b64):
        return None

    padded = payload_b64 + "=" * (-len(payload_b64) % 4)
    try:
        payload = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8"))
    except (ValueError, json.JSONDecodeError):
        return None

    if not isinstance(payload, dict):
        return None
    if int(payload.get("exp", 0)) < int(time.time()):
        return None
    if not isinstance(payload.get("clinic_id"), int):
        return None
    return payload


def ensure_clinic_staff_credentials(db: Session) -> None:
    """Populate default staff credentials for existing clinics and doctors missing them."""
    clinics = db.scalars(select(Clinic).order_by(Clinic.id.asc())).all()
    changed = False
    for clinic in clinics:
        if not clinic.staff_username:
            clinic.staff_username = f"clinic{clinic.id}"
            changed = True
        if not clinic.staff_password_hash:
            default_pw = f"clinic{clinic.id}@123"
            clinic.staff_password_hash = hash_password(default_pw)
            changed = True
            logger.info(
                "Initialized staff dashboard login for '%s' (id=%s): username='%s'",
                clinic.name,
                clinic.id,
                clinic.staff_username,
            )

    doctors = db.scalars(select(Doctor).order_by(Doctor.id.asc())).all()
    for doc in doctors:
        if not doc.username:
            doc.username = f"dr{doc.id}"
            changed = True
        if not doc.password_hash:
            doc.password_hash = hash_password(f"dr{doc.id}@123")
            changed = True
            logger.info(
                "Initialized doctor login for '%s' (id=%s): username='%s'",
                doc.name,
                doc.id,
                doc.username,
            )

    if changed:
        db.commit()
