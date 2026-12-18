"""Send a signed RFID gate scan to the webhook, as a real gate controller would.
Usage: python tools/send_rfid.py CARD-ID [gate_main|gate_north|gate_sports] [in|out]"""
import hashlib, hmac, json, sys, time
from datetime import datetime, timezone
import httpx
card = sys.argv[1]
gate = sys.argv[2] if len(sys.argv) > 2 else "gate_main"
direction = sys.argv[3] if len(sys.argv) > 3 else "in"
key = "rfid-test-key"  # WEBHOOK_KEY_RFID test value from .env.example
body = json.dumps({"card_id": card, "gate_id": gate, "direction": direction,
                   "ts": datetime.now(timezone.utc).isoformat()}).encode()
ts = str(int(time.time()))
sig = "sha256=" + hmac.new(key.encode(), f"{ts}.".encode() + body, hashlib.sha256).hexdigest()
r = httpx.post("http://127.0.0.1:8000/webhooks/rfid", content=body,
               headers={"content-type": "application/json", "X-Timestamp": ts, "X-Signature": sig})
print(r.status_code, r.text)
