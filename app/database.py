import os
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import scoped_session, sessionmaker, declarative_base
from app.config import Config


def _redact_db_url(url: str) -> str:
    """Return database URL with password redacted for safe logging."""
    try:
        return make_url(url).render_as_string(hide_password=True)
    except Exception:
        return "<invalid-db-url>"


def resolve_database_url() -> str:
    """Resolve database URL; fail loudly if a configured external DB cannot be reached."""
    configured_url = Config.DATABASE_URL
    if not configured_url:
        if Config.IS_PRODUCTION:
            raise RuntimeError("DATABASE_URL must be configured in production.")
        return "sqlite:///chat_history.db"
    return configured_url


def try_connect(url: str) -> bool:
    """Test database connectivity without exposing credentials."""
    if url.startswith("sqlite"):
        return True
    try:
        import psycopg2
        conn = psycopg2.connect(url, connect_timeout=5)
        conn.close()
        return True
    except Exception as e:
        print(f"Error: Database connection to {_redact_db_url(url)} failed: {e}")
        return False


db_url = resolve_database_url()

if not db_url.startswith("sqlite") and not try_connect(db_url):
    raise RuntimeError(
        f"Configured database {_redact_db_url(db_url)} is unreachable. Refusing to fall back to SQLite."
    )

connect_args = {"check_same_thread": False} if db_url.startswith("sqlite") else {}
engine = create_engine(
    db_url,
    connect_args=connect_args,
    pool_pre_ping=not db_url.startswith("sqlite"),
)

db_session = scoped_session(sessionmaker(autocommit=False, autoflush=False, bind=engine))

Base = declarative_base()
Base.query = db_session.query_property()


def init_db(run_migrations: bool = True):
    # Import models to register with Base metadata
    import app.models.user  # noqa: F401
    import app.models.conversation  # noqa: F401
    import app.models.message  # noqa: F401
    import app.models.audit_log  # noqa: F401

    if not run_migrations:
        return

    from alembic.config import Config as AlembicConfig
    from alembic import command

    ini_path = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "alembic.ini"))
    alembic_cfg = AlembicConfig(ini_path)
    # Escape '%' for configparser interpolation in AlembicConfig
    alembic_cfg.set_main_option("sqlalchemy.url", db_url.replace("%", "%%"))

    command.upgrade(alembic_cfg, "head")
    print("Database migrations applied successfully via Alembic.")
