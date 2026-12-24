"""Seed script creating the demo clinic ('SmileCare Dental Clinic, Wakad') and sample data."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import SessionLocal, init_db
from app.models import Clinic, Doctor
from app.services.staff_auth import hash_password


def seed_demo_clinics(db: Session) -> Clinic:
    """Idempotently seed demo clinics when the clinics table is empty."""
    existing = db.scalar(select(Clinic).order_by(Clinic.id.asc()).limit(1))
    if existing:
        return existing

    smilecare = Clinic(
        name="SmileCare Dental Clinic, Wakad",
        clinic_type="dental",
        phone_number_id="100000000000001",
        whatsapp_display_number="+91 98230 11223",
        address="Shop 204, 2nd Floor, Vision One Mall, Bhumkar Chowk, Wakad, Pune 411057",
        city="Pune",
        phone="+91 98230 11223",
        email="care@smilecarewakad.in",
        timezone="Asia/Kolkata",
        slot_duration_minutes=30,
        staff_username="smilecare",
        staff_password_hash=hash_password("smilecare123"),
        working_hours={
            "mon": "09:30-20:30",
            "tue": "09:30-20:30",
            "wed": "09:30-20:30",
            "thu": "09:30-20:30",
            "fri": "09:30-20:30",
            "sat": "09:30-20:30",
            "sun": "10:00-14:00",
        },
        services_faq={
            "treatments": [
                {
                    "name": "Dental Consultation & Check-up",
                    "price_range": "INR 300 - 500",
                    "duration_minutes": 20,
                    "description": "Comprehensive oral examination and digital X-ray assessment if needed.",
                },
                {
                    "name": "Scaling & Polishing (Teeth Cleaning)",
                    "price_range": "INR 1,200 - 1,800",
                    "duration_minutes": 30,
                    "description": "Ultrasonic tartar removal, stain removal, and gum health polishing.",
                },
                {
                    "name": "Root Canal Treatment (RCT)",
                    "price_range": "INR 4,500 - 8,000",
                    "duration_minutes": 45,
                    "description": "Single-sitting or multi-sitting painless rotary endodontics.",
                },
                {
                    "name": "Dental Implants",
                    "price_range": "INR 22,000 - 38,000",
                    "duration_minutes": 60,
                    "description": "Titanium biocompatible tooth replacement with ceramic crown options.",
                },
                {
                    "name": "Braces & Clear Aligners",
                    "price_range": "INR 35,000 - 1,20,000",
                    "duration_minutes": 45,
                    "description": "Metal, ceramic braces, and invisible clear aligners for teeth alignment.",
                },
                {
                    "name": "Teeth Whitening",
                    "price_range": "INR 6,500 - 10,000",
                    "duration_minutes": 45,
                    "description": "In-clinic LED teeth whitening for 3-5 shades brighter smile.",
                },
                {
                    "name": "Wisdom Tooth Extraction",
                    "price_range": "INR 2,500 - 7,500",
                    "duration_minutes": 45,
                    "description": "Simple or surgical impacted wisdom tooth removal under local anesthesia.",
                },
            ],
            "faqs": {
                "parking": "Free basement two-wheeler and four-wheeler parking is available at Vision One Mall.",
                "payment_modes": "UPI (GPay/PhonePe), Credit/Debit cards, Cash, and 0% EMI on treatments above INR 15,000.",
                "emergency_policy": "Same-day emergency slots are reserved daily for severe toothache, swelling, or broken tooth.",
                "sterilization": "Class-B autoclave sterilization and disposable gloves/drapes for every patient.",
                "sunday_hours": "Open on Sundays from 10:00 AM to 2:00 PM by appointment.",
            },
        },
        is_active=True,
    )
    db.add(smilecare)
    db.flush()

    doctors_smilecare = [
        Doctor(
            clinic_id=smilecare.id,
            name="Dr. Ananya Deshmukh",
            specialization="Endodontist & Cosmetic Dentist (Root Canal & Smile Design)",
            qualification="BDS, MDS (Conservative Dentistry & Endodontics)",
            available_days=["mon", "tue", "wed", "thu", "fri", "sat"],
            start_time="10:00",
            end_time="19:30",
            break_start="13:30",
            break_end="14:30",
            username="dr.ananya",
            password_hash=hash_password("doctor123"),
            is_active=True,
        ),
        Doctor(
            clinic_id=smilecare.id,
            name="Dr. Rohan Kulkarni",
            specialization="Oral & Maxillofacial Surgeon & Implantologist",
            qualification="BDS, MDS (Oral Surgery)",
            available_days=["mon", "wed", "fri", "sat", "sun"],
            start_time="10:00",
            end_time="14:00",
            break_start=None,
            break_end=None,
            username="dr.rohan",
            password_hash=hash_password("doctor123"),
            is_active=True,
        ),
        Doctor(
            clinic_id=smilecare.id,
            name="Dr. Meera Joshi",
            specialization="Orthodontist (Braces & Clear Aligners)",
            qualification="BDS, MDS (Orthodontics)",
            available_days=["tue", "thu", "sat"],
            start_time="15:00",
            end_time="20:00",
            break_start=None,
            break_end=None,
            username="dr.meera",
            password_hash=hash_password("doctor123"),
            is_active=True,
        ),
    ]
    db.add_all(doctors_smilecare)

    # Seed a second clinic to demonstrate strict multi-tenant isolation out of the box
    pearl_clinic = Clinic(
        name="PearlBright Dental Studio, Baner",
        clinic_type="dental",
        phone_number_id="100000000000002",
        whatsapp_display_number="+91 98230 99887",
        address="301, High Street Arcade, Baner Road, Pune 411045",
        city="Pune",
        phone="+91 98230 99887",
        email="hello@pearlbrightbaner.in",
        timezone="Asia/Kolkata",
        slot_duration_minutes=30,
        staff_username="pearlbright",
        staff_password_hash=hash_password("pearlbright123"),
        working_hours={
            "mon": "10:00-20:00",
            "tue": "10:00-20:00",
            "wed": "10:00-20:00",
            "thu": "10:00-20:00",
            "fri": "10:00-20:00",
            "sat": "10:00-18:00",
            "sun": "Closed",
        },
        services_faq={
            "treatments": [
                {
                    "name": "General Dental Check-up",
                    "price_range": "INR 400",
                    "duration_minutes": 30,
                    "description": "Routine dental exam and treatment planning.",
                },
                {
                    "name": "Laser Teeth Whitening",
                    "price_range": "INR 8,000 - 12,000",
                    "duration_minutes": 45,
                    "description": "Advanced laser whitening session.",
                },
            ],
            "faqs": {
                "parking": "Valet parking available at High Street Arcade.",
                "payment_modes": "UPI, Cards, and Cash accepted.",
            },
        },
        is_active=True,
    )
    db.add(pearl_clinic)
    db.flush()

    db.add(
        Doctor(
            clinic_id=pearl_clinic.id,
            name="Dr. Kabir Patil",
            specialization="Prosthodontist & Cosmetic Dentist",
            qualification="BDS, MDS",
            available_days=["mon", "tue", "wed", "thu", "fri", "sat"],
            start_time="10:00",
            end_time="18:00",
            break_start="13:30",
            break_end="14:30",
            username="dr.kabir",
            password_hash=hash_password("doctor123"),
            is_active=True,
        )
    )

    db.commit()
    db.refresh(smilecare)
    return smilecare


if __name__ == "__main__":
    init_db()
    with SessionLocal() as session:
        clinic = seed_demo_clinics(session)
        print(f"Seeded demo clinic: {clinic.name} (id={clinic.id}, phone_number_id={clinic.phone_number_id})")
