from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.core.db import init_db
from backend.core import tenant_filter  # noqa: F401  (limits every signed-in request to its own institution)

<<<<<<< HEAD
from backend.routes import analytics, auth, capture, events, flags, misc, passkeys, people, reports, sessions, setup
=======
from backend.routes import analytics, auth, automation, capture, events, flags, misc, passkeys, people, reports, sessions, setup, workforce
>>>>>>> origin/main

app = FastAPI(title="CheckIt — Smart Attendance Irregularity & Proxy Detection", version="1.0.0")


from fastapi import Request  # noqa: E402
from fastapi.responses import JSONResponse  # noqa: E402
from sqlalchemy.exc import OperationalError  # noqa: E402


@app.exception_handler(OperationalError)
async def _db_unreachable(request: Request, exc: OperationalError):
    # Usually the internet dropped. The app recovers by itself once it is back; say so instead of a bare 500.
    return JSONResponse(status_code=503, content={"detail": "Can't reach the database right now. Check the "
                                                            "internet connection and try again in a moment."})
init_db()
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

<<<<<<< HEAD
for r in (auth, events, flags, people, sessions, capture, setup, reports, analytics, misc, passkeys):
=======
for r in (auth, events, flags, people, sessions, capture, setup, reports, analytics, misc, passkeys, automation, workforce):
>>>>>>> origin/main
    app.include_router(r.router)


@app.get("/api/health")
def health():
    return {"ok": True}



# Hosted deploys: serve the built React app (frontend/dist) from the same origin as the API.
from pathlib import Path  # noqa: E402
from fastapi.responses import FileResponse  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402

_dist = Path(__file__).resolve().parent.parent / "frontend" / "dist"
if (_dist / "index.html").exists():
    app.mount("/assets", StaticFiles(directory=_dist / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def _spa(path: str):
        if path.startswith(("api/", "webhooks/")):
            return JSONResponse(status_code=404, content={"detail": "Not Found"})
        f = (_dist / path).resolve()
        if path and f.is_file() and _dist in f.parents:
            return FileResponse(f)
        return FileResponse(_dist / "index.html")


@app.on_event("startup")
def _start_scheduler():
    from backend.core.config import get_settings
    from backend.detection import risk_model
    risk_model.ensure_trained_async()
    if get_settings().run_scheduler:
        from backend.services import scheduler
        scheduler.start()
