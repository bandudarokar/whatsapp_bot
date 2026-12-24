"""SQLAlchemy database engine, session factory, and Base class."""

from collections.abc import Generator
from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import get_settings

settings = get_settings()

connect_args = {}
if settings.database_url.startswith("sqlite"):
    connect_args["check_same_thread"] = False

engine = create_engine(
    settings.database_url,
    connect_args=connect_args,
    pool_pre_ping=True,
    future=True,
)


@event.listens_for(engine, "connect")
def _set_sqlite_pragma(dbapi_connection, _connection_record) -> None:
    """Enable SQLite foreign keys and WAL mode for better concurrency."""
    if settings.database_url.startswith("sqlite"):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.close()


SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine,
    expire_on_commit=False,
)


class Base(DeclarativeBase):
    """Declarative base for all ORM models."""


def get_db() -> Generator[Session, None, None]:
    """Yield a database session per request and close it cleanly."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _ensure_schema_migrations() -> None:
    """Idempotently add new columns to existing tables (PostgreSQL & SQLite)."""
    migrations: list[tuple[str, str, str]] = [
        ("clinics", "clinic_type", "VARCHAR(50) NOT NULL DEFAULT 'general'"),
        ("clinics", "custom_instructions", "TEXT NOT NULL DEFAULT ''"),
        ("clinics", "staff_username", "VARCHAR(80) NOT NULL DEFAULT ''"),
        ("clinics", "staff_password_hash", "VARCHAR(255) NOT NULL DEFAULT ''"),
        ("doctors", "department", "VARCHAR(100) NOT NULL DEFAULT ''"),
        ("doctors", "slot_duration_minutes", "INTEGER"),
        ("doctors", "username", "VARCHAR(80) NOT NULL DEFAULT ''"),
        ("doctors", "password_hash", "VARCHAR(255) NOT NULL DEFAULT ''"),
        ("appointments", "diagnosis", "TEXT NOT NULL DEFAULT ''"),
        ("appointments", "prescription", "TEXT NOT NULL DEFAULT ''"),
        ("appointments", "follow_up_date", "VARCHAR(10) NOT NULL DEFAULT ''"),
        ("appointments", "consulted_at", "TIMESTAMP"),
    ]
    inspector = inspect(engine)
    existing_tables = set(inspector.get_table_names())

    with engine.begin() as conn:
        for table_name, column_name, column_ddl in migrations:
            if table_name not in existing_tables:
                continue
            existing_cols = {col["name"] for col in inspector.get_columns(table_name)}
            if column_name not in existing_cols:
                conn.execute(
                    text(f"ALTER TABLE {table_name} ADD COLUMN {column_name} {column_ddl}")
                )


def init_db() -> None:
    """Create all database tables if they do not exist and apply column migrations."""
    import app.models  # noqa: F401

    Base.metadata.create_all(bind=engine)
    _ensure_schema_migrations()
