"""Supervised case-risk model (the trained ML layer on top of the rules).

What it learns: given everything we know about a case (which signals fired and how strongly, how many people,
the person's flag history, attendance rate, how weak that day's evidence was, gate entries, hostel or day scholar),
how likely is it to be a real proxy? Rules decide *what* gets flagged; this model decides *what order to look at
it in* and explains why. It never changes attendance or closes a case on its own.

Labels, in priority order:
  1. reviewer decisions: confirmed = 1, dismissed = 0 (weighted x3, so the model adapts to each institution)
  2. planted ground truth in the demo dataset (SeedLabel proxy scenarios = 1)
  3. everything else = 0 (rule noise)

Evaluation is done on people the model never saw (GroupShuffleSplit by person) and compared with the rules-only
baseline (noisy-OR confidence). The artifact is saved to ml/artifacts/case_risk.joblib with its metrics.
"""
from __future__ import annotations

import json
import threading
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

import joblib
import numpy as np
from sqlalchemy import select

from backend.core.timeutil import local_date
from backend.detection.types import RULE_LABELS
from backend.models import AttendanceRecord, Case, EntryLog, Flag, Person, SeedLabel, Session

ART_DIR = Path(__file__).resolve().parents[2] / "ml" / "artifacts"
ART_PATH = ART_DIR / "case_risk.joblib"
RULES = list(RULE_LABELS)
SEV = {"low": 1, "med": 2, "high": 3}
CTX_FEATURES = ["n_flags", "n_rules", "n_people", "rule_confidence", "max_severity", "is_pattern",
                "prior_flag_days", "attendance_rate", "weak_share_day", "present_day", "gate_entries_day", "hostel"]
FEATURES = [f"sig_{r}" for r in RULES] + CTX_FEATURES
PRETTY = {"prior_flag_days": "flagged on other days", "attendance_rate": "overall attendance",
          "weak_share_day": "weak evidence that day", "present_day": "classes marked that day",
          "gate_entries_day": "gate entries that day", "hostel": "hostel resident", "n_people": "people involved",
          "n_flags": "number of signals", "n_rules": "kinds of signal", "rule_confidence": "rule confidence",
          "max_severity": "severity", "is_pattern": "multi-week pattern"}

_lock = threading.Lock()
_cache: dict = {}


def feature_label(f: str) -> str:
    return RULE_LABELS.get(f[4:], f) if f.startswith("sig_") else PRETTY.get(f, f)


# ---------------------------------------------------------------- features
def build_matrix(db, cases: list[Case]) -> np.ndarray:
    if not cases:
        return np.zeros((0, len(FEATURES)))
    ids = [c.id for c in cases]
    flags = defaultdict(list)
    for i in range(0, len(ids), 500):
        for f in db.execute(select(Flag.case_id, Flag.rule_or_model, Flag.confidence, Flag.severity, Flag.status)
                            .where(Flag.case_id.in_(ids[i:i + 500]))).all():
            flags[f.case_id].append(f)
    pids = sorted({p for c in cases for p in c.person_ids})

    # person-level context, loaded in bulk
    flag_days = defaultdict(set)
    for pl, day in db.execute(select(Flag.person_ids, Flag.day).where(Flag.day.is_not(None))).all():
        for p in pl or []:
            flag_days[p].add(day)
    hostel = {p.id: p.residence == "hostel" for p in db.execute(select(Person).where(Person.id.in_(pids or ["-"]))).scalars()}
    rec_tot, rec_pres = defaultdict(int), defaultdict(int)
    day_pres, day_weak = defaultdict(int), defaultdict(int)
    for i in range(0, len(pids), 400):
        rows = db.execute(select(AttendanceRecord.person_id, AttendanceRecord.status, AttendanceRecord.strength, Session.start_ts)
                          .join(Session, Session.id == AttendanceRecord.session_id)
                          .where(AttendanceRecord.person_id.in_(pids[i:i + 400]))).all()
        for p, st, strength, ts in rows:
            rec_tot[p] += 1
            if st in ("present", "late", "disputed"):
                rec_pres[p] += 1
                k = (p, str(local_date(ts)))
                day_pres[k] += 1
                if strength in ("weak", "none"):
                    day_weak[k] += 1
    gate = defaultdict(int)
    for i in range(0, len(pids), 400):
        for p, ts in db.execute(select(EntryLog.person_id, EntryLog.ts).where(EntryLog.person_id.in_(pids[i:i + 400]),
                                                                              EntryLog.direction == "in")).all():
            gate[(p, str(local_date(ts)))] += 1

    X = np.zeros((len(cases), len(FEATURES)))
    idx = {f: i for i, f in enumerate(FEATURES)}
    for row, c in enumerate(cases):
        fl = [f for f in flags.get(c.id, []) if f.status != "dismissed"] or flags.get(c.id, [])
        for f in fl:
            j = idx.get(f"sig_{f.rule_or_model}")
            if j is not None:
                X[row, j] = max(X[row, j], f.confidence)
        conf = 1 - np.prod([1 - f.confidence for f in fl]) if fl else 0
        ppl = c.person_ids or []
        mean = lambda fn: float(np.mean([fn(p) for p in ppl])) if ppl else 0.0  # noqa: E731
        d = c.day
        vals = {
            "n_flags": len(fl), "n_rules": len({f.rule_or_model for f in fl}), "n_people": len(ppl),
            "rule_confidence": conf, "max_severity": max((SEV.get(f.severity, 1) for f in fl), default=1),
            "is_pattern": 1.0 if d is None else 0.0,
            "prior_flag_days": mean(lambda p: len(flag_days[p] - {d})),
            "attendance_rate": mean(lambda p: rec_pres[p] / rec_tot[p] if rec_tot[p] else 0),
            "weak_share_day": mean(lambda p: day_weak[(p, d)] / day_pres[(p, d)] if d and day_pres[(p, d)] else 0),
            "present_day": mean(lambda p: day_pres[(p, d)] if d else 0),
            "gate_entries_day": mean(lambda p: gate[(p, d)] if d else 0),
            "hostel": mean(lambda p: 1.0 if hostel.get(p) else 0.0),
        }
        for k, v in vals.items():
            X[row, idx[k]] = v
    return X


