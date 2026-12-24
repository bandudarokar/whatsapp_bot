"""Clinic-scoped Staff Dashboard with per-clinic login credentials."""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import html
import secrets
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Cookie, Depends, HTTPException, Query, Response
from fastapi.responses import HTMLResponse
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.models import Appointment, Bill, Clinic, Doctor, LeadHandoff
from app.schemas import (
    StaffAppointmentStatusRequest,
    StaffConsultAppointmentRequest,
    StaffCreateAppointmentRequest,
    StaffHandoffStatusRequest,
    StaffLoginRequest,
    StaffSaveBillRequest,
    StaffUpdateCredentialsRequest,
)
from app.services.clinic_tools import _generate_booking_code
from app.services.staff_auth import (
    SESSION_COOKIE_NAME,
    create_session_token,
    hash_password,
    verify_password,
    verify_session_token,
)

settings = get_settings()
router = APIRouter(prefix="/dashboard", tags=["Clinic Staff Dashboard"])


@dataclass
class StaffAuthContext:
    clinic: Clinic
    role: str  # "clinic" or "doctor"
    doctor: Doctor | None = None


def _get_authenticated_context(
    db: Session = Depends(get_db),
    session_cookie: str | None = Cookie(default=None, alias=SESSION_COOKIE_NAME),
) -> StaffAuthContext:
    """Resolve and validate the logged-in clinic or doctor from the signed cookie."""
    payload = verify_session_token(session_cookie)
    if not payload:
        raise HTTPException(status_code=401, detail="Authentication required.")

    clinic = db.scalar(
        select(Clinic).where(
            and_(Clinic.id == payload["clinic_id"], Clinic.is_active.is_(True))
        )
    )
    if not clinic:
        raise HTTPException(status_code=401, detail="Session is no longer valid.")

    role = payload.get("role", "clinic")
    doctor: Doctor | None = None
    if role == "doctor":
        doc_id = payload.get("doctor_id")
        doctor = db.scalar(
            select(Doctor).where(
                and_(
                    Doctor.id == doc_id,
                    Doctor.clinic_id == clinic.id,
                    Doctor.is_active.is_(True),
                )
            )
        )
        if not doctor:
            raise HTTPException(status_code=401, detail="Doctor session is no longer valid.")

    return StaffAuthContext(clinic=clinic, role=role, doctor=doctor)


def _clinic_today_str(clinic: Clinic) -> str:
    """Return today's YYYY-MM-DD date in the clinic's configured timezone."""
    tz = ZoneInfo(clinic.timezone or "Asia/Kolkata")
    return datetime.now(tz).strftime("%Y-%m-%d")


def _generate_invoice_number(db: Session) -> str:
    """Generate a unique human-friendly invoice number like INV-4829."""
    for _ in range(10):
        code = f"INV-{secrets.randbelow(9000) + 1000}"
        exists = db.scalar(select(Bill.id).where(Bill.invoice_number == code))
        if not exists:
            return code
    return f"INV-{secrets.token_hex(3).upper()}"


