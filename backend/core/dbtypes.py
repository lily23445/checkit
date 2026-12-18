"""Column types and helpers. CheckIt runs on PostgreSQL only (Supabase in the hosted setup)."""
from datetime import timezone

from sqlalchemy import DateTime, String, cast
from sqlalchemy.dialects.postgresql import JSONB, insert
from sqlalchemy.types import TypeDecorator

# Real jsonb: supports containment (@>) and indexing, unlike plain json.
JSONType = JSONB


class UTCDateTime(TypeDecorator):
    """Always store UTC, always return timezone-aware UTC."""
    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)


def json_has(col, value: str):
    """JSON array column contains a string value."""
    from backend.core.db import engine
    if engine.dialect.name == "postgresql":
        return cast(col, JSONB).contains([value])
    return cast(col, String).like(f'%"{value}"%')


def upsert(db, model, rows: list[dict], index_elements: list[str], update_cols: list[str] | None = None):
    if not rows:
        return
    stmt = insert(model).values(rows)
    if update_cols:
        stmt = stmt.on_conflict_do_update(index_elements=index_elements,
                                          set_={k: stmt.excluded[k] for k in update_cols})
    else:
        stmt = stmt.on_conflict_do_nothing(index_elements=index_elements)
    db.execute(stmt)
