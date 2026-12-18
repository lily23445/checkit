from contextlib import contextmanager

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from backend.core.config import get_settings

_settings = get_settings()
_url = _settings.database_url
if not _url.startswith("postgresql"):
    raise SystemExit(
        "DATABASE_URL must point at PostgreSQL (Supabase). Put the Session pooler connection string in .env, e.g.\n"
        "DATABASE_URL=postgresql+psycopg://postgres.<project-ref>:<password>@aws-1-ap-south-1.pooler.supabase.com:5432/postgres")
# After a Wi-Fi drop, connections must fail fast and be replaced, not hang: a hung connection holds a
# worker thread, and once they are all held every page (even sign-in) waits forever until a restart.
# connect_timeout caps a new connection; TCP keepalives notice a dead one within ~1 min; pool_timeout
# makes a request give up with an error instead of queueing forever; pre_ping swaps out stale ones.
engine = create_engine(_url, pool_pre_ping=True, pool_recycle=300, pool_timeout=15,
                       pool_size=_settings.db_pool_size, max_overflow=_settings.db_max_overflow,
                       connect_args={"connect_timeout": 10, "keepalives": 1, "keepalives_idle": 30,
                                     "keepalives_interval": 10, "keepalives_count": 3,
                                     # Supabase transaction pooler (port 6543) cannot keep prepared statements
                                     **({"prepare_threshold": None} if ":6543/" in _url else {})})

SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def init_db():
    import backend.models  # noqa: F401
    Base.metadata.create_all(engine)
    _add_missing_columns()


def _add_missing_columns():
    """Tiny forward-only migration: add columns introduced after a database was first created."""
    from sqlalchemy import inspect, text
    insp = inspect(engine)
    with engine.begin() as conn:
        for table in Base.metadata.sorted_tables:
            if not insp.has_table(table.name):
                continue
            have = {c["name"] for c in insp.get_columns(table.name)}
            for col in table.columns:
                if col.name not in have and col.nullable:
                    conn.execute(text(f'ALTER TABLE {table.name} ADD COLUMN {col.name} {col.type.compile(engine.dialect)}'))
        if insp.has_table("person"):
            columns = {c["name"]: c for c in insp.get_columns("person")}
            if "residence" in columns and not columns["residence"]["nullable"]:
                conn.execute(text("ALTER TABLE person ALTER COLUMN residence DROP NOT NULL"))


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@contextmanager
def session_scope():
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
