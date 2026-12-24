"""Tests for clinic-scoped Staff Dashboard authentication and tenant isolation."""

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app
from app.models import Appointment, Clinic, Doctor, LeadHandoff
from app.seed import seed_demo_clinics


@pytest.fixture()
def client_and_db():
    """Create an isolated in-memory SQLite DB and TestClient for dashboard tests."""
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )
    TestingSessionLocal = sessionmaker(
        autocommit=False, autoflush=False, bind=engine, expire_on_commit=False
    )
    Base.metadata.create_all(bind=engine)

    with TestingSessionLocal() as db:
        seed_demo_clinics(db)
        clinics = db.query(Clinic).order_by(Clinic.id.asc()).all()
        c1, c2 = clinics[0], clinics[1]
        today_str = datetime.now(ZoneInfo("Asia/Kolkata")).strftime("%Y-%m-%d")

        db.add_all(
            [
                Appointment(
                    clinic_id=c1.id,
                    booking_code="APT-1001",
                    patient_name="Aarav Sharma",
                    patient_phone="+919800000001",
                    treatment="Root Canal Treatment",
                    appointment_date=today_str,
                    appointment_time="10:30",
                    status="confirmed",
                ),
                Appointment(
                    clinic_id=c2.id,
                    booking_code="APT-2001",
                    patient_name="Neha Joshi",
                    patient_phone="+919800000002",
                    treatment="Laser Teeth Whitening",
                    appointment_date=today_str,
                    appointment_time="11:00",
                    status="confirmed",
                ),
            ]
        )
        db.add_all(
            [
                LeadHandoff(
                    clinic_id=c1.id,
                    patient_phone="+919800000003",
                    patient_name="Rohan Verma",
                    reason="Severe toothache",
                    urgency="emergency",
                    summary="Swelling since morning",
                    status="open",
                ),
                LeadHandoff(
                    clinic_id=c2.id,
                    patient_phone="+919800000004",
                    patient_name="Priya Nair",
                    reason="Insurance query",
                    urgency="normal",
                    summary="Asked about cashless",
                    status="open",
                ),
            ]
        )
        db.commit()

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as client:
        yield client, TestingSessionLocal
    app.dependency_overrides.clear()


def test_dashboard_requires_authentication(client_and_db) -> None:
    client, _ = client_and_db
    root_resp = client.get("/", follow_redirects=False)
    assert root_resp.status_code in (302, 307)
    assert root_resp.headers["location"] == "/dashboard"
    assert client.get("/dashboard").status_code == 200
    assert client.get("/dashboard/api/me").status_code == 401
    assert client.get("/dashboard/api/appointments").status_code == 401
    assert client.get("/dashboard/api/handoffs").status_code == 401


def test_clinic_wise_login_and_tenant_isolation(client_and_db) -> None:
    client, SessionLocal = client_and_db

    bad = client.post(
        "/dashboard/api/login",
        json={"username": "smilecare", "password": "wrong-password"},
    )
    assert bad.status_code == 401

    ok = client.post(
        "/dashboard/api/login",
        json={"username": "smilecare", "password": "smilecare123"},
    )
    assert ok.status_code == 200
    assert ok.json()["staff_username"] == "smilecare"

    apts_resp = client.get("/dashboard/api/appointments?date_filter=today")
    assert apts_resp.status_code == 200
    apts_data = apts_resp.json()
    assert apts_data["summary"]["today_total"] == 1
    assert len(apts_data["appointments"]) == 1
    assert apts_data["appointments"][0]["booking_code"] == "APT-1001"

    handoffs_resp = client.get("/dashboard/api/handoffs")
    assert handoffs_resp.status_code == 200
    assert len(handoffs_resp.json()["handoffs"]) == 1
    assert handoffs_resp.json()["handoffs"][0]["patient_name"] == "Rohan Verma"

    # Clinic 1 cannot modify Clinic 2's appointment or handoff
    with SessionLocal() as db:
        c2_apt = db.query(Appointment).filter_by(booking_code="APT-2001").one()
        c2_handoff = db.query(LeadHandoff).filter_by(patient_name="Priya Nair").one()

    cross_apt = client.patch(
        f"/dashboard/api/appointments/{c2_apt.id}/status",
        json={"status": "completed"},
    )
    assert cross_apt.status_code == 404

    cross_handoff = client.patch(
        f"/dashboard/api/handoffs/{c2_handoff.id}/status",
        json={"status": "resolved"},
    )
    assert cross_handoff.status_code == 404

    # Clinic 1 can complete its own appointment
    own_apt_id = apts_data["appointments"][0]["id"]
    upd = client.patch(
        f"/dashboard/api/appointments/{own_apt_id}/status",
        json={"status": "completed"},
    )
    assert upd.status_code == 200
    assert upd.json()["status"] == "completed"


