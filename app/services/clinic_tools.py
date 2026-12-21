"""Python tool functions for Gemini automatic function calling, strictly scoped to clinic_id."""

from datetime import datetime, timedelta
import secrets
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.models import Appointment, Clinic, Doctor, LeadHandoff

WEEKDAY_KEYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


def _parse_hhmm(value: str) -> datetime:
    return datetime.strptime(value.strip(), "%H:%M")


def _generate_booking_code(db: Session) -> str:
    """Generate a unique human-friendly appointment code like APT-4829."""
    for _ in range(10):
        code = f"APT-{secrets.randbelow(9000) + 1000}"
        exists = db.scalar(
            select(Appointment.id).where(Appointment.booking_code == code)
        )
        if not exists:
            return code
    return f"APT-{secrets.token_hex(3).upper()}"


def _compute_doctor_slots(
    clinic: Clinic,
    doctor: Doctor,
    date_str: str,
    booked_times: set[str],
) -> list[str]:
    """Compute available HH:MM slots for a doctor on a given date."""
    try:
        target_date = datetime.strptime(date_str, "%Y-%m-%d").date()
    except ValueError:
        return []

    day_key = WEEKDAY_KEYS[target_date.weekday()]
    if day_key not in (doctor.available_days or []):
        return []

    clinic_hours = (clinic.working_hours or {}).get(day_key, "Closed")
    if not clinic_hours or clinic_hours.lower() == "closed" or "-" not in clinic_hours:
        return []

    clinic_open_str, clinic_close_str = clinic_hours.split("-", 1)
    clinic_open = _parse_hhmm(clinic_open_str)
    clinic_close = _parse_hhmm(clinic_close_str)

    doc_start = max(_parse_hhmm(doctor.start_time), clinic_open)
    doc_end = min(_parse_hhmm(doctor.end_time), clinic_close)

    break_start = _parse_hhmm(doctor.break_start) if doctor.break_start else None
    break_end = _parse_hhmm(doctor.break_end) if doctor.break_end else None

    duration_minutes = doctor.slot_duration_minutes or clinic.slot_duration_minutes or 30
    step = timedelta(minutes=duration_minutes)
    now_local = datetime.now(ZoneInfo(clinic.timezone or "Asia/Kolkata"))
    is_today = target_date == now_local.date()

    slots: list[str] = []
    cursor = doc_start
    while cursor + step <= doc_end:
        slot_str = cursor.strftime("%H:%M")

        in_break = (
            break_start is not None
            and break_end is not None
            and break_start <= cursor < break_end
        )
        is_past_today = is_today and cursor.time() <= (
            now_local + timedelta(minutes=15)
        ).time()

        if not in_break and not is_past_today and slot_str not in booked_times:
            slots.append(slot_str)

        cursor += step

    return slots


def _filter_doctors(
    doctors: list[Doctor],
    doctor_name: str | None = None,
    specialization: str | None = None,
) -> list[Doctor]:
    """Filter active doctors by optional name and/or department/specialization."""
    filtered = doctors
    if doctor_name:
        needle = doctor_name.strip().lower()
        filtered = [d for d in filtered if needle in d.name.lower()]
    if specialization:
        spec_needle = specialization.strip().lower()
        filtered = [
            d
            for d in filtered
            if spec_needle in (d.specialization or "").lower()
            or spec_needle in (d.department or "").lower()
        ]
    return filtered


