# Dental Clinic 24/7 WhatsApp AI Agent

A production-ready, multi-tenant **WhatsApp Appointment & FAQ Bot for Dental Clinics** powered by **FastAPI**, **Google Gemini (`google-genai`)**, **SQLite + SQLAlchemy**, and the **Meta WhatsApp Cloud API**.

A single backend serves multiple dental clinics simultaneously, strictly isolated by `clinic_id` (resolved from each clinic's Meta WhatsApp `phone_number_id`).

---

## Features

- **Multi-Tenant Isolation**: Every clinic has its own doctors, working hours, treatment pricing, FAQs, appointments, chat sessions, and human handoffs — strictly scoped to `clinic_id`.
- **Automatic Gemini Function Calling (`google-genai`)**:
  - `get_clinic_info_and_faqs` — clinic address, timings, doctors, treatments, pricing, and FAQs.
  - `check_available_slots` — real-time slot computation excluding doctor breaks, past times, and existing confirmed bookings.
  - `book_appointment` — double-booking-safe appointment creation with unique `APT-XXXX` booking codes.
  - `list_my_appointments` — patient-scoped appointment lookup.
  - `reschedule_appointment` & `cancel_appointment` — self-service appointment management.
  - `request_human_handoff` — immediate escalation for dental emergencies or front-desk callbacks.
- **Official Meta WhatsApp Cloud API**:
  - `GET /webhook` for Meta hub verification.
  - `POST /webhook` with `X-Hub-Signature-256` HMAC-SHA256 verification, `wamid` idempotency deduplication, and non-blocking async background processing.
- **Built-in Browser WhatsApp Simulator (`/simulator`)**:
  - Test multi-tenant conversations, appointment bookings, and emergency handoffs locally without a Meta Business account.

---

## Quick Start

### 1. Create a virtual environment & install dependencies

```bash
cd dental-whatsapp-agent
python -m venv .venv

# Windows (PowerShell)
.\.venv\Scripts\Activate.ps1
# macOS / Linux
# source .venv/bin/activate

pip install -r requirements.txt
```

### 2. Configure environment variables

```bash
cp .env.example .env
```

Edit `.env` and set your `GEMINI_API_KEY` (and Meta WhatsApp credentials when deploying to production).

### 3. Run the server

```bash
uvicorn app.main:app --reload --port 8000
```

On startup, the app automatically initializes SQLite (`dental_bot.db`) and seeds two demo clinics:
1. **SmileCare Dental Clinic, Wakad** (`phone_number_id`: `100000000000001`)
2. **PearlBright Dental Studio, Baner** (`phone_number_id`: `100000000000002`)

### 4. Open the WhatsApp Simulator

Visit [http://localhost:8000/simulator](http://localhost:8000/simulator) in your browser to chat with either clinic, book appointments, and inspect live database state in the sidebar.

Interactive API docs are available at [http://localhost:8000/docs](http://localhost:8000/docs).

---

## Meta WhatsApp Cloud API Setup

1. Expose your local server using a tunnel (e.g. `ngrok http 8000`) or deploy to a cloud host with HTTPS.
2. In the **Meta Developer Portal → WhatsApp → Configuration**:
   - **Callback URL**: `https://<your-domain>/webhook`
   - **Verify Token**: must match `WHATSAPP_VERIFY_TOKEN` in `.env`
   - Subscribe to the `messages` webhook field.
3. Set `WHATSAPP_APP_SECRET` and `WHATSAPP_ACCESS_TOKEN` in `.env`.
4. Add each clinic's `phone_number_id` into the `clinics` table (optionally with a per-clinic `whatsapp_access_token`).