def test_update_credentials_and_logout(client_and_db) -> None:
    client, _ = client_and_db

    assert (
        client.post(
            "/dashboard/api/login",
            json={"username": "pearlbright", "password": "pearlbright123"},
        ).status_code
        == 200
    )

    cred_resp = client.post(
        "/dashboard/api/credentials",
        json={
            "current_password": "pearlbright123",
            "new_username": "pearl_admin",
            "new_password": "newsecretpassword",
        },
    )
    assert cred_resp.status_code == 200
    assert cred_resp.json()["staff_username"] == "pearl_admin"

    assert client.post("/dashboard/api/logout").status_code == 200
    assert client.get("/dashboard/api/me").status_code == 401

    assert (
        client.post(
            "/dashboard/api/login",
            json={"username": "pearl_admin", "password": "newsecretpassword"},
        ).status_code
        == 200
    )


def test_staff_manual_booking_and_double_booking_guard(client_and_db) -> None:
    client, _ = client_and_db

    assert (
        client.post(
            "/dashboard/api/login",
            json={"username": "smilecare", "password": "smilecare123"},
        ).status_code
        == 200
    )

    me = client.get("/dashboard/api/me").json()
    today_str = me["today"]
    doctor_id = me["doctors"][0]["id"]

    created = client.post(
        "/dashboard/api/appointments",
        json={
            "patient_name": "Walk-in Patient",
            "patient_phone": "+919876543210",
            "treatment": "Dental Consultation",
            "doctor_id": doctor_id,
            "appointment_date": today_str,
            "appointment_time": "16:00",
            "notes": "Walk-in reception booking",
        },
    )
    assert created.status_code == 201
    assert created.json()["booking_code"].startswith("APT-")

    # Double-booking the same doctor at the same date and time is rejected
    dup = client.post(
        "/dashboard/api/appointments",
        json={
            "patient_name": "Another Patient",
            "patient_phone": "+919876543211",
            "treatment": "Scaling",
            "doctor_id": doctor_id,
            "appointment_date": today_str,
            "appointment_time": "16:00",
        },
    )
    assert dup.status_code == 409


