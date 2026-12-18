"""End-to-end check of the live QR flow and live proxy detection through the HTTP API."""
import sys, time, httpx
B = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:5173"
c = httpx.Client(base_url=B, timeout=60)
def login(uid): return {"Authorization": "Bearer " + c.post("/api/auth/demo-login", json={"user_id": uid}).json()["token"]}
staff = c.get("/api/auth/demo-users").json()["staff"]
teacher = next(u for u in staff if u["role"] == "capturer" and u["department"] == "CS")
rev = next(u for u in staff if u["role"] == "reviewer" and u["department"] == "CS")
T = login(teacher["id"])
cat = c.get("/api/catalog", headers=T).json()
course = next(x for x in cat["courses"] if x["group_id"] == "CS-SE-A")
ses = c.post("/api/sessions/adhoc", headers=T, json={"course_id": course["id"], "room_id": cat["rooms"][0]["id"]}).json()
c.post(f"/api/capture/qr/{ses['id']}/start", headers=T).raise_for_status()
code = c.get(f"/api/capture/qr/{ses['id']}/code", headers=T).json()["code"]
studs = c.get("/api/auth/demo-users?q=2024CSA").json()["subjects"][:3]
s1, s2, s3 = (login(s["id"]) for s in studs)
r = c.post("/api/capture/qr/scan", headers=s1, json={"code": code, "device_fp": "web-phoneA"}).json(); print("student1 own phone:", r["status"])
r = c.post("/api/capture/qr/scan", headers=s2, json={"code": code, "device_fp": "web-phoneA"}).json(); print("student2 on student1's phone:", r["status"])
sid, w, sig = code.rsplit(".", 2)
r = c.post("/api/capture/qr/scan", headers=s3, json={"code": f"{sid}.{w}.{'0'*16}", "device_fp": "web-phoneC"}).json(); print("forged code:", r["status"])
r = c.post("/api/capture/qr/scan", headers=s3, json={"code": f"{sid}.{int(w)-5}.{sig}", "device_fp": "web-phoneC"}).json(); print("old code replay:", r["status"])
r = c.post("/api/capture/qr/scan", headers=s3, json={"code": code, "device_fp": "web-phoneC", "geo": {"lat": 19.2, "lng": 73.1, "accuracy": 20}}).json(); print("student3 from 25km:", r["status"])
st = c.get(f"/api/capture/qr/{ses['id']}/code", headers=T).json(); print("projector counter:", st["marked"], "/", st["enrolled"], "rejected", st["rejected"])
R = login(rev["id"])
cases = c.get("/api/cases?status=open&limit=500", headers=R).json()["items"]
names = {s["name"] for s in studs}
mine = [x for x in cases if any(p["name"] in names for p in x["people"]) and x["day"] == time.strftime("%Y-%m-%d")]
for x in mine: print("LIVE CASE:", x["severity"], x["rules"], "|", x["headline"][:150])
if mine:
    f = c.get(f"/api/cases/{mine[0]['id']}", headers=R).json()["flags"][0]
    print("confirm:", c.post(f"/api/flags/{f['id']}/confirm", headers=R, json={"note": "seen live", "version": f["version"]}).json()["status"])
    print("stale version ->", c.post(f"/api/flags/{f['id']}/dismiss", headers=R, json={"reason_code": "other", "version": f["version"]}).status_code)
print("audit:", c.get("/api/audit/verify", headers=R).json())
print("subject sees other person's data ->", c.get(f"/api/people/{studs[1]['person_id']}/attendance", headers=s1).status_code)
c.post(f"/api/capture/qr/{ses['id']}/stop", headers=T)
