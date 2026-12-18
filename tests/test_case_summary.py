import json

from backend.services import case_summary as S

CASE = {"id": "case_1", "title": "Riya Shah & Aman Joshi · One device marked several people", "day": "2026-12-17",
        "severity": "high", "confidence": 0.82, "ml_score": 0.97, "status": "open", "updated_at": "x",
        "person_ids": ["per_1", "per_2"],
        "people": [{"id": "per_1", "name": "Riya Shah", "external_id": "2023CS001"},
                   {"id": "per_2", "name": "Aman Joshi", "external_id": "2023CS002"}],
        "flags": [{"rule_label": "One device marked several people", "confidence": 0.82, "severity": "high",
                   "day": "2026-12-17", "status": "open",
                   "reason": "One phone (registered to Riya) marked 2 people within 23 s: Riya Shah, Aman Joshi "
                             "(2023CS002, per_2)."}]}


def test_no_names_or_ids_are_sent():
    facts, labels = S._pseudonymize(CASE)
    blob = json.dumps(facts)
    for leak in ("Riya", "Shah", "Aman", "Joshi", "2023CS001", "2023CS002", "per_1", "per_2"):
        assert leak not in blob, leak
    assert "Student A" in blob and "Student B" in blob
    assert labels == {"Student A": "Riya Shah", "Student B": "Aman Joshi"}


def test_invented_numbers_are_rejected():
    facts, _ = S._pseudonymize(CASE)
    ok = {"summary": "Student A's phone marked 2 people within 23 s, 82% confidence.", "next_step": "Check the gate."}
    made_up = {"summary": "Student A's phone marked 7 people within 45 s.", "next_step": "Check the gate."}
    assert S._grounded(ok, facts)
    assert not S._grounded(made_up, facts)


def test_falls_back_to_rules_without_a_key(monkeypatch):
    monkeypatch.setattr(S, "get_settings", lambda: type("X", (), {"groq_api_key": "", "groq_model": "m"})())
    out = S.summarize(CASE)
    assert out["source"] == "rules" and "Riya Shah" in out["summary"] and out["next_step"]


def test_falls_back_when_the_service_fails(monkeypatch):
    monkeypatch.setattr(S, "get_settings", lambda: type("X", (), {"groq_api_key": "k", "groq_model": "m"})())
    def boom(*a, **k):
        raise OSError("network down")
    monkeypatch.setattr(S.httpx, "post", boom)
    assert S.summarize({**CASE, "id": "case_2"})["source"] == "rules"