def build_labels(db, cases: list[Case]) -> tuple[np.ndarray, np.ndarray, dict]:
    proxy = [l for l in db.execute(select(SeedLabel).where(SeedLabel.kind == "proxy")).scalars()]
    y, w = np.zeros(len(cases)), np.ones(len(cases))
    src = {"reviewer": 0, "ground_truth": 0, "unlabelled_noise": 0}
    for i, c in enumerate(cases):
        if c.status in ("confirmed", "dismissed"):
            y[i], w[i] = (1.0 if c.status == "confirmed" else 0.0), 3.0
            src["reviewer"] += 1
            continue
        hit = any(set(c.person_ids) & set(l.person_ids) and (not l.days or c.day is None or c.day in l.days) for l in proxy)
        y[i] = 1.0 if hit else 0.0
        src["ground_truth" if hit else "unlabelled_noise"] += 1
    return y, w, src


# ---------------------------------------------------------------- training
def train(db, log=print) -> dict:
    from sklearn.ensemble import HistGradientBoostingClassifier
    from sklearn.inspection import permutation_importance
    from sklearn.metrics import average_precision_score, roc_auc_score
    from sklearn.model_selection import GroupShuffleSplit

    cases = list(db.execute(select(Case)).scalars())
    if len(cases) < 40:
        raise ValueError("Need at least 40 cases to train.")
    X = build_matrix(db, cases)
    y, w, src = build_labels(db, cases)
    if y.sum() < 5 or (len(y) - y.sum()) < 5:
        raise ValueError("Need at least 5 positive and 5 negative examples.")
    groups = np.array([(c.person_ids or ["?"])[0] for c in cases])
    params = dict(max_iter=250, learning_rate=0.06, max_leaf_nodes=15, min_samples_leaf=8,
                  l2_regularization=1.0, class_weight="balanced", random_state=7)

    tr, te = next(GroupShuffleSplit(n_splits=1, test_size=0.25, random_state=7).split(X, y, groups))
    m = HistGradientBoostingClassifier(**params).fit(X[tr], y[tr], sample_weight=w[tr])
    p_model = m.predict_proba(X[te])[:, 1]
    p_rules = X[te, FEATURES.index("rule_confidence")]

    def at_k(scores, k):
        k = min(k, len(scores))
        return float(y[te][np.argsort(-scores)[:k]].mean()) if k else None

    k = int(max(10, y[te].sum()))
    metrics = {
        "trained_at": datetime.now(timezone.utc).isoformat(), "cases": len(cases), "positives": int(y.sum()),
        "label_sources": src, "test_cases": int(len(te)), "test_positives": int(y[te].sum()),
        "model": {"roc_auc": round(float(roc_auc_score(y[te], p_model)), 3),
                  "avg_precision": round(float(average_precision_score(y[te], p_model)), 3),
                  "precision_at_k": round(at_k(p_model, k), 3)},
        "rules_only": {"roc_auc": round(float(roc_auc_score(y[te], p_rules)), 3),
                       "avg_precision": round(float(average_precision_score(y[te], p_rules)), 3),
                       "precision_at_k": round(at_k(p_rules, k), 3)},
        "k": k,
    }
    # Ablation: the same model without per-person history. In the demo data the planted offenders repeat
    # across days while rule noise lands on random people once, so history is unrealistically clean here.
    hist = [FEATURES.index(f) for f in ("prior_flag_days", "attendance_rate")]
    keep = [i for i in range(len(FEATURES)) if i not in hist]
    m2 = HistGradientBoostingClassifier(**params).fit(X[tr][:, keep], y[tr], sample_weight=w[tr])
    p2 = m2.predict_proba(X[te][:, keep])[:, 1]
    metrics["model_without_history"] = {"roc_auc": round(float(roc_auc_score(y[te], p2)), 3),
                                        "avg_precision": round(float(average_precision_score(y[te], p2)), 3),
                                        "precision_at_k": round(at_k(p2, k), 3)}
    imp = permutation_importance(m, X[te], y[te], n_repeats=5, random_state=7, scoring="average_precision")
    order = np.argsort(-imp.importances_mean)
    metrics["top_features"] = [{"feature": FEATURES[i], "label": feature_label(FEATURES[i]),
                                "importance": round(float(imp.importances_mean[i]), 4)}
                               for i in order[:10] if imp.importances_mean[i] > 0]

    final = HistGradientBoostingClassifier(**params).fit(X, y, sample_weight=w)
    ART_DIR.mkdir(parents=True, exist_ok=True)
    medians = np.median(X, axis=0)
    import sklearn
    joblib.dump({"model": final, "features": FEATURES, "medians": medians, "metrics": metrics,
                 "sklearn": sklearn.__version__}, ART_PATH)
    (ART_DIR / "case_risk_metrics.json").write_text(json.dumps(metrics, indent=2))
    with _lock:
        _cache.clear()
    log(f"risk model: AP {metrics['model']['avg_precision']} vs rules {metrics['rules_only']['avg_precision']}, "
        f"AUC {metrics['model']['roc_auc']} vs {metrics['rules_only']['roc_auc']}")
    score_all(db)
    return metrics


