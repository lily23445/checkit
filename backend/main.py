from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.core.db import init_db
from backend.core import tenant_filter  # noqa: F401  (limits every signed-in request to its own institution)

from backend.routes import analytics, auth, automation, capture, events, flags, misc, passkeys, people, reports, sessions, setup

app = FastAPI(title="CheckIt — Smart Attendance Irregularity & Proxy Detection", version="1.0.0")
init_db()
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

for r in (auth, events, flags, people, sessions, capture, setup, reports, analytics, misc, passkeys, automation):
    app.include_router(r.router)


@app.get("/api/health")
def health():
    return {"ok": True}


@app.on_event("startup")
def _start_scheduler():
    from backend.core.config import get_settings
    from backend.detection import risk_model
    risk_model.ensure_trained_async()
    if get_settings().run_scheduler:
        from backend.services import scheduler
        scheduler.start()
