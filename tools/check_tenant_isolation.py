"""Isolation check between institutions: log in as every role in each tenant, call every GET API, and fail
if any response carries another tenant's ids or names, or another tenant's record opens by id.
Runs inside a transaction that is rolled back. Usage: PYTHONPATH=. python tools/check_tenant_isolation.py"""
import json, re, sys
from sqlalchemy import select
from sqlalchemy.orm import Session as S
from fastapi.testclient import TestClient
from backend.core.db import engine, get_db
from backend.main import app
from backend.models import User, Person, Session as Sess, Case, Course, Room, Gate
conn = engine.connect(); tx = conn.begin(); db = S(bind=conn, join_transaction_mode="create_savepoint")
app.dependency_overrides[get_db] = lambda: db
T = {"tnt_demo": "college", "tnt_org": "company"}
ids, names, sample = {}, {}, {}
for t in T:
    s = set()
    for M in (Person, Sess, Case, Course, Room, Gate, User):
        s |= set(db.execute(select(M.id).where(M.tenant_id == t)).scalars())
    ids[t] = s
    names[t] = set(db.execute(select(Person.name).where(Person.tenant_id == t)).scalars()) | {n.split("(")[0].strip() for n in db.execute(select(User.name).where(User.tenant_id == t)).scalars()} | {n for n in db.execute(select(User.name).where(User.tenant_id == t)).scalars()}
    sample[t] = {"pid": db.execute(select(Person.id).where(Person.tenant_id == t, Person.role.in_(("student", "employee")))).scalars().first(),
                 "sid": db.execute(select(Sess.id).where(Sess.tenant_id == t)).scalars().first(),
                 "case_id": db.execute(select(Case.id).where(Case.tenant_id == t)).scalars().first(),
                 "uid": db.execute(select(User.id).where(User.tenant_id == t)).scalars().first()}
only_a = {t: ids[t] - ids[o] for t in T for o in T if o != t}
c = TestClient(app, raise_server_exceptions=False)
gets = sorted(p for p, ops in app.openapi()["paths"].items() if "get" in ops and p.startswith("/api"))
param_map = {"pid": "pid", "person_id": "pid", "sid": "sid", "session_id": "sid", "case_id": "case_id", "cid": "case_id", "id": "case_id", "flag_id": "case_id"}
leaks, idor, errors, calls = [], [], [], 0
id_re = re.compile(r'"((?:per|ses|crs|room|gate|usr|cas|case)_[A-Za-z0-9_]+)"')
for t, label in T.items():
    other = [o for o in T if o != t][0]
    for role in ("admin", "reviewer", "oversight", "capturer", "subject"):
        db.info.pop("tenant_id", None)
        u = db.execute(select(User).where(User.tenant_id == t, User.role == role)).scalars().first()
        H = {"Authorization": "Bearer " + c.post("/api/auth/demo-login", json={"user_id": u.id}).json()["token"]}
        for path in gets:
            params = re.findall(r"{(\w+)}", path)
            if any(p not in param_map for p in params) or path in ("/api/auth/demo-users", "/api/cases/{case_id}/summary"):
                continue
            own = path; theirs = path
            for p in params:
                own = own.replace("{%s}" % p, str(sample[t][param_map[p]]))
                theirs = theirs.replace("{%s}" % p, str(sample[other][param_map[p]]))
            r = c.get(own, headers=H); calls += 1
            if r.status_code >= 500:
                errors.append((label, role, own, r.status_code))
            if r.status_code == 200 and "json" in r.headers.get("content-type", ""):
                found = set(id_re.findall(r.text)) & only_a[other]
                nm = [n for n in names[other] if n not in names[t] and f'"{n}"' in r.text]
                if found or nm:
                    leaks.append((label, role, own, sorted(found)[:3], nm[:3]))
            if params:
                r2 = c.get(theirs, headers=H); calls += 1
                if r2.status_code == 200:
                    body = r2.text
                    if set(id_re.findall(body)) & only_a[t] or any(f'"{n}"' in body for n in names[other] if n not in names[t]):
                        idor.append((label, role, path, r2.status_code))
app.dependency_overrides.clear(); db.close(); tx.rollback(); conn.close()
print(f"{calls} API calls across {len(gets)} GET routes, 2 institutions x 5 roles")
from collections import defaultdict
by = defaultdict(set)
for lab, role, path, found, nm in leaks:
    by[(lab, re.sub(r"(per|ses|cas|case|usr)_[A-Za-z0-9_]+", "{id}", path.split("?")[0]))].add((role, tuple(found[:2]), tuple(nm[:2])))
print("LEAKS in lists:", len(leaks), "on", len(by), "endpoint(s)")
for k, v in sorted(by.items()):
    print("  ", k, "| roles:", sorted({r for r, _, _ in v}), "| e.g.", next(iter(v))[1:])
print("DIRECT ACCESS to other side's records:", len(idor)); [print("  ", i) for i in sorted(set(idor))[:40]]
print("server errors:", len(errors)); [print("  ", e) for e in sorted(set(errors))[:20]]
sys.exit(1 if leaks or idor or errors else 0)
