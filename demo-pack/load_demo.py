"""Load a demo-pack profile into a running CheckIt server, in the only order that works:
roster -> timetable -> gate scans -> attendance export -> detection.

    .\\.venv\\Scripts\\python demo-pack\\load_demo.py college
    .\\.venv\\Scripts\\python demo-pack\\load_demo.py company
    .\\.venv\\Scripts\\python demo-pack\\load_demo.py college --server https://<your-render-app>.onrender.com

Signs in as that institution's demo admin (admin@demo.local / admin@northwind.local, password = DEMO_PASSWORD
from .env, a test value). Gate scans go through the real signed RFID webhook (WEBHOOK_KEY_RFID from .env).
Only adds rows: people, sessions and scans are matched on their IDs, so running it twice is safe.
"""
import argparse
import csv
import hashlib
import hmac
import json
import time
from datetime import datetime, timedelta
from pathlib import Path

import httpx

HERE = Path(__file__).resolve().parent
ADMINS = {"college": "admin@demo.local", "company": "admin@northwind.local"}


def env(name: str, default: str) -> str:
    f = HERE.parent / ".env"
    if f.exists():
        for line in f.read_text(encoding="utf-8").splitlines():
            if line.strip().startswith(f"{name}="):
                return line.split("=", 1)[1].strip().strip('"')
    return default


def step(n, text):
    print(f"\n[{n}/5] {text}")


def show(r: httpx.Response):
    if r.status_code >= 400:
        raise SystemExit(f"   FAILED {r.status_code}: {r.text[:400]}")
    body = r.json()
    errs = body.get("errors") if isinstance(body, dict) else None
    print("   ", {k: v for k, v in body.items() if k != "errors"} if isinstance(body, dict) else body)
    for e in (errs or [])[:10]:
        print("    row error:", e)
    return body


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("profile", choices=["college", "company"])
    ap.add_argument("--server", default="http://127.0.0.1:8000", help="API address (default: local backend)")
    ap.add_argument("--email", help="admin email (default: the demo admin of that institution)")
    ap.add_argument("--password", help="admin password (default: DEMO_PASSWORD from .env)")
    a = ap.parse_args()
    folder = HERE / a.profile
    base = a.server.rstrip("/")
    c = httpx.Client(timeout=120)

    # I1 flags any imported mark that arrives more than 24 h after its session ended.
    rows = list(csv.DictReader(open(folder / "2_timetable.csv", encoding="utf-8")))
    first_end = min(datetime.fromisoformat(r["end"]) for r in rows)
    hist_end = max(datetime.fromisoformat(r["end"]) for r in rows if r["start"][:10] == first_end.date().isoformat())
    if datetime.now() - first_end > timedelta(hours=23, minutes=30):
        raise SystemExit(f"The first history-day session in these files ended {first_end:%a %d %b %H:%M}; importing now "
                         "would flag its marks as late changes (rule I1). Rebuild with tomorrow as the demo day, then load "
                         "after its history day ends:  python demo-pack/make_demo_pack.py YYYY-MM-DD")
    if datetime.now() < hist_end:
        raise SystemExit(f"The history day's sessions are still running until {hist_end:%a %d %b %H:%M}; load after that.")

    r = c.post(f"{base}/api/auth/login", json={"email": a.email or ADMINS[a.profile],
                                               "password": a.password or env("DEMO_PASSWORD", "demo1234")})
    if r.status_code != 200:
        raise SystemExit(f"Sign-in failed ({r.status_code}): {r.text[:300]}")
    session = r.json()
    print(f"Signed in to {session['tenant']['name']} ({session['tenant']['mode']}) as {session['user']['email']}")
    if (session["tenant"]["mode"] == "organization") != (a.profile == "company"):
        raise SystemExit("That account belongs to the other kind of institution; nothing was loaded.")
    auth = {"Authorization": f"Bearer {session['token']}"}

    def upload(path, name):
        with open(folder / name, "rb") as f:
            return show(c.post(f"{base}{path}", headers=auth, files={"file": (name, f, "text/csv")}))

    step(1, "People (roster)")
    upload("/api/setup/roster", "1_roster.csv")
    step(2, "Timetable")
    upload("/api/setup/timetable", "2_timetable.csv")

    step(3, "Gate scans, through the signed RFID webhook")
    scans = [{"card_id": s["card_id"], "gate_id": s["gate_id"], "direction": s["direction"], "ts": s["timestamp"]}
             for s in csv.DictReader(open(folder / "4_gate_scans.csv", encoding="utf-8"))]
    raw = json.dumps({"scans": scans}).encode()
    ts = str(int(time.time()))
    sig = "sha256=" + hmac.new(env("WEBHOOK_KEY_RFID", "rfid-test-key").encode(), f"{ts}.".encode() + raw,
                               hashlib.sha256).hexdigest()
    show(c.post(f"{base}/webhooks/rfid", content=raw,
                headers={"content-type": "application/json", "X-Timestamp": ts, "X-Signature": sig}))

    step(4, "Attendance export (as if from the ERP)")
    upload("/api/setup/events-csv", "3_attendance_export.csv")

    step(5, "Detection for the last two days (runs in the background, ~1 min)")
    show(c.post(f"{base}/api/setup/run-detection", params={"days": 2}, headers=auth))
    for _ in range(60):
        st = c.get(f"{base}/api/setup/status", headers=auth).json()
        if st.get("detect") not in ("running", "queued"):
            break
        time.sleep(3)
    print(f"   detection: {st.get('detect')}")
    print("\nDone. Open the Review queue; demo-pack/EXPECTED_FLAGS.md lists what should be there.")


if __name__ == "__main__":
    main()