def test_doctor_login_isolation_and_consultation(client_and_db) -> None:
    client, SessionLocal = client_and_db

    with SessionLocal() as db:
        ananya = db.query(Doctor).filter_by(username="dr.ananya").one()
        rohan = db.query(Doctor).filter_by(username="dr.rohan").one()
        today_str = datetime.now(ZoneInfo("Asia/Kolkata")).strftime("%Y-%m-%d")
        a1 = Appointment(
            clinic_id=ananya.clinic_id,
            doctor_id=ananya.id,
            booking_code="APT-3001",
            patient_name="Meena Patient",
            patient_phone="+919811111111",
            treatment="Root Canal Treatment",
            appointment_date=today_str,
            appointment_time="12:00",
            status="confirmed",
        )
        a2 = Appointment(
            clinic_id=rohan.clinic_id,
            doctor_id=rohan.id,
            booking_code="APT-3002",
            patient_name="Suresh Patient",
            patient_phone="+919822222222",
            treatment="Tooth Extraction",
            appointment_date=today_str,
            appointment_time="12:30",
            status="confirmed",
        )
        db.add_all([a1, a2])
        db.commit()
        a1_id, a2_id = a1.id, a2.id

    login = client.post(
        "/dashboard/api/login",
        json={"username": "dr.ananya", "password": "doctor123"},
    )
    assert login.status_code == 200
    assert login.json()["role"] == "doctor"

    me = client.get("/dashboard/api/me").json()
    assert me["role"] == "doctor"
    assert me["doctor"]["name"] == "Dr. Ananya Deshmukh"

    # Dr. Ananya sees only her own appointment (APT-3001), not Dr. Rohan's (APT-3002)
    apts = client.get("/dashboard/api/appointments?date_filter=today").json()
    codes = [a["booking_code"] for a in apts["appointments"]]
    assert "APT-3001" in codes
    assert "APT-3002" not in codes

    # Dr. Ananya cannot consult Dr. Rohan's patient
    forbidden_consult = client.post(
        f"/dashboard/api/appointments/{a2_id}/consult",
        json={"diagnosis": "Test", "prescription": "Test", "mark_completed": True},
    )
    assert forbidden_consult.status_code == 404

    # Dr. Ananya consults her own patient and marks completed
    consult = client.post(
        f"/dashboard/api/appointments/{a1_id}/consult",
        json={
            "diagnosis": "Irreversible pulpitis",
            "prescription": "Tab Amoxicillin 500mg TDS x 5 days",
            "notes": "RCT sitting 1 done",
            "follow_up_date": today_str,
            "mark_completed": True,
        },
    )
    assert consult.status_code == 200
    body = consult.json()
    assert body["status"] == "completed"
    assert body["diagnosis"] == "Irreversible pulpitis"
    assert body["consulted_at"] is not None


def test_staff_generate_and_print_bill(client_and_db) -> None:
    client, SessionLocal = client_and_db

    assert (
        client.post(
            "/dashboard/api/login",
            json={"username": "smilecare", "password": "smilecare123"},
        ).status_code
        == 200
    )

    apts = client.get("/dashboard/api/appointments?date_filter=today").json()
    apt_id = apts["appointments"][0]["id"]

    # Create bill
    bill_resp = client.post(
        f"/dashboard/api/appointments/{apt_id}/bill",
        json={
            "items": [
                {"description": "Consultation", "amount": 500},
                {"description": "Root Canal Sitting 1", "amount": 2500},
            ],
            "discount": 200,
            "payment_mode": "upi",
            "payment_status": "paid",
            "notes": "Paid via Google Pay",
        },
    )
    assert bill_resp.status_code == 200
    bill_data = bill_resp.json()
    inv_no = bill_data["invoice_number"]
    assert inv_no.startswith("INV-")
    assert bill_data["subtotal"] == 3000.0
    assert bill_data["total_amount"] == 2800.0

    # Updating bill keeps same invoice_number
    upd_resp = client.post(
        f"/dashboard/api/appointments/{apt_id}/bill",
        json={
            "items": [{"description": "Consultation", "amount": 400}],
            "discount": 0,
            "payment_mode": "cash",
            "payment_status": "paid",
        },
    )
    assert upd_resp.status_code == 200
    assert upd_resp.json()["invoice_number"] == inv_no
    assert upd_resp.json()["total_amount"] == 400.0

    # Print page renders clinic-branded HTML invoice
    print_resp = client.get(f"/dashboard/appointments/{apt_id}/bill/print")
    assert print_resp.status_code == 200
    assert inv_no in print_resp.text
    assert "SmileCare Dental Clinic, Wakad" in print_resp.text
    assert "Consultation" in print_resp.text

    # Another clinic cannot access or generate a bill for Clinic 1's appointment
    assert (
        client.post(
            "/dashboard/api/login",
            json={"username": "pearlbright", "password": "pearlbright123"},
        ).status_code
        == 200
    )
    assert client.get(f"/dashboard/appointments/{apt_id}/bill/print").status_code == 404
    assert (
        client.post(
            f"/dashboard/api/appointments/{apt_id}/bill",
            json={"items": [{"description": "Hack", "amount": 100}]},
        ).status_code
        == 404
    )
