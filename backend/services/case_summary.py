"""Plain-language case summary for reviewers.

Detection and scores are never decided here: rules and the risk model already did that. This only rewords the
computed evidence of one case into a short paragraph and a suggested next step. It uses an LLM (Groq) when a key
is configured, with three safeguards:
  * people are sent as "Student A", "Student B": no names, roll numbers or ids leave CheckIt;
  * the model gets only this case's computed facts and must answer in a fixed JSON shape;
  * an answer that quotes a number not in the facts is thrown away.
Without a key, or on any failure, the rule-based summary below is returned instead.
"""
import json
import logging
import re
import threading

import httpx

from backend.core.config import get_settings

log = logging.getLogger("checkit.summary")
_cache: dict[tuple, dict] = {}
_lock = threading.Lock()
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"


def _verify():
    # Use the operating system's certificate store: on PCs whose antivirus or network inspects HTTPS, Python's
    # bundled certificates are rejected while the browser and Windows trust the connection.
    try:
        import ssl

        import truststore
        return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    except Exception:  # noqa: BLE001
        return True

SYSTEM = (
    "You help a college attendance reviewer understand one flagged case. You are given only computed facts. "
    "Write for a busy HOD in plain English. Rules: use only the facts given; never invent times, counts, names or "
    "events; call people only by their labels (Student A, ...); say clearly that a flag is a reason to check, not "
    "proof of cheating; mention innocent explanations when the facts allow them (leave, device fault, network "
    "outage). Reply with JSON only: {\"summary\": \"2-4 sentences\", \"next_step\": \"1 sentence, a concrete check "
    "the reviewer can do\", \"caution\": \"1 sentence on what could make this a false alarm\"}."
)


def _pseudonymize(case: dict) -> tuple[dict, dict]:
    """Return facts with people replaced by labels, and label -> real name for putting names back."""
    people = case.get("people") or [{"id": p, "name": p, "external_id": None} for p in case.get("person_ids", [])]
    labels, swaps = {}, []
    for i, p in enumerate(people):
        lab = f"Student {chr(65 + i) if i < 26 else i + 1}"
        labels[lab] = p.get("name") or p["id"]
        for token in (p.get("name"), p.get("external_id"), p["id"]):
            if token:
                swaps.append((token, lab))
                if p.get("name") and token == p["name"] and " " in token:
                    swaps.append((token.split()[0], lab))  # reasons often use the first name only

    swaps.sort(key=lambda t: -len(t[0]))

    def clean(text):
        if not isinstance(text, str):
            return text
        for tok, lab in swaps:
            text = re.sub(rf"\b{re.escape(tok)}\b", lab, text)
        return text

    flags = []
    for f in case.get("flags", [])[:12]:
        flags.append({"check": f.get("rule_label") or f.get("rule"), "finding": clean(f.get("reason")),
                      "day": f.get("day"), "confidence": f.get("confidence"), "severity": f.get("severity"),
                      "status": f.get("status")})
    facts = {"case_title": clean(case.get("title")), "people": list(labels), "day": case.get("day"),
             "severity": case.get("severity"), "rule_confidence": case.get("confidence"),
             "model_risk_score": case.get("ml_score"), "status": case.get("status"), "flags": flags,
             "model_reasons": [{"factor": m.get("label"), "effect": m.get("direction")}
                               for m in case.get("ml_explanation") or []]}
    return facts, labels


def _numbers(s: str) -> set[str]:
    return {n.lstrip("0") or "0" for n in re.findall(r"\d+(?:\.\d+)?", s)}


def _grounded(answer: dict, facts: dict) -> bool:
    fact_text = json.dumps(facts)
    allowed = _numbers(fact_text) | {str(i) for i in range(0, 11)}
    allowed |= {str(round(float(n) * 100)) for n in re.findall(r"0\.\d+", fact_text)}  # 0.82 -> "82%"
    said = " ".join(str(answer.get(k, "")) for k in ("summary", "next_step", "caution"))
    return _numbers(said) <= allowed


def _restore(text: str, labels: dict) -> str:
    for lab, name in labels.items():
        text = text.replace(lab, f"{name}")
    return text


def rule_based(case: dict) -> dict:
    flags = case.get("flags", [])
    names = ", ".join(p["name"] for p in case.get("people", [])) or "this student"
    checks = sorted({f.get("rule_label") or f.get("rule") for f in flags})
    top = max(flags, key=lambda f: f.get("confidence") or 0, default=None)
    summary = (f"{len(flags)} check{'s' if len(flags) != 1 else ''} flagged {names}"
               f"{' (' + '; '.join(checks[:3]) + ')' if checks else ''}. ")
    if top and top.get("reason"):
        summary += f"Strongest signal: {top['reason']}"
    return {"summary": summary.strip(), "next_step": "Open the strongest flag's evidence and compare it with the "
            "gate log and the teacher's own record for that class.",
            "caution": "A flag is a reason to check, not proof: leave, a phone or gate fault, or a network outage "
                       "can look the same.", "source": "rules"}


def summarize(case: dict) -> dict:
    s = get_settings()
    key = (case["id"], case.get("updated_at"), case.get("status"))
    with _lock:
        if key in _cache:
            return _cache[key]
    if not s.groq_api_key:
        return rule_based(case)
    facts, labels = _pseudonymize(case)
    try:
        r = httpx.post(GROQ_URL, timeout=25, verify=_verify(), headers={"Authorization": f"Bearer {s.groq_api_key}"}, json={
            "model": s.groq_model, "temperature": 0.2, "response_format": {"type": "json_object"},
            "messages": [{"role": "system", "content": SYSTEM},
                         {"role": "user", "content": "Facts:\n" + json.dumps(facts, ensure_ascii=False)}]})
        r.raise_for_status()
        answer = json.loads(r.json()["choices"][0]["message"]["content"])
        if not all(isinstance(answer.get(k), str) and answer[k].strip() for k in ("summary", "next_step")):
            raise ValueError("incomplete answer")
        if not _grounded(answer, facts):
            log.warning("case summary for %s quoted numbers not in the evidence; using rule-based text", case["id"])
            return {**rule_based(case), "note": "The AI wording was discarded because it didn't match the evidence."}
        out = {k: _restore(answer.get(k, "").strip(), labels) for k in ("summary", "next_step", "caution")}
        out["source"] = "ai"
        out["model"] = s.groq_model
    except Exception as e:  # noqa: BLE001 - any failure falls back to the rule-based text
        log.warning("case summary via Groq failed for %s: %s", case["id"], e)
        return rule_based(case)
    with _lock:
        if len(_cache) > 500:
            _cache.clear()
        _cache[key] = out
    return out
