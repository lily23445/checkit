"""End-to-end check of the trained risk model and register OCR through the HTTP API."""
import sys, time, httpx
B = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000"
SID = sys.argv[2] if len(sys.argv) > 2 else None
c = httpx.Client(base_url=B, timeout=120)
staff = c.get("/api/auth/demo-users").json()["staff"]
def login(uid): return {"Authorization": "Bearer " + c.post("/api/auth/demo-login", json={"user_id": uid}).json()["token"]}
dean = login(next(u["id"] for u in staff if u["role"] == "oversight"))

st = c.get("/api/ml/status", headers=dean).json()
print("model trained:", st.get("trained"), "| test AP model", (st.get("model") or {}).get("avg_precision"), "vs rules", (st.get("rules_only") or {}).get("avg_precision"))
items = c.get("/api/cases?status=open&limit=5", headers=dean).json()["items"]
for x in items: print(f"  {x['severity']:4s} risk={x['ml_score']} rules={round(x['confidence'],2)}  {x['title'][:70]}")
d = c.get(f"/api/cases/{items[0]['id']}", headers=dean).json()
print("why:", [(e["label"], e["value"], e["effect"]) for e in d["ml_explanation"]])
print("retrain:", c.post("/api/ml/train", headers=dean).json())
for _ in range(60):
    time.sleep(1)
    s2 = c.get("/api/ml/status", headers=dean).json()
    if not s2["training"]: break
print("retrained at", s2["trained_at"], "error", s2["last_error"], "reviewer labels", s2["label_sources"]["reviewer"])

if SID:
    from sqlalchemy import select
    sys.path.insert(0, ".")
    from backend.core.db import SessionLocal
    from backend.models import Session, User
    db = SessionLocal(); s = db.get(Session, SID)
    t = login(db.execute(select(User).where(User.person_id == s.capturer_id)).scalar().id)
    r = c.post(f"/api/capture/register/upload?session_id={SID}", headers=t,
               files={"file": ("register.png", open("templates/sample_register.png", "rb"), "image/png")}).json()
    print("OCR:", r.get("engine"), r.get("summary"), "missing", [m["external_id"] for m in r.get("missing", [])])
    rows = [x for x in r["rows"] if x["status"] == "present"]
    print("confirm:", c.post("/api/capture/register/confirm", headers=t, json={"session_id": SID, "rows": rows}).json())
    print("again (idempotent):", c.post("/api/capture/register/confirm", headers=t, json={"session_id": SID, "rows": rows}).json())
    att = c.get(f"/api/sessions/{SID}", headers=dean)
    print("session view:", att.status_code)
