"""Local browser-based WhatsApp chat simulator UI for instant multi-tenant testing."""

import asyncio
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse
from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Appointment, ChatSession, Clinic, LeadHandoff
from app.schemas import (
    ClinicSummary,
    SimulatorMessageRequest,
    SimulatorMessageResponse,
    SimulatorResetRequest,
)
from app.services.gemini_agent import generate_clinic_reply, get_or_create_chat_session

router = APIRouter(prefix="/simulator", tags=["WhatsApp Simulator"])


SIMULATOR_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Clinic WhatsApp Bot Simulator</title>
  <style>
    :root {
      --wa-teal: #075e54;
      --wa-green: #25d366;
      --wa-bg: #efeae2;
      --wa-out: #d9fdd3;
      --wa-in: #ffffff;
      --border: #e2e8f0;
      --text: #1e293b;
      --muted: #64748b;
    }
    * { box-sizing: border-box; margin: 0; padding: 0; }
    body {
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      background: #f1f5f9;
      color: var(--text);
      height: 100vh;
      display: flex;
      flex-direction: column;
    }
    header {
      background: var(--wa-teal);
      color: white;
      padding: 12px 20px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      flex-wrap: wrap;
    }
    header h1 { font-size: 1.05rem; font-weight: 600; }
    .controls {
      display: flex;
      align-items: center;
      gap: 8px;
      flex-wrap: wrap;
    }
    select, input, button {
      font: inherit;
      padding: 6px 10px;
      border-radius: 6px;
      border: 1px solid #cbd5e1;
      font-size: 0.85rem;
    }
    button {
      cursor: pointer;
      background: #0f766e;
      color: white;
      border: none;
      font-weight: 500;
    }
    button.secondary { background: #475569; }
    button:disabled { opacity: 0.6; cursor: not-allowed; }
    .layout {
      flex: 1;
      display: grid;
      grid-template-columns: 1fr 360px;
      min-height: 0;
    }
    @media (max-width: 900px) {
      .layout { grid-template-columns: 1fr; }
      .sidebar { display: none; }
    }
    .chat-pane {
      display: flex;
      flex-direction: column;
      background: var(--wa-bg);
      min-height: 0;
      border-right: 1px solid var(--border);
    }
    .messages {
      flex: 1;
      overflow-y: auto;
      padding: 16px 20px;
      display: flex;
      flex-direction: column;
      gap: 10px;
    }
    .bubble {
      max-width: 75%;
      padding: 10px 14px;
      border-radius: 10px;
      font-size: 0.92rem;
      line-height: 1.45;
      white-space: pre-wrap;
      box-shadow: 0 1px 2px rgba(0,0,0,0.08);
    }
    .bubble.user {
      align-self: flex-end;
      background: var(--wa-out);
      border-top-right-radius: 2px;
    }
    .bubble.model {
      align-self: flex-start;
      background: var(--wa-in);
      border-top-left-radius: 2px;
    }
    .quick-prompts {
      padding: 8px 16px;
      display: flex;
      gap: 8px;
      flex-wrap: wrap;
      background: #f8fafc;
      border-top: 1px solid var(--border);
    }
    .chip {
      background: white;
      color: var(--wa-teal);
      border: 1px solid #cbd5e1;
      border-radius: 999px;
      padding: 4px 12px;
      font-size: 0.78rem;
    }
    .composer {
      display: flex;
      gap: 8px;
      padding: 12px 16px;
      background: #f0f2f5;
      border-top: 1px solid var(--border);
    }
    .composer input { flex: 1; padding: 10px 14px; border-radius: 20px; }
    .composer button { border-radius: 20px; padding: 0 20px; background: var(--wa-teal); }
    .sidebar {
      background: white;
      padding: 16px;
      overflow-y: auto;
      display: flex;
      flex-direction: column;
      gap: 18px;
    }
    .panel h2 {
      font-size: 0.9rem;
      text-transform: uppercase;
      letter-spacing: 0.04em;
      color: var(--muted);
      margin-bottom: 8px;
    }
    .card {
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 10px;
      margin-bottom: 8px;
      font-size: 0.84rem;
      background: #f8fafc;
    }
    .badge {
      display: inline-block;
      padding: 2px 6px;
      border-radius: 4px;
      font-size: 0.72rem;
      font-weight: 600;
      background: #dcfce7;
      color: #166534;
    }
    .badge.cancelled { background: #fee2e2; color: #991b1b; }
    .badge.emergency { background: #fee2e2; color: #991b1b; }
  </style>
</head>
<body>
  <header>
    <h1>Clinic WhatsApp AI Simulator</h1>
    <div class="controls">
      <select id="clinicSelect" title="Select Clinic Tenant"></select>
      <input id="phoneInput" value="+919900112233" placeholder="Patient Phone" size="14" />
      <input id="nameInput" value="Aarav Sharma" placeholder="Patient Name" size="14" />
      <button class="secondary" onclick="resetChat()">Reset Chat</button>
    </div>
  </header>

  <div class="layout">
    <section class="chat-pane">
      <div id="messages" class="messages"></div>
      <div class="quick-prompts">
        <button class="chip" onclick="sendQuick('Hi! What are your clinic timings and Root Canal cost?')">Timings &amp; RCT Cost</button>
        <button class="chip" onclick="sendQuick('Which doctors are available and what are your slots for tomorrow?')">Check Tomorrow Slots</button>
        <button class="chip" onclick="sendQuick('Please book Teeth Cleaning for tomorrow at 11:00')">Book Cleaning</button>
        <button class="chip" onclick="sendQuick('Show my booked appointments')">My Appointments</button>
        <button class="chip" onclick="sendQuick('I have severe toothache and swelling! Need urgent help.')">Dental Emergency</button>
      </div>
      <form class="composer" onsubmit="event.preventDefault(); sendMessage();">
        <input id="msgInput" placeholder="Type a WhatsApp message..." autocomplete="off" />
        <button id="sendBtn" type="submit">Send</button>
      </form>
    </section>

    <aside class="sidebar">
      <div class="panel">
        <h2>Clinic Appointments</h2>
        <div id="appointmentsList"></div>
      </div>
      <div class="panel">
        <h2>Human Handoffs / Leads</h2>
        <div id="handoffsList"></div>
      </div>
    </aside>
  </div>

  <script>
    const clinicSelect = document.getElementById('clinicSelect');
    const phoneInput = document.getElementById('phoneInput');
    const nameInput = document.getElementById('nameInput');
    const messagesDiv = document.getElementById('messages');
    const msgInput = document.getElementById('msgInput');
    const sendBtn = document.getElementById('sendBtn');

    async function loadClinics() {
      const res = await fetch('/simulator/clinics');
      const clinics = await res.json();
      clinicSelect.innerHTML = clinics.map(c =>
        `<option value="${c.id}">${c.name} (ID: ${c.id})</option>`
      ).join('');
      await refreshState();
    }

    async function refreshState() {
      const clinicId = clinicSelect.value;
      const phone = encodeURIComponent(phoneInput.value.trim());
      if (!clinicId || !phone) return;

      const res = await fetch(`/simulator/state?clinic_id=${clinicId}&patient_phone=${phone}`);
      const data = await res.json();
      renderHistory(data.history);
      renderAppointments(data.appointments);
      renderHandoffs(data.handoffs);
    }

    function renderHistory(history) {
      if (!history || history.length === 0) {
        messagesDiv.innerHTML = `<div class="bubble model">Send a message below to start chatting with the clinic's 24/7 WhatsApp AI receptionist.</div>`;
        return;
      }
      messagesDiv.innerHTML = history.map(m =>
        `<div class="bubble ${m.role}">${escapeHtml(m.text)}</div>`
      ).join('');
      messagesDiv.scrollTop = messagesDiv.scrollHeight;
    }

    function renderAppointments(items) {
      const el = document.getElementById('appointmentsList');
      if (!items.length) { el.innerHTML = '<div style="color:#64748b;font-size:0.82rem;">No appointments yet.</div>'; return; }
      el.innerHTML = items.map(a => `
        <div class="card">
          <div><strong>${escapeHtml(a.booking_code)}</strong> <span class="badge ${a.status}">${a.status}</span></div>
          <div>${escapeHtml(a.patient_name)} (${escapeHtml(a.patient_phone)})</div>
          <div>${escapeHtml(a.treatment)}</div>
          <div>${a.appointment_date} at ${a.appointment_time} • ${escapeHtml(a.doctor_name)}</div>
        </div>
      `).join('');
    }

    function renderHandoffs(items) {
      const el = document.getElementById('handoffsList');
      if (!items.length) { el.innerHTML = '<div style="color:#64748b;font-size:0.82rem;">No escalations yet.</div>'; return; }
      el.innerHTML = items.map(h => `
        <div class="card">
          <div><strong>#${h.id}</strong> <span class="badge ${h.urgency}">${h.urgency}</span></div>
          <div>${escapeHtml(h.patient_name)} (${escapeHtml(h.patient_phone)})</div>
          <div>${escapeHtml(h.reason)}</div>
        </div>
      `).join('');
    }

    async function sendMessage() {
      const text = msgInput.value.trim();
      if (!text) return;
      msgInput.value = '';
      sendBtn.disabled = true;

      const bubble = document.createElement('div');
      bubble.className = 'bubble user';
      bubble.textContent = text;
      messagesDiv.appendChild(bubble);
      messagesDiv.scrollTop = messagesDiv.scrollHeight;

      try {
        const res = await fetch('/simulator/chat', {
          method: 'POST',
          headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({
            clinic_id: Number(clinicSelect.value),
            patient_phone: phoneInput.value.trim(),
            patient_name: nameInput.value.trim(),
            message: text
          })
        });
        await refreshState();
      } finally {
        sendBtn.disabled = false;
        msgInput.focus();
      }
    }

    function sendQuick(text) {
      msgInput.value = text;
      sendMessage();
    }

    async function resetChat() {
      await fetch('/simulator/reset', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({
          clinic_id: Number(clinicSelect.value),
          patient_phone: phoneInput.value.trim()
        })
      });
      await refreshState();
    }

    function escapeHtml(str) {
      return String(str || '').replace(/[&<>"']/g, s => ({
        '&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'
      }[s]));
    }

    clinicSelect.addEventListener('change', refreshState);
    phoneInput.addEventListener('change', refreshState);
    loadClinics();
  </script>
</body>
</html>
"""


@router.get("", response_class=HTMLResponse)
async def simulator_ui() -> HTMLResponse:
    """Serve the interactive WhatsApp chat simulator web UI."""
    return HTMLResponse(content=SIMULATOR_HTML)


@router.get("/clinics", response_model=list[ClinicSummary])
def list_simulator_clinics(db: Session = Depends(get_db)) -> list[ClinicSummary]:
    """List active clinics for tenant switching in the simulator."""
    clinics = db.scalars(
        select(Clinic).where(Clinic.is_active.is_(True)).order_by(Clinic.id)
    ).all()
    return [
        ClinicSummary(
            id=c.id,
            name=c.name,
            clinic_type=c.clinic_type,
            phone_number_id=c.phone_number_id,
            city=c.city,
            phone=c.phone,
            address=c.address,
        )
        for c in clinics
    ]


@router.get("/state")
def get_simulator_state(
    clinic_id: int,
    patient_phone: str,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Return conversation history, clinic appointments, and handoffs for the simulator."""
    clinic = db.get(Clinic, clinic_id)
    if not clinic:
        raise HTTPException(status_code=404, detail="Clinic not found.")

    session = db.scalar(
        select(ChatSession).where(
            and_(
                ChatSession.clinic_id == clinic_id,
                ChatSession.patient_phone == patient_phone,
            )
        )
    )
    appointments = db.scalars(
        select(Appointment)
        .where(Appointment.clinic_id == clinic_id)
        .order_by(Appointment.created_at.desc())
        .limit(15)
    ).all()
    handoffs = db.scalars(
        select(LeadHandoff)
        .where(LeadHandoff.clinic_id == clinic_id)
        .order_by(LeadHandoff.created_at.desc())
        .limit(15)
    ).all()

    return {
        "history": session.history_json if session else [],
        "appointments": [
            {
                "booking_code": a.booking_code,
                "patient_name": a.patient_name,
                "patient_phone": a.patient_phone,
                "treatment": a.treatment,
                "appointment_date": a.appointment_date,
                "appointment_time": a.appointment_time,
                "status": a.status,
                "doctor_name": a.doctor.name if a.doctor else "Assigned Dentist",
            }
            for a in appointments
        ],
        "handoffs": [
            {
                "id": h.id,
                "patient_name": h.patient_name,
                "patient_phone": h.patient_phone,
                "reason": h.reason,
                "urgency": h.urgency,
                "status": h.status,
            }
            for h in handoffs
        ],
    }


@router.post("/chat", response_model=SimulatorMessageResponse)
async def simulator_chat(
    payload: SimulatorMessageRequest,
    db: Session = Depends(get_db),
) -> SimulatorMessageResponse:
    """Send a simulated WhatsApp message to a specific clinic tenant."""
    clinic = db.scalar(
        select(Clinic).where(
            and_(Clinic.id == payload.clinic_id, Clinic.is_active.is_(True))
        )
    )
    if not clinic:
        raise HTTPException(status_code=404, detail="Active clinic not found.")

    reply_text, history = await asyncio.to_thread(
        generate_clinic_reply,
        db,
        clinic,
        payload.patient_phone.strip(),
        payload.message.strip(),
        payload.patient_name.strip(),
    )

    return SimulatorMessageResponse(
        clinic_id=clinic.id,
        clinic_name=clinic.name,
        patient_phone=payload.patient_phone.strip(),
        reply=reply_text,
        history=history,
    )


@router.post("/reset")
def reset_simulator_chat(
    payload: SimulatorResetRequest,
    db: Session = Depends(get_db),
) -> dict[str, str]:
    """Clear conversation history for a (clinic_id, patient_phone) session."""
    session = get_or_create_chat_session(
        db=db,
        clinic_id=payload.clinic_id,
        patient_phone=payload.patient_phone.strip(),
    )
    session.history_json = []
    db.commit()
    return {"status": "reset"}
