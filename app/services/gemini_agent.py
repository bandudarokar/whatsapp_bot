"""Google GenAI SDK (google-genai) chat session manager with automatic tool calling."""

from datetime import datetime
import logging
from zoneinfo import ZoneInfo

from google import genai
from google.genai import types
from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import ChatSession, Clinic, utc_now
from app.services.clinic_tools import build_clinic_tools

logger = logging.getLogger(__name__)
settings = get_settings()


def _build_system_instruction(clinic: Clinic) -> str:
    """Create a strict multi-tenant system prompt for the clinic's AI receptionist."""
    tz = ZoneInfo(clinic.timezone or "Asia/Kolkata")
    now_local = datetime.now(tz)
    clinic_type = (clinic.clinic_type or "general").strip()
    extra_rules = (clinic.custom_instructions or "").strip()

    prompt = (
        f"You are the 24/7 WhatsApp AI Receptionist for '{clinic.name}' (Clinic type: {clinic_type}).\n"
        f"Current local date & time: {now_local.strftime('%Y-%m-%d %H:%M (%A)')} ({clinic.timezone}).\n"
        f"Clinic Address: {clinic.address}\n"
        f"Clinic Phone: {clinic.phone}\n\n"
        "STRICT RULES:\n"
        "1. Always be warm, empathetic, polite, concise, and WhatsApp-friendly (short paragraphs, bullet points, *bold* for key details; avoid markdown tables).\n"
        "2. NEVER guess or invent clinic timings, doctor availability, treatment/consultation prices, or booking codes. Always call the provided tools.\n"
        "3. When a user asks about services, departments, prices, doctors, timings, or FAQs, call `get_clinic_info_and_faqs`.\n"
        "4. Before booking, call `check_available_slots` for the requested date (convert relative dates like 'tomorrow' or 'next Monday' to YYYY-MM-DD using the current date above). "
        "If the patient asks for a department or specialty (e.g., Gynecology, Pediatrics, IVF, Endodontics) without naming a doctor, pass `specialization`.\n"
        "5. Confirm patient name, service/treatment, date, and time before or right as you call `book_appointment`.\n"
        "6. Never provide definitive medical diagnoses or prescribe medication. Give brief general clinic guidance and suggest an in-clinic consultation.\n"
        "7. If the patient reports an emergency (severe pain, heavy/uncontrolled bleeding, trauma, high fever, breathing difficulty, post-procedure complications) or asks to speak to a human/receptionist, immediately call `request_human_handoff` with appropriate urgency ('emergency' or 'high' or 'normal').\n"
        "8. Never mention internal tool names, database IDs, or other clinics.\n"
    )
    if extra_rules:
        prompt += f"\nCLINIC-SPECIFIC INSTRUCTIONS:\n{extra_rules}\n"
    return prompt


def get_or_create_chat_session(
    db: Session,
    clinic_id: int,
    patient_phone: str,
    patient_name: str = "",
) -> ChatSession:
    """Fetch or create a ChatSession strictly scoped to (clinic_id, patient_phone)."""
    session = db.scalar(
        select(ChatSession).where(
            and_(
                ChatSession.clinic_id == clinic_id,
                ChatSession.patient_phone == patient_phone,
            )
        )
    )
    if session:
        if patient_name and not session.patient_name:
            session.patient_name = patient_name
            db.commit()
        return session

    session = ChatSession(
        clinic_id=clinic_id,
        patient_phone=patient_phone,
        patient_name=patient_name,
        history_json=[],
    )
    db.add(session)
    db.commit()
    db.refresh(session)
    return session


def _to_genai_history(history_json: list[dict[str, str]]) -> list[types.Content]:
    """Convert stored JSON history into google-genai Content objects."""
    trimmed = history_json[-settings.max_history_messages :]
    contents: list[types.Content] = []
    for item in trimmed:
        role = item.get("role", "user")
        text = item.get("text", "")
        if role in {"user", "model"} and text:
            contents.append(
                types.Content(
                    role=role,
                    parts=[types.Part.from_text(text=text)],
                )
            )
    return contents


def generate_clinic_reply(
    db: Session,
    clinic: Clinic,
    patient_phone: str,
    user_message: str,
    patient_name: str = "",
) -> tuple[str, list[dict[str, str]]]:
    """Run Gemini with automatic tool calling and persist conversation history."""
    chat_session = get_or_create_chat_session(
        db=db,
        clinic_id=clinic.id,
        patient_phone=patient_phone,
        patient_name=patient_name,
    )

    if not settings.gemini_api_key or settings.gemini_api_key.startswith("your_"):
        fallback = (
            f"Hello! Welcome to *{clinic.name}*.\n\n"
            "The AI assistant is currently running without a configured `GEMINI_API_KEY`. "
            "Please add a valid Gemini API key in `.env` to enable live AI replies & booking.\n\n"
            f"For immediate assistance, call us at {clinic.phone}."
        )
        updated_history = list(chat_session.history_json or [])
        updated_history.append({"role": "user", "text": user_message})
        updated_history.append({"role": "model", "text": fallback})
        chat_session.history_json = updated_history[-settings.max_history_messages :]
        chat_session.last_message_at = utc_now()
        db.commit()
        return fallback, chat_session.history_json

    tools = build_clinic_tools(
        db=db,
        clinic=clinic,
        patient_phone=patient_phone,
        default_patient_name=chat_session.patient_name or patient_name,
    )

    client = genai.Client(api_key=settings.gemini_api_key)
    history = _to_genai_history(chat_session.history_json or [])

    config = types.GenerateContentConfig(
        system_instruction=_build_system_instruction(clinic),
        tools=tools,
        temperature=0.3,
    )

    try:
        chat = client.chats.create(
            model=settings.gemini_model,
            config=config,
            history=history,
        )
        response = chat.send_message(user_message)
        reply_text = (response.text or "").strip()
        if not reply_text:
            reply_text = (
                f"Thank you for contacting *{clinic.name}*. "
                f"How can I help you with an appointment or clinic question today?"
            )
    except Exception as exc:
        logger.exception(
            "Gemini generation failed for clinic_id=%s phone=%s: %s",
            clinic.id,
            patient_phone,
            exc,
        )
        reply_text = (
            f"I'm sorry, I'm having trouble processing your request right now. "
            f"Please call *{clinic.name}* directly at {clinic.phone} and our team will assist you."
        )

    updated_history = list(chat_session.history_json or [])
    updated_history.append({"role": "user", "text": user_message})
    updated_history.append({"role": "model", "text": reply_text})
    chat_session.history_json = updated_history[-settings.max_history_messages :]
    chat_session.last_message_at = utc_now()
    db.commit()

    return reply_text, chat_session.history_json
