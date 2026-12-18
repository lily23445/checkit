from sqlalchemy.dialects import postgresql

from backend.core.dbtypes import json_has
from backend.models import Flag


def test_json_has_compiles_to_jsonb_containment():
    sql = str(json_has(Flag.person_ids, "per_1").compile(dialect=postgresql.dialect()))
    assert "@>" in sql and "LIKE" not in sql.upper()
