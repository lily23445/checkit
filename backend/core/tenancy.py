import copy

from sqlalchemy.orm import Session as DbSession

from backend.core.config import DEFAULT_TENANT_CONFIG
from backend.models import Tenant

DEFAULT_TENANT_ID = "tnt_demo"


def deep_merge(base: dict, override: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (override or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def get_tenant(db: DbSession, tenant_id: str = DEFAULT_TENANT_ID) -> Tenant:
    t = db.get(Tenant, tenant_id)
    if t is None:
        t = Tenant(id=tenant_id, name="Demo Institute of Technology", mode="education",
                   config=copy.deepcopy(DEFAULT_TENANT_CONFIG))
        db.add(t)
        db.flush()
    return t


def tenant_config(db: DbSession, tenant_id: str = DEFAULT_TENANT_ID) -> dict:
    return deep_merge(DEFAULT_TENANT_CONFIG, get_tenant(db, tenant_id).config or {})


def rule_cfg(cfg: dict, rule_id: str) -> dict:
    return cfg.get("rules", {}).get(rule_id, {"enabled": True})
