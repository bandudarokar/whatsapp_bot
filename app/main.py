"""FastAPI application entrypoint, lifespan startup, and health check."""

from contextlib import asynccontextmanager
import logging

from fastapi import Depends, FastAPI
from fastapi.responses import RedirectResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import SessionLocal, get_db, init_db
from app.models import Clinic
from app.routers import dashboard, simulator, webhook
from app.schemas import HealthResponse
from app.seed import seed_demo_clinics
from app.services.staff_auth import ensure_clinic_staff_credentials

settings = get_settings()

logging.basicConfig(
    level=getattr(logging, settings.log_level.upper(), logging.INFO),
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Initialize SQLite schema and optionally seed demo clinics on startup."""
    init_db()
    with SessionLocal() as db:
        if settings.auto_seed_demo:
            clinic = seed_demo_clinics(db)
            logger.info("Demo clinic ready: %s (id=%s)", clinic.name, clinic.id)
        ensure_clinic_staff_credentials(db)
    yield


app = FastAPI(
    title=settings.app_name,
    version="1.0.0",
    description="Multi-tenant 24/7 WhatsApp Appointment & FAQ Bot for Healthcare Clinics.",
    lifespan=lifespan,
)

app.include_router(webhook.router)
app.include_router(simulator.router)
app.include_router(dashboard.router)


@app.get("/", include_in_schema=False)
async def root() -> RedirectResponse:
    """Redirect root to the interactive WhatsApp simulator UI."""
    return RedirectResponse(url="/simulator")


@app.get("/health", response_model=HealthResponse, tags=["Health"])
def health_check(db: Session = Depends(get_db)) -> HealthResponse:
    """Health check endpoint reporting active tenant count."""
    clinics_count = db.scalar(select(func.count(Clinic.id))) or 0
    return HealthResponse(
        status="ok",
        app_name=settings.app_name,
        environment=settings.app_env,
        clinics_count=clinics_count,
    )
