"""Print detection quality vs planted ground truth."""
from backend.core.db import SessionLocal
from backend.routes.analytics import evaluate
from sqlalchemy import select, func
from backend.models import Flag, Case, Suppression
db = SessionLocal()
r = evaluate(db=db, user=None)
print("recall", r["recall"], r["scenarios_caught"], "/", r["scenarios_total"])
for s in r["scenarios"]:
    if not s["caught"]: print("  MISSED", s["scenario"], s["description"], "caught_by", s["caught_by"])
for l in r["legit"]:
    print("  legit", l["scenario"], "ok" if l["ok"] else f"FALSE ALARMS {l['false_alarms_from']}", l["description"][:60])
for x in r["rules"]: print("  rule", x["rule"], x["flags"], "prec", x["precision"])
print("cases open", db.execute(select(Case.max_severity, func.count()).where(Case.status=="open").group_by(Case.max_severity)).all())
print("suppressions", db.execute(select(Suppression.reason, func.count()).group_by(Suppression.reason)).all())