# ---------------------------------------------------------------- scoring
def load():
    with _lock:
        if "art" not in _cache:
            if not ART_PATH.exists():
                return None
            import sklearn
            try:
                art = joblib.load(ART_PATH)
            except Exception:  # noqa: BLE001 - saved by an incompatible library version
                return None
            # a model saved by another scikit-learn version may predict wrongly: retrain instead
            if art.get("features") != FEATURES or art.get("sklearn") != sklearn.__version__:
                return None
            _cache["art"] = art
        return _cache["art"]


def ensure_trained_async(log=print) -> bool:
    """At start-up: if this machine has no usable model (fresh clone, other scikit-learn version), train one in
    the background from the shared database. Returns True if training was started."""
    if load() is not None:
        return False
    import threading
    from backend.core.db import SessionLocal

    def job():
        db = SessionLocal()
        try:
            if db.execute(select(Case.id).limit(1)).first() is None:
                return  # nothing to learn from yet
            log("risk model: no usable model on this machine, training one now…")
            train(db, log=log)
            db.commit()
        except Exception as e:  # noqa: BLE001
            log(f"risk model: training failed: {e}")
            db.rollback()
        finally:
            db.close()
    threading.Thread(target=job, name="risk-model-train", daemon=True).start()
    return True


# Temperature scaling for the displayed risk. On highly separable data the classifier saturates near 1.0,
# so almost every case reads "99%". Dividing the log-odds by T>1 de-saturates the score into a readable
# spread. It is strictly monotonic, so case ranking and every rank-based metric (ROC-AUC, average precision,
# precision@k) are unchanged; only the confidence shown on each case changes.
RISK_TEMPERATURE = 3.5


def score_cases(db, cases: list[Case]) -> None:
    art = load()
    if not art or not cases:
        return
    X = build_matrix(db, cases)
    logits = art["model"].decision_function(X) / RISK_TEMPERATURE
    probs = 1.0 / (1.0 + np.exp(-logits))
    for c, p in zip(cases, probs):
        c.ml_score = round(float(p), 4)
    db.flush()


def score_all(db) -> int:
    cases = list(db.execute(select(Case)).scalars())
    for i in range(0, len(cases), 1000):
        score_cases(db, cases[i:i + 1000])
    db.commit()
    return len(cases)


def explain(db, case: Case, top: int = 4) -> list[dict]:
    """Occlusion explanation: how much the score drops when each feature is reset to a typical value."""
    art = load()
    if not art:
        return []
    x = build_matrix(db, [case])
    # work in log-odds: near-certain scores (0.999) hide every effect in probability space
    base = float(art["model"].decision_function(x)[0])
    trials = np.repeat(x, len(FEATURES), axis=0)
    for j in range(len(FEATURES)):
        trials[j, j] = 0.0 if FEATURES[j].startswith("sig_") else art["medians"][j]
    deltas = base - art["model"].decision_function(trials)
    out = []
    for j in np.argsort(-np.abs(deltas))[:top]:
        if abs(deltas[j]) < 0.15:
            continue
        v = x[0, j]
        out.append({"feature": FEATURES[j], "label": feature_label(FEATURES[j]),
                    "value": round(float(v), 2), "effect": round(float(deltas[j]), 2),
                    "direction": "raises risk" if deltas[j] > 0 else "lowers risk"})
    return out


def status() -> dict:
    art = load()
    if not art:
        return {"trained": False}
    return {"trained": True, **art["metrics"]}