def build_clinic_tools(
    db: Session,
    clinic: Clinic,
    patient_phone: str,
    default_patient_name: str = "",
) -> list[Any]:
    """Return a list of Python tool callables bound to a single clinic_id and patient."""
    clinic_id = clinic.id

    def get_clinic_info_and_faqs() -> dict[str, Any]:
        """Get clinic details, address, working hours, doctors, treatments, pricing, and FAQs."""
        doctors = db.scalars(
            select(Doctor).where(
                and_(Doctor.clinic_id == clinic_id, Doctor.is_active.is_(True))
            )
        ).all()

        return {
            "clinic_name": clinic.name,
            "clinic_type": clinic.clinic_type,
            "address": clinic.address,
            "city": clinic.city,
            "phone": clinic.phone,
            "email": clinic.email,
            "timezone": clinic.timezone,
            "working_hours": clinic.working_hours,
            "doctors": [
                {
                    "name": d.name,
                    "department": d.department,
                    "specialization": d.specialization,
                    "qualification": d.qualification,
                    "available_days": d.available_days,
                    "timings": f"{d.start_time}-{d.end_time}",
                    "slot_duration_minutes": d.slot_duration_minutes
                    or clinic.slot_duration_minutes,
                }
                for d in doctors
            ],
            "services_and_faqs": clinic.services_faq,
        }

    def check_available_slots(
        date_str: str,
        doctor_name: str | None = None,
        specialization: str | None = None,
    ) -> dict[str, Any]:
        """Check available appointment slots for a date (YYYY-MM-DD), optionally filtered by doctor_name or specialization/department."""
        try:
            target_date = datetime.strptime(date_str.strip(), "%Y-%m-%d").date()
        except ValueError:
            return {
                "success": False,
                "error": "Invalid date format. Please use YYYY-MM-DD.",
            }

        tz = ZoneInfo(clinic.timezone or "Asia/Kolkata")
        today_local = datetime.now(tz).date()
        if target_date < today_local:
            return {
                "success": False,
                "error": f"Cannot check slots in the past ({date_str}). Today is {today_local.isoformat()}.",
            }

        doctors_query = select(Doctor).where(
            and_(Doctor.clinic_id == clinic_id, Doctor.is_active.is_(True))
        )
        doctors = _filter_doctors(
            list(db.scalars(doctors_query).all()),
            doctor_name=doctor_name,
            specialization=specialization,
        )

        if not doctors:
            return {
                "success": False,
                "error": "No matching active doctor found at this clinic.",
            }

        existing_appointments = db.scalars(
            select(Appointment).where(
                and_(
                    Appointment.clinic_id == clinic_id,
                    Appointment.appointment_date == date_str.strip(),
                    Appointment.status == "confirmed",
                )
            )
        ).all()

        booked_by_doctor: dict[int, set[str]] = {}
        for apt in existing_appointments:
            if apt.doctor_id is not None:
                booked_by_doctor.setdefault(apt.doctor_id, set()).add(
                    apt.appointment_time
                )

        availability: list[dict[str, Any]] = []
        for doc in doctors:
            slots = _compute_doctor_slots(
                clinic=clinic,
                doctor=doc,
                date_str=date_str.strip(),
                booked_times=booked_by_doctor.get(doc.id, set()),
            )
            if slots:
                availability.append(
                    {
                        "doctor_name": doc.name,
                        "department": doc.department,
                        "specialization": doc.specialization,
                        "available_slots": slots,
                    }
                )

        return {
            "success": True,
            "date": date_str.strip(),
            "clinic_name": clinic.name,
            "availability": availability,
        }

    def book_appointment(
        patient_name: str,
        treatment: str,
        date_str: str,
        time_str: str,
        doctor_name: str | None = None,
        specialization: str | None = None,
        notes: str = "",
    ) -> dict[str, Any]:
        """Book a confirmed appointment at this clinic for the patient."""
        clean_date = date_str.strip()
        clean_time = time_str.strip()
        clean_name = (patient_name or default_patient_name or "Patient").strip()

        try:
            target_date = datetime.strptime(clean_date, "%Y-%m-%d").date()
            _parse_hhmm(clean_time)
        except ValueError:
            return {
                "success": False,
                "error": "Invalid date or time format. Use YYYY-MM-DD and HH:MM (24-hour).",
            }

        tz = ZoneInfo(clinic.timezone or "Asia/Kolkata")
        if target_date < datetime.now(tz).date():
            return {"success": False, "error": "Cannot book an appointment in the past."}

        all_doctors = list(
            db.scalars(
                select(Doctor).where(
                    and_(Doctor.clinic_id == clinic_id, Doctor.is_active.is_(True))
                )
            ).all()
        )
        doctors = _filter_doctors(
            all_doctors,
            doctor_name=doctor_name,
            specialization=specialization,
        )
        if (doctor_name or specialization) and not doctors:
            return {
                "success": False,
                "error": (
                    f"No matching doctor found at {clinic.name} "
                    f"for doctor='{doctor_name or ''}' specialization='{specialization or ''}'."
                ),
            }

        chosen_doctor: Doctor | None = None
        for doc in doctors:
            booked = set(
                db.scalars(
                    select(Appointment.appointment_time).where(
                        and_(
                            Appointment.clinic_id == clinic_id,
                            Appointment.doctor_id == doc.id,
                            Appointment.appointment_date == clean_date,
                            Appointment.status == "confirmed",
                        )
                    )
                ).all()
            )
            valid_slots = _compute_doctor_slots(clinic, doc, clean_date, booked)
            if clean_time in valid_slots:
                chosen_doctor = doc
                break

        if not chosen_doctor:
            return {
                "success": False,
                "error": f"Slot {clean_time} on {clean_date} is unavailable. Please call check_available_slots first.",
            }

        booking_code = _generate_booking_code(db)
        appointment = Appointment(
            clinic_id=clinic_id,
            doctor_id=chosen_doctor.id,
            booking_code=booking_code,
            patient_name=clean_name,
            patient_phone=patient_phone,
            treatment=treatment.strip(),
            appointment_date=clean_date,
            appointment_time=clean_time,
            status="confirmed",
            notes=notes.strip(),
        )
        db.add(appointment)
        db.commit()
        db.refresh(appointment)

        return {
            "success": True,
            "booking_code": appointment.booking_code,
            "clinic_name": clinic.name,
            "clinic_address": clinic.address,
            "doctor_name": chosen_doctor.name,
            "patient_name": appointment.patient_name,
            "treatment": appointment.treatment,
            "date": appointment.appointment_date,
            "time": appointment.appointment_time,
            "status": appointment.status,
        }

    def list_my_appointments() -> dict[str, Any]:
        """List appointments for the current patient at this clinic."""
        appointments = db.scalars(
            select(Appointment)
            .where(
                and_(
                    Appointment.clinic_id == clinic_id,
                    Appointment.patient_phone == patient_phone,
                )
            )
            .order_by(Appointment.appointment_date.desc(), Appointment.appointment_time.desc())
            .limit(10)
        ).all()

        results = []
        for apt in appointments:
            results.append(
                {
                    "booking_code": apt.booking_code,
                    "treatment": apt.treatment,
                    "date": apt.appointment_date,
                    "time": apt.appointment_time,
                    "status": apt.status,
                    "doctor_name": apt.doctor.name if apt.doctor else "Assigned Doctor",
                }
            )
        return {"appointments": results}

    def reschedule_appointment(
        booking_code: str, new_date_str: str, new_time_str: str
    ) -> dict[str, Any]:
        """Reschedule an existing confirmed appointment by booking_code to a new date and time."""
        clean_code = booking_code.strip().upper()
        clean_date = new_date_str.strip()
        clean_time = new_time_str.strip()

        apt = db.scalar(
            select(Appointment).where(
                and_(
                    Appointment.clinic_id == clinic_id,
                    Appointment.patient_phone == patient_phone,
                    Appointment.booking_code == clean_code,
                )
            )
        )
        if not apt:
            return {
                "success": False,
                "error": f"No appointment found with booking code {clean_code}.",
            }
        if apt.status != "confirmed":
            return {
                "success": False,
                "error": f"Appointment {clean_code} is '{apt.status}' and cannot be rescheduled.",
            }

        doctor = apt.doctor
        if not doctor:
            return {"success": False, "error": "Assigned doctor is no longer active."}

        booked = set(
            db.scalars(
                select(Appointment.appointment_time).where(
                    and_(
                        Appointment.clinic_id == clinic_id,
                        Appointment.doctor_id == doctor.id,
                        Appointment.appointment_date == clean_date,
                        Appointment.status == "confirmed",
                        Appointment.id != apt.id,
                    )
                )
            ).all()
        )
        valid_slots = _compute_doctor_slots(clinic, doctor, clean_date, booked)
        if clean_time not in valid_slots:
            return {
                "success": False,
                "error": f"{clean_time} on {clean_date} is not available for {doctor.name}.",
            }

        apt.appointment_date = clean_date
        apt.appointment_time = clean_time
        db.commit()
        db.refresh(apt)

        return {
            "success": True,
            "booking_code": apt.booking_code,
            "doctor_name": doctor.name,
            "new_date": apt.appointment_date,
            "new_time": apt.appointment_time,
            "status": apt.status,
        }

    def cancel_appointment(booking_code: str, reason: str = "") -> dict[str, Any]:
        """Cancel an existing appointment by booking_code."""
        clean_code = booking_code.strip().upper()
        apt = db.scalar(
            select(Appointment).where(
                and_(
                    Appointment.clinic_id == clinic_id,
                    Appointment.patient_phone == patient_phone,
                    Appointment.booking_code == clean_code,
                )
            )
        )
        if not apt:
            return {
                "success": False,
                "error": f"No appointment found with booking code {clean_code}.",
            }
        if apt.status == "cancelled":
            return {
                "success": True,
                "message": f"Appointment {clean_code} was already cancelled.",
            }

        apt.status = "cancelled"
        if reason:
            apt.notes = f"{apt.notes} | Cancelled: {reason}".strip(" |")
        db.commit()

        return {
            "success": True,
            "booking_code": apt.booking_code,
            "status": "cancelled",
        }

    def request_human_handoff(
        reason: str, urgency: str = "normal", summary: str = ""
    ) -> dict[str, Any]:
        """Escalate to the clinic's human front-desk staff (emergencies, billing, callback)."""
        allowed_urgency = {"low", "normal", "high", "emergency"}
        clean_urgency = urgency.lower().strip()
        if clean_urgency not in allowed_urgency:
            clean_urgency = "normal"

        handoff = LeadHandoff(
            clinic_id=clinic_id,
            patient_phone=patient_phone,
            patient_name=default_patient_name or "Patient",
            reason=reason.strip()[:255],
            urgency=clean_urgency,
            summary=summary.strip(),
            status="open",
        )
        db.add(handoff)
        db.commit()
        db.refresh(handoff)

        return {
            "success": True,
            "handoff_id": handoff.id,
            "urgency": handoff.urgency,
            "clinic_phone": clinic.phone,
            "message": "Front-desk team has been notified and will reach out shortly.",
        }

    return [
        get_clinic_info_and_faqs,
        check_available_slots,
        book_appointment,
        list_my_appointments,
        reschedule_appointment,
        cancel_appointment,
        request_human_handoff,
    ]