DASHBOARD_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Clinic Staff Dashboard</title>
  <style>
    :root {
      --primary: #0f766e;
      --primary-dark: #0d5c56;
      --bg: #f1f5f9;
      --card: #ffffff;
      --border: #e2e8f0;
      --text: #0f172a;
      --muted: #64748b;
      --green-bg: #dcfce7;
      --green-fg: #166534;
      --blue-bg: #dbeafe;
      --blue-fg: #1e40af;
      --red-bg: #fee2e2;
      --red-fg: #991b1b;
      --amber-bg: #fef3c7;
      --amber-fg: #92400e;
    }
    * { box-sizing: border-box; margin: 0; padding: 0; }
    body {
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      background: var(--bg);
      color: var(--text);
      min-height: 100vh;
    }
    .hidden { display: none !important; }

    /* Login Card */
    .login-wrap {
      min-height: 100vh;
      display: flex;
      align-items: center;
      justify-content: center;
      padding: 20px;
    }
    .login-card {
      width: 100%;
      max-width: 400px;
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 14px;
      padding: 28px;
      box-shadow: 0 10px 25px rgba(15, 23, 42, 0.06);
    }
    .login-card h1 { font-size: 1.3rem; margin-bottom: 6px; color: var(--primary); }
    .login-card p { font-size: 0.88rem; color: var(--muted); margin-bottom: 20px; }
    .field { margin-bottom: 14px; }
    .field label { display: block; font-size: 0.82rem; font-weight: 600; margin-bottom: 6px; }
    .field input, .field select {
      width: 100%;
      padding: 10px 12px;
      border: 1px solid #cbd5e1;
      border-radius: 8px;
      font: inherit;
      font-size: 0.92rem;
    }
    .btn {
      display: inline-flex;
      align-items: center;
      justify-content: center;
      gap: 6px;
      padding: 9px 14px;
      border: none;
      border-radius: 8px;
      font: inherit;
      font-size: 0.86rem;
      font-weight: 600;
      cursor: pointer;
      background: var(--primary);
      color: #fff;
    }
    .btn:hover { background: var(--primary-dark); }
    .btn.secondary { background: #475569; }
    .btn.light { background: #e2e8f0; color: var(--text); }
    .btn.sm { padding: 5px 10px; font-size: 0.78rem; border-radius: 6px; }
    .btn.danger { background: #dc2626; }
    .error-msg {
      background: var(--red-bg);
      color: var(--red-fg);
      padding: 9px 12px;
      border-radius: 8px;
      font-size: 0.84rem;
      margin-bottom: 14px;
    }

    /* Dashboard Layout */
    header {
      background: var(--primary);
      color: #fff;
      padding: 14px 24px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      flex-wrap: wrap;
      gap: 12px;
    }
    header h1 { font-size: 1.15rem; font-weight: 700; }
    .header-sub { font-size: 0.8rem; opacity: 0.88; margin-top: 2px; }
    .header-actions { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
    .container { max-width: 1200px; margin: 0 auto; padding: 20px; }

    .stats {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
      gap: 14px;
      margin-bottom: 20px;
    }
    .stat-card {
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 16px;
    }
    .stat-label { font-size: 0.78rem; color: var(--muted); font-weight: 600; text-transform: uppercase; }
    .stat-val { font-size: 1.65rem; font-weight: 700; margin-top: 4px; color: var(--text); }

    .tabs {
      display: flex;
      gap: 8px;
      margin-bottom: 14px;
    }
    .tab-btn {
      padding: 8px 16px;
      border-radius: 8px;
      border: 1px solid var(--border);
      background: var(--card);
      color: var(--text);
      font-weight: 600;
      font-size: 0.88rem;
      cursor: pointer;
    }
    .tab-btn.active { background: var(--primary); color: #fff; border-color: var(--primary); }

    .toolbar {
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 14px;
      display: flex;
      flex-wrap: wrap;
      gap: 10px;
      align-items: center;
      margin-bottom: 16px;
    }
    .toolbar input, .toolbar select {
      padding: 8px 10px;
      border: 1px solid #cbd5e1;
      border-radius: 8px;
      font: inherit;
      font-size: 0.86rem;
    }
    .toolbar input[type="text"] { flex: 1; min-width: 200px; }

    .table-wrap {
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 12px;
      overflow-x: auto;
    }
    table { width: 100%; border-collapse: collapse; font-size: 0.88rem; }
    th, td { text-align: left; padding: 12px 14px; border-bottom: 1px solid var(--border); vertical-align: top; }
    th { background: #f8fafc; color: var(--muted); font-size: 0.76rem; text-transform: uppercase; letter-spacing: 0.03em; }
    tr:last-child td { border-bottom: none; }
    .badge {
      display: inline-block;
      padding: 3px 9px;
      border-radius: 999px;
      font-size: 0.75rem;
      font-weight: 600;
      text-transform: capitalize;
    }
    .badge.confirmed { background: var(--blue-bg); color: var(--blue-fg); }
    .badge.completed { background: var(--green-bg); color: var(--green-fg); }
    .badge.cancelled { background: var(--red-bg); color: var(--red-fg); }
    .badge.open, .badge.high, .badge.emergency { background: var(--amber-bg); color: var(--amber-fg); }
    .badge.resolved { background: var(--green-bg); color: var(--green-fg); }
    .phone-link { color: var(--primary); text-decoration: none; font-weight: 600; }
    .phone-link:hover { text-decoration: underline; }
    .empty { padding: 32px; text-align: center; color: var(--muted); }
    .actions-cell { display: flex; gap: 6px; flex-wrap: wrap; }

    /* Modal */
    .modal-backdrop {
      position: fixed; inset: 0;
      background: rgba(15, 23, 42, 0.45);
      display: flex; align-items: center; justify-content: center;
      padding: 16px;
      z-index: 50;
    }
    .modal {
      width: 100%; max-width: 420px;
      background: var(--card);
      border-radius: 12px;
      padding: 22px;
      box-shadow: 0 20px 35px rgba(0,0,0,0.18);
    }
    .modal h2 { font-size: 1.08rem; margin-bottom: 12px; }
  </style>
</head>
<body>
  <!-- LOGIN VIEW -->
  <div id="loginView" class="login-wrap">
    <form id="loginForm" class="login-card">
      <h1>Clinic &amp; Doctor Login</h1>
      <p>Sign in with your clinic staff or doctor credentials to view appointments and consult patients.</p>
      <div id="loginError" class="error-msg hidden"></div>
      <div class="field">
        <label for="username">Username</label>
        <input id="username" name="username" type="text" autocomplete="username" required />
      </div>
      <div class="field">
        <label for="password">Password</label>
        <input id="password" name="password" type="password" autocomplete="current-password" required />
      </div>
      <button type="submit" class="btn" style="width:100%">Sign In</button>
    </form>
  </div>

  <!-- DASHBOARD VIEW -->
  <div id="dashboardView" class="hidden">
    <header>
      <div>
        <h1 id="clinicTitle">Clinic Dashboard</h1>
        <div id="clinicSubtitle" class="header-sub"></div>
      </div>
      <div class="header-actions">
        <span id="liveBadge" style="font-size:0.78rem;background:rgba(255,255,255,0.18);padding:4px 10px;border-radius:999px;">&#9679; Live (5s)</span>
        <button id="newBookingBtn" class="btn light sm" type="button">+ New Booking</button>
        <button id="refreshBtn" class="btn light sm" type="button">Refresh</button>
        <button id="credModalBtn" class="btn secondary sm" type="button">Change Login</button>
        <button id="logoutBtn" class="btn danger sm" type="button">Logout</button>
      </div>
    </header>
    <div id="liveToast" class="hidden" style="background:#dcfce7;color:#166534;padding:10px 24px;font-size:0.88rem;font-weight:600;border-bottom:1px solid #bbf7d0;"></div>

    <main class="container">
      <section class="stats">
        <div class="stat-card">
          <div class="stat-label">Today's Bookings</div>
          <div id="statTodayTotal" class="stat-val">0</div>
        </div>
        <div class="stat-card">
          <div class="stat-label">Today Confirmed</div>
          <div id="statTodayConfirmed" class="stat-val">0</div>
        </div>
        <div class="stat-card">
          <div class="stat-label">Today Completed</div>
          <div id="statTodayCompleted" class="stat-val">0</div>
        </div>
        <div class="stat-card">
          <div class="stat-label">Open Callbacks / Emergencies</div>
          <div id="statOpenHandoffs" class="stat-val">0</div>
        </div>
      </section>

      <div class="tabs">
        <button id="tabAppointments" class="tab-btn active" type="button">Appointments</button>
        <button id="tabHandoffs" class="tab-btn" type="button">Callbacks &amp; Emergencies</button>
      </div>

      <!-- APPOINTMENTS PANEL -->
      <div id="appointmentsPanel">
        <div class="toolbar">
          <select id="dateFilter">
            <option value="today" selected>Today</option>
            <option value="tomorrow">Tomorrow</option>
            <option value="upcoming">All Upcoming</option>
            <option value="all">All Dates</option>
          </select>
          <input id="customDate" type="date" title="Pick specific date" />
          <select id="doctorFilter">
            <option value="">All Doctors</option>
          </select>
          <select id="statusFilter">
            <option value="all">All Statuses</option>
            <option value="confirmed">Confirmed</option>
            <option value="completed">Completed</option>
            <option value="cancelled">Cancelled</option>
          </select>
          <input id="searchInput" type="text" placeholder="Search patient name, phone, booking code..." />
        </div>

        <div class="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Time &amp; Date</th>
                <th>Booking Code</th>
                <th>Patient</th>
                <th>Treatment</th>
                <th>Doctor</th>
                <th>Status</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody id="appointmentsBody"></tbody>
          </table>
        </div>
      </div>

      <!-- HANDOFFS PANEL -->
      <div id="handoffsPanel" class="hidden">
        <div class="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Created</th>
                <th>Patient</th>
                <th>Urgency</th>
                <th>Reason &amp; Summary</th>
                <th>Status</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody id="handoffsBody"></tbody>
          </table>
        </div>
      </div>
    </main>
  </div>

  <!-- NEW BOOKING MODAL -->
  <div id="bookingModal" class="modal-backdrop hidden">
    <form id="bookingForm" class="modal">
      <h2>Add Manual Booking</h2>
      <div id="bookingError" class="error-msg hidden"></div>
      <div class="field">
        <label for="bookPatientName">Patient Name</label>
        <input id="bookPatientName" type="text" required />
      </div>
      <div class="field">
        <label for="bookPatientPhone">Patient Phone</label>
        <input id="bookPatientPhone" type="text" placeholder="+9198XXXXXXXX" required />
      </div>
      <div class="field">
        <label for="bookTreatment">Treatment</label>
        <input id="bookTreatment" type="text" placeholder="e.g. Dental Consultation" required />
      </div>
      <div class="field">
        <label for="bookDoctor">Doctor</label>
        <select id="bookDoctor"></select>
      </div>
      <div style="display:grid; grid-template-columns:1fr 1fr; gap:10px;">
        <div class="field">
          <label for="bookDate">Date</label>
          <input id="bookDate" type="date" required />
        </div>
        <div class="field">
          <label for="bookTime">Time</label>
          <input id="bookTime" type="time" required />
        </div>
      </div>
      <div class="field">
        <label for="bookNotes">Notes (optional)</label>
        <input id="bookNotes" type="text" placeholder="Walk-in / phone booking" />
      </div>
      <div style="display:flex; gap:8px; justify-content:flex-end; margin-top:16px;">
        <button id="closeBookingModal" type="button" class="btn light">Cancel</button>
        <button type="submit" class="btn">Create Booking</button>
      </div>
    </form>
  </div>

  <!-- CONSULT PATIENT MODAL -->
  <div id="consultModal" class="modal-backdrop hidden">
    <form id="consultForm" class="modal" style="max-width:520px">
      <h2>Consult Patient</h2>
      <div id="consultPatientInfo" style="font-size:0.85rem;color:var(--muted);margin-bottom:12px;"></div>
      <div id="consultError" class="error-msg hidden"></div>
      <div class="field">
        <label for="consultDiagnosis">Chief Complaint / Diagnosis</label>
        <textarea id="consultDiagnosis" rows="2" style="width:100%;padding:8px 10px;border:1px solid #cbd5e1;border-radius:8px;font:inherit;" placeholder="e.g. Pulpitis in lower right molar"></textarea>
      </div>
      <div class="field">
        <label for="consultPrescription">Prescription / Treatment Advice</label>
        <textarea id="consultPrescription" rows="3" style="width:100%;padding:8px 10px;border:1px solid #cbd5e1;border-radius:8px;font:inherit;" placeholder="Medications, dosage, post-care instructions..."></textarea>
      </div>
      <div class="field">
        <label for="consultNotes">Clinical Notes</label>
        <input id="consultNotes" type="text" placeholder="Additional remarks" />
      </div>
      <div class="field">
        <label for="consultFollowUp">Follow-up Date (optional)</label>
        <input id="consultFollowUp" type="date" />
      </div>
      <div style="display:flex; gap:8px; justify-content:flex-end; margin-top:16px; flex-wrap:wrap;">
        <button id="closeConsultModal" type="button" class="btn light">Cancel</button>
        <button id="saveConsultDraftBtn" type="button" class="btn secondary">Save Notes</button>
        <button type="submit" class="btn">Save &amp; Complete</button>
      </div>
    </form>
  </div>

  <!-- GENERATE / EDIT BILL MODAL -->
  <div id="billModal" class="modal-backdrop hidden">
    <form id="billForm" class="modal" style="max-width:540px">
      <h2>Generate / Edit Bill</h2>
      <div id="billPatientInfo" style="font-size:0.85rem;color:var(--muted);margin-bottom:12px;"></div>
      <div id="billError" class="error-msg hidden"></div>
      <div id="billItemsContainer" style="display:flex;flex-direction:column;gap:8px;margin-bottom:10px;"></div>
      <button id="addBillItemBtn" type="button" class="btn light sm" style="margin-bottom:12px;">+ Add Line Item</button>
      <div style="display:grid; grid-template-columns:1fr 1fr 1fr; gap:10px;">
        <div class="field">
          <label for="billDiscount">Discount (INR)</label>
          <input id="billDiscount" type="number" min="0" step="0.01" value="0" />
        </div>
        <div class="field">
          <label for="billPaymentMode">Payment Mode</label>
          <select id="billPaymentMode">
            <option value="cash">Cash</option>
            <option value="upi">UPI</option>
            <option value="card">Card</option>
            <option value="pending">Pending</option>
          </select>
        </div>
        <div class="field">
          <label for="billPaymentStatus">Status</label>
          <select id="billPaymentStatus">
            <option value="paid">Paid</option>
            <option value="unpaid">Unpaid</option>
          </select>
        </div>
      </div>
      <div class="field">
        <label for="billNotes">Bill Notes (optional)</label>
        <input id="billNotes" type="text" placeholder="e.g. Received with thanks" />
      </div>
      <div id="billTotalPreview" style="font-weight:700;font-size:1rem;text-align:right;margin-top:6px;">Total: INR 0.00</div>
      <div style="display:flex; gap:8px; justify-content:flex-end; margin-top:16px; flex-wrap:wrap;">
        <button id="closeBillModal" type="button" class="btn light">Cancel</button>
        <button id="saveBillOnlyBtn" type="button" class="btn secondary">Save Bill</button>
        <button type="submit" class="btn">Save &amp; Print</button>
      </div>
    </form>
  </div>

  <!-- CHANGE CREDENTIALS MODAL -->
  <div id="credModal" class="modal-backdrop hidden">
    <form id="credForm" class="modal">
      <h2>Update Clinic Login Credentials</h2>
      <div id="credError" class="error-msg hidden"></div>
      <div class="field">
        <label for="currentPassword">Current Password</label>
        <input id="currentPassword" type="password" required />
      </div>
      <div class="field">
        <label for="newUsername">New Username (optional)</label>
        <input id="newUsername" type="text" minlength="3" />
      </div>
      <div class="field">
        <label for="newPassword">New Password (optional, min 6 chars)</label>
        <input id="newPassword" type="password" minlength="6" />
      </div>
      <div style="display:flex; gap:8px; justify-content:flex-end; margin-top:16px;">
        <button id="closeCredModal" type="button" class="btn light">Cancel</button>
        <button type="submit" class="btn">Save Changes</button>
      </div>
    </form>
  </div>

  <script>
    const loginView = document.getElementById("loginView");
    const dashboardView = document.getElementById("dashboardView");
    const loginForm = document.getElementById("loginForm");
    const loginError = document.getElementById("loginError");
    const appointmentsBody = document.getElementById("appointmentsBody");
    const handoffsBody = document.getElementById("handoffsBody");
    const dateFilter = document.getElementById("dateFilter");
    const customDate = document.getElementById("customDate");
    const doctorFilter = document.getElementById("doctorFilter");
    const statusFilter = document.getElementById("statusFilter");
    const searchInput = document.getElementById("searchInput");

    function esc(str) {
      const d = document.createElement("div");
      d.textContent = str ?? "";
      return d.innerHTML;
    }

    async function api(url, options = {}) {
      const res = await fetch(url, {
        headers: { "Content-Type": "application/json" },
        ...options,
      });
      if (res.status === 401 && !url.endsWith("/login")) {
        showLogin();
        throw new Error("Unauthorized");
      }
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.detail || "Request failed");
      return data;
    }

    let autoRefreshTimer = null;
    let lastKnownTodayTotal = null;

    function stopAutoRefresh() {
      if (autoRefreshTimer) {
        clearInterval(autoRefreshTimer);
        autoRefreshTimer = null;
      }
    }

    function startAutoRefresh() {
      stopAutoRefresh();
      autoRefreshTimer = setInterval(() => {
        if (!dashboardView.classList.contains("hidden") && !document.hidden) {
          loadAppointments().catch(() => {});
          loadHandoffs().catch(() => {});
        }
      }, 5000);
    }

    function showLiveToast(msg) {
      const toast = document.getElementById("liveToast");
      toast.textContent = msg;
      toast.classList.remove("hidden");
      setTimeout(() => toast.classList.add("hidden"), 6000);
    }

    function showLogin() {
      stopAutoRefresh();
      lastKnownTodayTotal = null;
      dashboardView.classList.add("hidden");
      loginView.classList.remove("hidden");
    }

    function showDashboard() {
      loginView.classList.add("hidden");
      dashboardView.classList.remove("hidden");
      startAutoRefresh();
    }

    let appointmentsMap = {};

    async function loadMe() {
      const me = await api("/dashboard/api/me");
      const isDoctor = me.role === "doctor" && me.doctor;
      document.getElementById("clinicTitle").textContent = isDoctor
        ? `${me.doctor.name} — ${me.clinic.name}`
        : me.clinic.name;
      document.getElementById("clinicSubtitle").textContent = isDoctor
        ? `${me.doctor.specialization} | Today: ${me.today} (${me.clinic.timezone}) | Logged in as: ${me.clinic.staff_username}`
        : `${me.clinic.city || "Clinic"} | Today: ${me.today} (${me.clinic.timezone}) | Logged in as: ${me.clinic.staff_username}`;

      doctorFilter.classList.toggle("hidden", isDoctor);
      doctorFilter.innerHTML = '<option value="">All Doctors</option>';
      const bookDoctor = document.getElementById("bookDoctor");
      bookDoctor.innerHTML = "";
      for (const doc of me.doctors) {
        const opt = document.createElement("option");
        opt.value = doc.id;
        opt.textContent = `${doc.name} (${doc.specialization})`;
        doctorFilter.appendChild(opt);

        const opt2 = document.createElement("option");
        opt2.value = doc.id;
        opt2.textContent = `${doc.name} (${doc.specialization})`;
        bookDoctor.appendChild(opt2);
      }
      document.getElementById("bookDate").value = me.today;
      showDashboard();
      await Promise.all([loadAppointments(), loadHandoffs()]);
    }

    async function loadAppointments() {
      const params = new URLSearchParams();
      params.set("date_filter", customDate.value ? customDate.value : dateFilter.value);
      params.set("status", statusFilter.value);
      if (doctorFilter.value) params.set("doctor_id", doctorFilter.value);
      if (searchInput.value.trim()) params.set("search", searchInput.value.trim());

      const data = await api(`/dashboard/api/appointments?${params.toString()}`);
      if (lastKnownTodayTotal !== null && data.summary.today_total > lastKnownTodayTotal) {
        showLiveToast("New appointment booked! Today's schedule has been updated.");
      }
      lastKnownTodayTotal = data.summary.today_total;
      document.getElementById("statTodayTotal").textContent = data.summary.today_total;
      document.getElementById("statTodayConfirmed").textContent = data.summary.today_confirmed;
      document.getElementById("statTodayCompleted").textContent = data.summary.today_completed;
      document.getElementById("statOpenHandoffs").textContent = data.summary.open_handoffs;

      appointmentsMap = {};
      if (!data.appointments.length) {
        appointmentsBody.innerHTML = '<tr><td colspan="7" class="empty">No appointments found for this filter.</td></tr>';
        return;
      }

      appointmentsBody.innerHTML = data.appointments.map(a => {
        appointmentsMap[a.id] = a;
        const details = [
          a.notes ? `Note: ${esc(a.notes)}` : "",
          a.diagnosis ? `Dx: ${esc(a.diagnosis)}` : "",
          a.prescription ? `Rx: ${esc(a.prescription)}` : "",
          a.follow_up_date ? `Follow-up: ${esc(a.follow_up_date)}` : "",
        ].filter(Boolean).join(" | ");
        const billInfo = a.bill
          ? `<br><span style="color:var(--primary);font-size:0.78rem;font-weight:600">${esc(a.bill.invoice_number)}: INR ${Number(a.bill.total_amount).toFixed(2)} (${esc(a.bill.payment_status.toUpperCase())})</span>`
          : "";
        return `
        <tr>
          <td><strong>${esc(a.appointment_time)}</strong><br><span style="color:var(--muted);font-size:0.8rem">${esc(a.appointment_date)}</span></td>
          <td><code>${esc(a.booking_code)}</code></td>
          <td>
            <strong>${esc(a.patient_name)}</strong><br>
            <a class="phone-link" href="tel:${esc(a.patient_phone)}">${esc(a.patient_phone)}</a>
          </td>
          <td>${esc(a.treatment)}${details ? `<br><span style="color:var(--muted);font-size:0.8rem">${details}</span>` : ""}${billInfo}</td>
          <td>${esc(a.doctor_name)}</td>
          <td><span class="badge ${esc(a.status)}">${esc(a.status)}</span></td>
          <td>
            <div class="actions-cell">
              <button class="btn secondary sm" onclick="openConsultModal(${a.id})">Consult</button>
              <button class="btn light sm" onclick="openBillModal(${a.id})">${a.bill ? "Edit Bill" : "Bill"}</button>
              ${a.bill ? `<a class="btn sm" style="text-decoration:none" target="_blank" href="/dashboard/appointments/${a.id}/bill/print">Print</a>` : ""}
              ${a.status !== "completed" ? `<button class="btn sm" onclick="updateAppointmentStatus(${a.id}, 'completed')">Complete</button>` : ""}
              ${a.status !== "cancelled" ? `<button class="btn danger sm" onclick="updateAppointmentStatus(${a.id}, 'cancelled')">Cancel</button>` : ""}
              ${a.status !== "confirmed" ? `<button class="btn light sm" onclick="updateAppointmentStatus(${a.id}, 'confirmed')">Reopen</button>` : ""}
            </div>
          </td>
        </tr>
      `;
      }).join("");
    }

    async function loadHandoffs() {
      const data = await api("/dashboard/api/handoffs");
      if (!data.handoffs.length) {
        handoffsBody.innerHTML = '<tr><td colspan="6" class="empty">No callback or emergency requests yet.</td></tr>';
        return;
      }
      handoffsBody.innerHTML = data.handoffs.map(h => `
        <tr>
          <td style="font-size:0.8rem;color:var(--muted)">${esc(h.created_at)}</td>
          <td>
            <strong>${esc(h.patient_name)}</strong><br>
            <a class="phone-link" href="tel:${esc(h.patient_phone)}">${esc(h.patient_phone)}</a>
          </td>
          <td><span class="badge ${esc(h.urgency)}">${esc(h.urgency)}</span></td>
          <td><strong>${esc(h.reason)}</strong>${h.summary ? `<br><span style="color:var(--muted);font-size:0.82rem">${esc(h.summary)}</span>` : ""}</td>
          <td><span class="badge ${esc(h.status)}">${esc(h.status)}</span></td>
          <td>
            ${h.status === "open"
              ? `<button class="btn sm" onclick="updateHandoffStatus(${h.id}, 'resolved')">Mark Resolved</button>`
              : `<button class="btn light sm" onclick="updateHandoffStatus(${h.id}, 'open')">Reopen</button>`}
          </td>
        </tr>
      `).join("");
    }

    window.updateAppointmentStatus = async (id, status) => {
      await api(`/dashboard/api/appointments/${id}/status`, {
        method: "PATCH",
        body: JSON.stringify({ status }),
      });
      await loadAppointments();
    };

    window.updateHandoffStatus = async (id, status) => {
      await api(`/dashboard/api/handoffs/${id}/status`, {
        method: "PATCH",
        body: JSON.stringify({ status }),
      });
      await Promise.all([loadAppointments(), loadHandoffs()]);
    };

    loginForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      loginError.classList.add("hidden");
      try {
        await api("/dashboard/api/login", {
          method: "POST",
          body: JSON.stringify({
            username: document.getElementById("username").value.trim(),
            password: document.getElementById("password").value,
          }),
        });
        document.getElementById("password").value = "";
        await loadMe();
      } catch (err) {
        loginError.textContent = err.message;
        loginError.classList.remove("hidden");
      }
    });

    document.getElementById("logoutBtn").addEventListener("click", async () => {
      await api("/dashboard/api/logout", { method: "POST" });
      showLogin();
    });

    document.getElementById("refreshBtn").addEventListener("click", () => {
      loadAppointments();
      loadHandoffs();
    });

    dateFilter.addEventListener("change", () => { customDate.value = ""; loadAppointments(); });
    customDate.addEventListener("change", () => loadAppointments());
    doctorFilter.addEventListener("change", () => loadAppointments());
    statusFilter.addEventListener("change", () => loadAppointments());
    searchInput.addEventListener("input", () => loadAppointments());

    document.getElementById("tabAppointments").addEventListener("click", () => {
      document.getElementById("tabAppointments").classList.add("active");
      document.getElementById("tabHandoffs").classList.remove("active");
      document.getElementById("appointmentsPanel").classList.remove("hidden");
      document.getElementById("handoffsPanel").classList.add("hidden");
    });
    document.getElementById("tabHandoffs").addEventListener("click", () => {
      document.getElementById("tabHandoffs").classList.add("active");
      document.getElementById("tabAppointments").classList.remove("active");
      document.getElementById("handoffsPanel").classList.remove("hidden");
      document.getElementById("appointmentsPanel").classList.add("hidden");
    });

    const consultModal = document.getElementById("consultModal");
    const consultError = document.getElementById("consultError");
    let activeConsultId = null;

    window.openConsultModal = (id) => {
      const a = appointmentsMap[id];
      if (!a) return;
      activeConsultId = id;
      consultError.classList.add("hidden");
      document.getElementById("consultPatientInfo").textContent =
        `${a.patient_name} (${a.patient_phone}) — ${a.treatment} | ${a.appointment_date} ${a.appointment_time}`;
      document.getElementById("consultDiagnosis").value = a.diagnosis || "";
      document.getElementById("consultPrescription").value = a.prescription || "";
      document.getElementById("consultNotes").value = a.notes || "";
      document.getElementById("consultFollowUp").value = a.follow_up_date || "";
      consultModal.classList.remove("hidden");
    };

    async function submitConsult(markCompleted) {
      if (!activeConsultId) return;
      consultError.classList.add("hidden");
      try {
        await api(`/dashboard/api/appointments/${activeConsultId}/consult`, {
          method: "POST",
          body: JSON.stringify({
            diagnosis: document.getElementById("consultDiagnosis").value.trim(),
            prescription: document.getElementById("consultPrescription").value.trim(),
            notes: document.getElementById("consultNotes").value.trim(),
            follow_up_date: document.getElementById("consultFollowUp").value,
            mark_completed: markCompleted,
          }),
        });
        consultModal.classList.add("hidden");
        await loadAppointments();
      } catch (err) {
        consultError.textContent = err.message;
        consultError.classList.remove("hidden");
      }
    }

    document.getElementById("closeConsultModal").addEventListener("click", () => consultModal.classList.add("hidden"));
    document.getElementById("saveConsultDraftBtn").addEventListener("click", () => submitConsult(false));
    document.getElementById("consultForm").addEventListener("submit", (e) => {
      e.preventDefault();
      submitConsult(true);
    });

    const billModal = document.getElementById("billModal");
    const billError = document.getElementById("billError");
    const billItemsContainer = document.getElementById("billItemsContainer");
    let activeBillAppointmentId = null;

    function updateBillTotalPreview() {
      let sub = 0;
      billItemsContainer.querySelectorAll(".bill-item-amount").forEach(inp => {
        sub += Number(inp.value) || 0;
      });
      const disc = Number(document.getElementById("billDiscount").value) || 0;
      const total = Math.max(0, sub - disc);
      document.getElementById("billTotalPreview").textContent = `Total: INR ${total.toFixed(2)}`;
    }

    function addBillItemRow(desc = "", amt = "") {
      const row = document.createElement("div");
      row.style.cssText = "display:grid;grid-template-columns:1fr 120px 32px;gap:8px;align-items:center;";
      row.innerHTML = `
        <input type="text" class="bill-item-desc" placeholder="Item description" value="${esc(desc)}" required style="padding:8px 10px;border:1px solid #cbd5e1;border-radius:8px;font:inherit;" />
        <input type="number" class="bill-item-amount" placeholder="Amount" min="0" step="0.01" value="${amt}" required style="padding:8px 10px;border:1px solid #cbd5e1;border-radius:8px;font:inherit;" />
        <button type="button" class="btn danger sm" title="Remove">&times;</button>
      `;
      row.querySelector(".bill-item-amount").addEventListener("input", updateBillTotalPreview);
      row.querySelector("button").addEventListener("click", () => {
        if (billItemsContainer.children.length > 1) {
          row.remove();
          updateBillTotalPreview();
        }
      });
      billItemsContainer.appendChild(row);
      updateBillTotalPreview();
    }

    window.openBillModal = (id) => {
      const a = appointmentsMap[id];
      if (!a) return;
      activeBillAppointmentId = id;
      billError.classList.add("hidden");
      document.getElementById("billPatientInfo").textContent =
        `${a.patient_name} (${a.patient_phone}) — ${a.treatment} | ${a.booking_code}`;
      billItemsContainer.innerHTML = "";
      if (a.bill && Array.isArray(a.bill.items) && a.bill.items.length) {
        for (const it of a.bill.items) addBillItemRow(it.description, it.amount);
        document.getElementById("billDiscount").value = a.bill.discount ?? 0;
        document.getElementById("billPaymentMode").value = a.bill.payment_mode || "cash";
        document.getElementById("billPaymentStatus").value = a.bill.payment_status || "paid";
        document.getElementById("billNotes").value = a.bill.notes || "";
      } else {
        addBillItemRow(a.treatment || "Dental Consultation", "500");
        document.getElementById("billDiscount").value = 0;
        document.getElementById("billPaymentMode").value = "cash";
        document.getElementById("billPaymentStatus").value = "paid";
        document.getElementById("billNotes").value = "";
      }
      updateBillTotalPreview();
      billModal.classList.remove("hidden");
    };

    async function submitBill(openPrint) {
      if (!activeBillAppointmentId) return;
      billError.classList.add("hidden");
      const items = [];
      billItemsContainer.querySelectorAll("div").forEach(row => {
        const desc = row.querySelector(".bill-item-desc").value.trim();
        const amt = Number(row.querySelector(".bill-item-amount").value);
        if (desc) items.push({ description: desc, amount: isNaN(amt) ? 0 : amt });
      });
      if (!items.length) {
        billError.textContent = "Please add at least one line item.";
        billError.classList.remove("hidden");
        return;
      }
      try {
        const res = await api(`/dashboard/api/appointments/${activeBillAppointmentId}/bill`, {
          method: "POST",
          body: JSON.stringify({
            items,
            discount: Number(document.getElementById("billDiscount").value) || 0,
            payment_mode: document.getElementById("billPaymentMode").value,
            payment_status: document.getElementById("billPaymentStatus").value,
            notes: document.getElementById("billNotes").value.trim(),
          }),
        });
        billModal.classList.add("hidden");
        await loadAppointments();
        if (openPrint && res.print_url) {
          window.open(res.print_url, "_blank");
        }
      } catch (err) {
        billError.textContent = err.message;
        billError.classList.remove("hidden");
      }
    }

    document.getElementById("addBillItemBtn").addEventListener("click", () => addBillItemRow("", ""));
    document.getElementById("billDiscount").addEventListener("input", updateBillTotalPreview);
    document.getElementById("closeBillModal").addEventListener("click", () => billModal.classList.add("hidden"));
    document.getElementById("saveBillOnlyBtn").addEventListener("click", () => submitBill(false));
    document.getElementById("billForm").addEventListener("submit", (e) => {
      e.preventDefault();
      submitBill(true);
    });

    const bookingModal = document.getElementById("bookingModal");
    const bookingError = document.getElementById("bookingError");
    document.getElementById("newBookingBtn").addEventListener("click", () => {
      bookingError.classList.add("hidden");
      bookingModal.classList.remove("hidden");
    });
    document.getElementById("closeBookingModal").addEventListener("click", () => bookingModal.classList.add("hidden"));
    document.getElementById("bookingForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      bookingError.classList.add("hidden");
      try {
        await api("/dashboard/api/appointments", {
          method: "POST",
          body: JSON.stringify({
            patient_name: document.getElementById("bookPatientName").value.trim(),
            patient_phone: document.getElementById("bookPatientPhone").value.trim(),
            treatment: document.getElementById("bookTreatment").value.trim(),
            doctor_id: document.getElementById("bookDoctor").value ? Number(document.getElementById("bookDoctor").value) : null,
            appointment_date: document.getElementById("bookDate").value,
            appointment_time: document.getElementById("bookTime").value,
            notes: document.getElementById("bookNotes").value.trim(),
          }),
        });
        document.getElementById("bookingForm").reset();
        bookingModal.classList.add("hidden");
        await loadAppointments();
      } catch (err) {
        bookingError.textContent = err.message;
        bookingError.classList.remove("hidden");
      }
    });

    const credModal = document.getElementById("credModal");
    const credError = document.getElementById("credError");
    document.getElementById("credModalBtn").addEventListener("click", () => {
      credError.classList.add("hidden");
      credModal.classList.remove("hidden");
    });
    document.getElementById("closeCredModal").addEventListener("click", () => credModal.classList.add("hidden"));
    document.getElementById("credForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      credError.classList.add("hidden");
      try {
        await api("/dashboard/api/credentials", {
          method: "POST",
          body: JSON.stringify({
            current_password: document.getElementById("currentPassword").value,
            new_username: document.getElementById("newUsername").value.trim() || null,
            new_password: document.getElementById("newPassword").value || null,
          }),
        });
        document.getElementById("credForm").reset();
        credModal.classList.add("hidden");
        await loadMe();
      } catch (err) {
        credError.textContent = err.message;
        credError.classList.remove("hidden");
      }
    });

    document.addEventListener("visibilitychange", () => {
      if (!document.hidden && !dashboardView.classList.contains("hidden")) {
        loadAppointments().catch(() => {});
        loadHandoffs().catch(() => {});
      }
    });

    // Auto-check existing session on page load
    loadMe().catch(() => showLogin());
  </script>
</body>
</html>
"""


@router.get("", response_class=HTMLResponse)
async def dashboard_ui() -> HTMLResponse:
    """Serve the clinic-scoped Staff Dashboard web UI."""
    return HTMLResponse(content=DASHBOARD_HTML)


@router.post("/api/login")
def staff_login(
    payload: StaffLoginRequest,
    response: Response,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Authenticate clinic staff or an individual doctor using their credentials."""
    clean_username = payload.username.strip()

    clinic = db.scalar(
        select(Clinic).where(
            and_(
                Clinic.staff_username == clean_username,
                Clinic.is_active.is_(True),
            )
        )
    )
    if clinic and verify_password(payload.password, clinic.staff_password_hash):
        token = create_session_token(clinic.id, clinic.staff_username, role="clinic")
        response.set_cookie(
            key=SESSION_COOKIE_NAME,
            value=token,
            httponly=True,
            samesite="lax",
            secure=settings.app_env.lower() == "production",
            max_age=max(1, settings.staff_session_ttl_hours) * 3600,
        )
        return {
            "status": "ok",
            "role": "clinic",
            "clinic_id": clinic.id,
            "clinic_name": clinic.name,
            "staff_username": clinic.staff_username,
        }

    doctor = db.scalar(
        select(Doctor)
        .join(Clinic, Doctor.clinic_id == Clinic.id)
        .where(
            and_(
                Doctor.username == clean_username,
                Doctor.is_active.is_(True),
                Clinic.is_active.is_(True),
            )
        )
    )
    if doctor and verify_password(payload.password, doctor.password_hash):
        token = create_session_token(
            doctor.clinic_id,
            doctor.username,
            role="doctor",
            doctor_id=doctor.id,
        )
        response.set_cookie(
            key=SESSION_COOKIE_NAME,
            value=token,
            httponly=True,
            samesite="lax",
            secure=settings.app_env.lower() == "production",
            max_age=max(1, settings.staff_session_ttl_hours) * 3600,
        )
        return {
            "status": "ok",
            "role": "doctor",
            "clinic_id": doctor.clinic_id,
            "clinic_name": doctor.clinic.name,
            "doctor_id": doctor.id,
            "doctor_name": doctor.name,
            "staff_username": doctor.username,
        }

    raise HTTPException(status_code=401, detail="Invalid username or password.")


@router.post("/api/logout")
def staff_logout(response: Response) -> dict[str, str]:
    """Clear the clinic staff session cookie."""
    response.delete_cookie(key=SESSION_COOKIE_NAME)
    return {"status": "logged_out"}


@router.get("/api/me")
def get_current_clinic_profile(
    auth: StaffAuthContext = Depends(_get_authenticated_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Return authenticated clinic (and optional doctor) profile."""
    clinic = auth.clinic
    if auth.role == "doctor" and auth.doctor is not None:
        doctors = [auth.doctor]
    else:
        doctors = list(
            db.scalars(
                select(Doctor)
                .where(and_(Doctor.clinic_id == clinic.id, Doctor.is_active.is_(True)))
                .order_by(Doctor.name.asc())
            ).all()
        )
    return {
        "role": auth.role,
        "today": _clinic_today_str(clinic),
        "clinic": {
            "id": clinic.id,
            "name": clinic.name,
            "city": clinic.city,
            "phone": clinic.phone,
            "timezone": clinic.timezone,
            "staff_username": auth.doctor.username if auth.doctor else clinic.staff_username,
        },
        "doctor": (
            {
                "id": auth.doctor.id,
                "name": auth.doctor.name,
                "specialization": auth.doctor.specialization,
            }
            if auth.doctor
            else None
        ),
        "doctors": [
            {"id": d.id, "name": d.name, "specialization": d.specialization}
            for d in doctors
        ],
    }


@router.get("/api/appointments")
def list_clinic_appointments(
    date_filter: str = Query(default="today"),
    status: str = Query(default="all"),
    doctor_id: int | None = Query(default=None),
    search: str = Query(default=""),
    auth: StaffAuthContext = Depends(_get_authenticated_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """List appointments strictly scoped to the authenticated clinic (and doctor if doctor login)."""
    clinic = auth.clinic
    today_str = _clinic_today_str(clinic)
    tomorrow_str = (
        datetime.strptime(today_str, "%Y-%m-%d").date() + timedelta(days=1)
    ).strftime("%Y-%m-%d")

    conditions: list[Any] = [Appointment.clinic_id == clinic.id]
    if auth.role == "doctor" and auth.doctor is not None:
        conditions.append(Appointment.doctor_id == auth.doctor.id)
    elif doctor_id is not None:
        conditions.append(Appointment.doctor_id == doctor_id)

    if date_filter == "today":
        conditions.append(Appointment.appointment_date == today_str)
    elif date_filter == "tomorrow":
        conditions.append(Appointment.appointment_date == tomorrow_str)
    elif date_filter == "upcoming":
        conditions.append(Appointment.appointment_date >= today_str)
    elif date_filter != "all":
        conditions.append(Appointment.appointment_date == date_filter)

    if status != "all":
        conditions.append(Appointment.status == status)

    clean_search = search.strip()
    if clean_search:
        pattern = f"%{clean_search}%"
        conditions.append(
            or_(
                Appointment.booking_code.ilike(pattern),
                Appointment.patient_name.ilike(pattern),
                Appointment.patient_phone.ilike(pattern),
                Appointment.treatment.ilike(pattern),
            )
        )

    appointments = db.scalars(
        select(Appointment)
        .where(and_(*conditions))
        .order_by(Appointment.appointment_date.asc(), Appointment.appointment_time.asc())
        .limit(200)
    ).all()

    today_base: list[Any] = [
        Appointment.clinic_id == clinic.id,
        Appointment.appointment_date == today_str,
    ]
    if auth.role == "doctor" and auth.doctor is not None:
        today_base.append(Appointment.doctor_id == auth.doctor.id)

    today_total = db.scalar(select(func.count(Appointment.id)).where(and_(*today_base))) or 0
    today_confirmed = (
        db.scalar(
            select(func.count(Appointment.id)).where(
                and_(*today_base, Appointment.status == "confirmed")
            )
        )
        or 0
    )
    today_completed = (
        db.scalar(
            select(func.count(Appointment.id)).where(
                and_(*today_base, Appointment.status == "completed")
            )
        )
        or 0
    )
    open_handoffs = (
        db.scalar(
            select(func.count(LeadHandoff.id)).where(
                and_(
                    LeadHandoff.clinic_id == clinic.id,
                    LeadHandoff.status == "open",
                )
            )
        )
        or 0
    )

    return {
        "summary": {
            "today_total": today_total,
            "today_confirmed": today_confirmed,
            "today_completed": today_completed,
            "open_handoffs": open_handoffs,
        },
        "appointments": [
            {
                "id": a.id,
                "booking_code": a.booking_code,
                "patient_name": a.patient_name,
                "patient_phone": a.patient_phone,
                "treatment": a.treatment,
                "appointment_date": a.appointment_date,
                "appointment_time": a.appointment_time,
                "status": a.status,
                "notes": a.notes,
                "diagnosis": a.diagnosis,
                "prescription": a.prescription,
                "follow_up_date": a.follow_up_date,
                "consulted_at": a.consulted_at.isoformat() if a.consulted_at else None,
                "doctor_id": a.doctor_id,
                "doctor_name": a.doctor.name if a.doctor else "Assigned Doctor",
                "bill": (
                    {
                        "invoice_number": a.bill.invoice_number,
                        "items": a.bill.items_json,
                        "subtotal": a.bill.subtotal,
                        "discount": a.bill.discount,
                        "total_amount": a.bill.total_amount,
                        "payment_mode": a.bill.payment_mode,
                        "payment_status": a.bill.payment_status,
                        "notes": a.bill.notes,
                    }
                    if a.bill
                    else None
                ),
            }
            for a in appointments
        ],
    }


@router.post("/api/appointments", status_code=201)
def create_manual_appointment(
    payload: StaffCreateAppointmentRequest,
    auth: StaffAuthContext = Depends(_get_authenticated_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Allow authenticated clinic staff or doctor to manually create an appointment."""
    clinic = auth.clinic
    try:
        target_date = datetime.strptime(payload.appointment_date, "%Y-%m-%d").date()
        datetime.strptime(payload.appointment_time, "%H:%M")
    except ValueError as exc:
        raise HTTPException(
            status_code=400, detail="Invalid date or time format. Use YYYY-MM-DD and HH:MM."
        ) from exc

    tz = ZoneInfo(clinic.timezone or "Asia/Kolkata")
    if target_date < datetime.now(tz).date():
        raise HTTPException(status_code=400, detail="Cannot book an appointment in the past.")

    doctor: Doctor | None = None
    if auth.role == "doctor" and auth.doctor is not None:
        doctor = auth.doctor
    elif payload.doctor_id is not None:
        doctor = db.scalar(
            select(Doctor).where(
                and_(
                    Doctor.id == payload.doctor_id,
                    Doctor.clinic_id == clinic.id,
                    Doctor.is_active.is_(True),
                )
            )
        )
        if not doctor:
            raise HTTPException(status_code=404, detail="Selected doctor not found for this clinic.")
    else:
        doctor = db.scalar(
            select(Doctor)
            .where(and_(Doctor.clinic_id == clinic.id, Doctor.is_active.is_(True)))
            .order_by(Doctor.id.asc())
        )

    if doctor is not None:
        conflict = db.scalar(
            select(Appointment.id).where(
                and_(
                    Appointment.clinic_id == clinic.id,
                    Appointment.doctor_id == doctor.id,
                    Appointment.appointment_date == payload.appointment_date,
                    Appointment.appointment_time == payload.appointment_time,
                    Appointment.status == "confirmed",
                )
            )
        )
        if conflict:
            raise HTTPException(
                status_code=409,
                detail=f"{doctor.name} already has a confirmed booking at {payload.appointment_time} on {payload.appointment_date}.",
            )

    appointment = Appointment(
        clinic_id=clinic.id,
        doctor_id=doctor.id if doctor else None,
        booking_code=_generate_booking_code(db),
        patient_name=payload.patient_name.strip(),
        patient_phone=payload.patient_phone.strip(),
        treatment=payload.treatment.strip(),
        appointment_date=payload.appointment_date,
        appointment_time=payload.appointment_time,
        status="confirmed",
        notes=payload.notes.strip(),
    )
    db.add(appointment)
    db.commit()
    db.refresh(appointment)

    return {
        "id": appointment.id,
        "booking_code": appointment.booking_code,
        "patient_name": appointment.patient_name,
        "patient_phone": appointment.patient_phone,
        "treatment": appointment.treatment,
        "appointment_date": appointment.appointment_date,
        "appointment_time": appointment.appointment_time,
        "status": appointment.status,
        "doctor_name": doctor.name if doctor else "Assigned Doctor",
    }


@router.post("/api/appointments/{appointment_id}/consult")
def consult_appointment(
    appointment_id: int,
    payload: StaffConsultAppointmentRequest,
    auth: StaffAuthContext = Depends(_get_authenticated_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Save doctor consultation notes, diagnosis, prescription, and optionally mark completed."""
    conditions: list[Any] = [
        Appointment.id == appointment_id,
        Appointment.clinic_id == auth.clinic.id,
    ]
    if auth.role == "doctor" and auth.doctor is not None:
        conditions.append(Appointment.doctor_id == auth.doctor.id)

    appointment = db.scalar(select(Appointment).where(and_(*conditions)))
    if not appointment:
        raise HTTPException(status_code=404, detail="Appointment not found.")

    appointment.diagnosis = payload.diagnosis.strip()
    appointment.prescription = payload.prescription.strip()
    appointment.notes = payload.notes.strip()
    appointment.follow_up_date = payload.follow_up_date.strip()
    appointment.consulted_at = datetime.now(timezone.utc)
    if payload.mark_completed:
        appointment.status = "completed"

    db.commit()
    db.refresh(appointment)
    return {
        "id": appointment.id,
        "status": appointment.status,
        "diagnosis": appointment.diagnosis,
        "prescription": appointment.prescription,
        "follow_up_date": appointment.follow_up_date,
        "consulted_at": appointment.consulted_at.isoformat() if appointment.consulted_at else None,
    }


@router.post("/api/appointments/{appointment_id}/bill")
def save_appointment_bill(
    appointment_id: int,
    payload: StaffSaveBillRequest,
    auth: StaffAuthContext = Depends(_get_authenticated_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Create or update an itemized bill/invoice for an appointment."""
    conditions: list[Any] = [
        Appointment.id == appointment_id,
        Appointment.clinic_id == auth.clinic.id,
    ]
    if auth.role == "doctor" and auth.doctor is not None:
        conditions.append(Appointment.doctor_id == auth.doctor.id)

    appointment = db.scalar(select(Appointment).where(and_(*conditions)))
    if not appointment:
        raise HTTPException(status_code=404, detail="Appointment not found.")

    items_list = [
        {"description": item.description.strip(), "amount": round(item.amount, 2)}
        for item in payload.items
    ]
    subtotal = round(sum(i["amount"] for i in items_list), 2)
    discount = round(payload.discount, 2)
    total_amount = max(0.0, round(subtotal - discount, 2))

    bill = appointment.bill
    if bill is None:
        bill = Bill(
            clinic_id=auth.clinic.id,
            appointment_id=appointment.id,
            invoice_number=_generate_invoice_number(db),
        )
        db.add(bill)

    bill.items_json = items_list
    bill.subtotal = subtotal
    bill.discount = discount
    bill.total_amount = total_amount
    bill.payment_mode = payload.payment_mode
    bill.payment_status = payload.payment_status
    bill.notes = payload.notes.strip()

    db.commit()
    db.refresh(bill)
    return {
        "invoice_number": bill.invoice_number,
        "appointment_id": appointment.id,
        "items": bill.items_json,
        "subtotal": bill.subtotal,
        "discount": bill.discount,
        "total_amount": bill.total_amount,
        "payment_mode": bill.payment_mode,
        "payment_status": bill.payment_status,
        "notes": bill.notes,
        "print_url": f"/dashboard/appointments/{appointment.id}/bill/print",
    }


@router.get("/appointments/{appointment_id}/bill/print", response_class=HTMLResponse)
def print_appointment_bill(
    appointment_id: int,
    auth: StaffAuthContext = Depends(_get_authenticated_context),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    """Render a clean, clinic-branded printable invoice/receipt for an appointment."""
    conditions: list[Any] = [
        Appointment.id == appointment_id,
        Appointment.clinic_id == auth.clinic.id,
    ]
    if auth.role == "doctor" and auth.doctor is not None:
        conditions.append(Appointment.doctor_id == auth.doctor.id)

    appointment = db.scalar(select(Appointment).where(and_(*conditions)))
    if not appointment or not appointment.bill:
        raise HTTPException(status_code=404, detail="Bill not found for this appointment.")

    clinic = auth.clinic
    bill = appointment.bill
    tz = ZoneInfo(clinic.timezone or "Asia/Kolkata")
    issued_at = (
        bill.updated_at.astimezone(tz).strftime("%Y-%m-%d %H:%M")
        if bill.updated_at
        else appointment.appointment_date
    )
    doctor_name = appointment.doctor.name if appointment.doctor else "Assigned Doctor"

    rows_html = "".join(
        f"<tr><td>{idx + 1}</td><td>{html.escape(str(item.get('description', '')))}</td>"
        f"<td style='text-align:right'>INR {float(item.get('amount', 0)):,.2f}</td></tr>"
        for idx, item in enumerate(bill.items_json or [])
    )

    page = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <title>Invoice {html.escape(bill.invoice_number)}</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; color: #0f172a; margin: 0; padding: 24px; background: #f8fafc; }}
    .toolbar {{ max-width: 720px; margin: 0 auto 14px; display: flex; justify-content: flex-end; gap: 8px; }}
    .btn {{ padding: 8px 14px; border-radius: 6px; border: none; font-weight: 600; cursor: pointer; background: #0f766e; color: #fff; }}
    .btn.light {{ background: #e2e8f0; color: #0f172a; }}
    .invoice {{ max-width: 720px; margin: 0 auto; background: #fff; border: 1px solid #cbd5e1; border-radius: 10px; padding: 28px; }}
    .header {{ display: flex; justify-content: space-between; align-items: flex-start; border-bottom: 2px solid #0f766e; padding-bottom: 14px; margin-bottom: 18px; gap: 16px; }}
    .clinic-name {{ font-size: 1.3rem; font-weight: 700; color: #0f766e; }}
    .muted {{ color: #475569; font-size: 0.86rem; line-height: 1.45; }}
    .meta {{ display: grid; grid-template-columns: 1fr 1fr; gap: 14px; margin-bottom: 18px; font-size: 0.9rem; }}
    table {{ width: 100%; border-collapse: collapse; margin-bottom: 16px; font-size: 0.92rem; }}
    th, td {{ padding: 10px 8px; border-bottom: 1px solid #e2e8f0; text-align: left; }}
    th {{ background: #f1f5f9; font-size: 0.8rem; text-transform: uppercase; }}
    .totals {{ margin-left: auto; max-width: 280px; font-size: 0.92rem; }}
    .totals div {{ display: flex; justify-content: space-between; padding: 4px 0; }}
    .totals .grand {{ font-size: 1.08rem; font-weight: 700; border-top: 2px solid #0f172a; padding-top: 8px; margin-top: 4px; }}
    .footer {{ margin-top: 24px; padding-top: 12px; border-top: 1px dashed #cbd5e1; font-size: 0.82rem; color: #475569; display: flex; justify-content: space-between; }}
    @media print {{
      body {{ background: #fff; padding: 0; }}
      .toolbar {{ display: none; }}
      .invoice {{ border: none; border-radius: 0; padding: 10px; }}
    }}
  </style>
</head>
<body>
  <div class="toolbar">
    <button class="btn light" onclick="window.close()">Close</button>
    <button class="btn" onclick="window.print()">Print / Save PDF</button>
  </div>
  <div class="invoice">
    <div class="header">
      <div>
        <div class="clinic-name">{html.escape(clinic.name)}</div>
        <div class="muted">{html.escape(clinic.address)}</div>
        <div class="muted">Phone: {html.escape(clinic.phone)} {f"| {html.escape(clinic.email)}" if clinic.email else ""}</div>
      </div>
      <div style="text-align:right">
        <div style="font-size:1.1rem;font-weight:700">RECEIPT / BILL</div>
        <div class="muted">Invoice: <strong>{html.escape(bill.invoice_number)}</strong></div>
        <div class="muted">Issued: {html.escape(issued_at)}</div>
      </div>
    </div>
    <div class="meta">
      <div>
        <div><strong>Patient:</strong> {html.escape(appointment.patient_name)}</div>
        <div><strong>Phone:</strong> {html.escape(appointment.patient_phone)}</div>
        <div><strong>Booking Code:</strong> {html.escape(appointment.booking_code)}</div>
      </div>
      <div>
        <div><strong>Doctor:</strong> {html.escape(doctor_name)}</div>
        <div><strong>Visit Date:</strong> {html.escape(appointment.appointment_date)} {html.escape(appointment.appointment_time)}</div>
        <div><strong>Payment:</strong> {html.escape(bill.payment_status.upper())} ({html.escape(bill.payment_mode.upper())})</div>
      </div>
    </div>
    <table>
      <thead>
        <tr><th style="width:48px">#</th><th>Description</th><th style="text-align:right">Amount</th></tr>
      </thead>
      <tbody>{rows_html}</tbody>
    </table>
    <div class="totals">
      <div><span>Subtotal</span><span>INR {bill.subtotal:,.2f}</span></div>
      <div><span>Discount</span><span>- INR {bill.discount:,.2f}</span></div>
      <div class="grand"><span>Total</span><span>INR {bill.total_amount:,.2f}</span></div>
    </div>
    {f"<div class='muted' style='margin-top:12px'><strong>Notes:</strong> {html.escape(bill.notes)}</div>" if bill.notes else ""}
    <div class="footer">
      <span>Thank you for visiting {html.escape(clinic.name)}</span>
      <span>Authorized Signature</span>
    </div>
  </div>
  <script>window.addEventListener("load", () => setTimeout(() => window.print(), 250));</script>
</body>
</html>"""
    return HTMLResponse(content=page)


@router.patch("/api/appointments/{appointment_id}/status")
def update_appointment_status(
    appointment_id: int,
    payload: StaffAppointmentStatusRequest,
    auth: StaffAuthContext = Depends(_get_authenticated_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Update appointment status strictly within the authenticated clinic/doctor scope."""
    conditions: list[Any] = [
        Appointment.id == appointment_id,
        Appointment.clinic_id == auth.clinic.id,
    ]
    if auth.role == "doctor" and auth.doctor is not None:
        conditions.append(Appointment.doctor_id == auth.doctor.id)

    appointment = db.scalar(select(Appointment).where(and_(*conditions)))
    if not appointment:
        raise HTTPException(status_code=404, detail="Appointment not found.")

    appointment.status = payload.status
    if payload.notes is not None:
        appointment.notes = payload.notes.strip()
    db.commit()
    db.refresh(appointment)
    return {"id": appointment.id, "status": appointment.status}


@router.get("/api/handoffs")
def list_clinic_handoffs(
    auth: StaffAuthContext = Depends(_get_authenticated_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """List front-desk callback and emergency handoffs for the authenticated clinic."""
    clinic = auth.clinic
    handoffs = db.scalars(
        select(LeadHandoff)
        .where(LeadHandoff.clinic_id == clinic.id)
        .order_by(LeadHandoff.created_at.desc())
        .limit(100)
    ).all()
    tz = ZoneInfo(clinic.timezone or "Asia/Kolkata")
    return {
        "handoffs": [
            {
                "id": h.id,
                "patient_name": h.patient_name,
                "patient_phone": h.patient_phone,
                "reason": h.reason,
                "urgency": h.urgency,
                "summary": h.summary,
                "status": h.status,
                "created_at": h.created_at.astimezone(tz).strftime("%Y-%m-%d %H:%M")
                if h.created_at
                else "",
            }
            for h in handoffs
        ]
    }


@router.patch("/api/handoffs/{handoff_id}/status")
def update_handoff_status(
    handoff_id: int,
    payload: StaffHandoffStatusRequest,
    auth: StaffAuthContext = Depends(_get_authenticated_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Resolve or reopen a callback handoff within the authenticated clinic."""
    handoff = db.scalar(
        select(LeadHandoff).where(
            and_(
                LeadHandoff.id == handoff_id,
                LeadHandoff.clinic_id == auth.clinic.id,
            )
        )
    )
    if not handoff:
        raise HTTPException(status_code=404, detail="Handoff not found.")

    handoff.status = payload.status
    db.commit()
    return {"id": handoff.id, "status": handoff.status}


@router.post("/api/credentials")
def update_clinic_credentials(
    payload: StaffUpdateCredentialsRequest,
    response: Response,
    auth: StaffAuthContext = Depends(_get_authenticated_context),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    """Allow the logged-in clinic or doctor to update their own username or password."""
    if auth.role == "doctor" and auth.doctor is not None:
        doc = auth.doctor
        if not verify_password(payload.current_password, doc.password_hash):
            raise HTTPException(status_code=400, detail="Current password is incorrect.")
        if payload.new_username:
            clean_user = payload.new_username.strip()
            conflict_clinic = db.scalar(select(Clinic.id).where(Clinic.staff_username == clean_user))
            conflict_doc = db.scalar(
                select(Doctor.id).where(and_(Doctor.username == clean_user, Doctor.id != doc.id))
            )
            if conflict_clinic or conflict_doc:
                raise HTTPException(status_code=409, detail="Username is already taken.")
            doc.username = clean_user
        if payload.new_password:
            doc.password_hash = hash_password(payload.new_password)
        db.commit()
        token = create_session_token(doc.clinic_id, doc.username, role="doctor", doctor_id=doc.id)
        updated_username = doc.username
    else:
        clinic = auth.clinic
        if not verify_password(payload.current_password, clinic.staff_password_hash):
            raise HTTPException(status_code=400, detail="Current password is incorrect.")
        if payload.new_username:
            clean_user = payload.new_username.strip()
            conflict_clinic = db.scalar(
                select(Clinic.id).where(
                    and_(Clinic.staff_username == clean_user, Clinic.id != clinic.id)
                )
            )
            conflict_doc = db.scalar(select(Doctor.id).where(Doctor.username == clean_user))
            if conflict_clinic or conflict_doc:
                raise HTTPException(status_code=409, detail="Username is already taken.")
            clinic.staff_username = clean_user
        if payload.new_password:
            clinic.staff_password_hash = hash_password(payload.new_password)
        db.commit()
        token = create_session_token(clinic.id, clinic.staff_username, role="clinic")
        updated_username = clinic.staff_username

    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        secure=settings.app_env.lower() == "production",
        max_age=max(1, settings.staff_session_ttl_hours) * 3600,
    )
    return {"status": "updated", "staff_username": updated_username}
