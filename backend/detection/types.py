from dataclasses import dataclass, field

SEV_RANK = {"low": 1, "med": 2, "high": 3}

RULE_LABELS = {
    "P1": "Duplicate marking attempt",
    "P2": "One device marked several people",
    "P3": "Marked from outside campus network",
    "P4": "Low identity-verification confidence",
    "P5": "Marked outside session time",
    "Q1": "Invalid or replayed QR code",
    "Q2": "Late code use from off-campus (possible relay)",
    "DB1": "Marked from an unregistered device",
    "I1": "Attendance changed long after the session",
    "C1": "Present in class but no campus entry",
    "C2": "Impossible travel between class and gate",
    "C3": "Present in two overlapping sessions",
    "C4": "Check-in location far from campus",
    "C5": "Entered campus but attended nothing",
    "C6": "Left campus during the session",
    "T1": "Session marked present far above evidence",
    "O1": "Missing exit punch",
    "ML1": "Sudden change from personal baseline",
    "ML2": "Session statistically unusual (Isolation Forest)",
    "B1": "Possible buddy pattern",
}

REALTIME_RULES = {"P1", "P2", "P3", "P4", "P5", "Q1", "Q2", "DB1", "I1", "C3", "C4"}
CONTEXTUAL_RULES = {"C1", "C2", "C5", "C6", "T1", "O1"}
PATTERN_RULES = {"ML1", "ML2", "B1"}
SUPPORTING_RULES = {"P3"}  # only persisted when another signal exists for the same person-day


@dataclass
class FlagDraft:
    rule: str
    dedupe_key: str
    person_ids: list[str]
    reason: str
    confidence: float
    severity: str
    evidence: dict = field(default_factory=dict)
    event_ids: list[str] = field(default_factory=list)
    session_id: str | None = None
    day: str | None = None
    scope: str = "day"  # day | pattern
    period: str | None = None  # for pattern-scope cases
    assigned_role: str = "reviewer"
    anomaly_type: str = "point"


@dataclass
class SuppressionDraft:
    rule: str
    dedupe_key: str
    reason: str
    detail: str
    person_ids: list[str]
    day: str | None


class Collector:
    def __init__(self):
        self.flags: list[FlagDraft] = []
        self.suppressions: list[SuppressionDraft] = []

    def flag(self, **kw) -> FlagDraft:
        f = FlagDraft(**kw)
        self.flags.append(f)
        return f

    def suppress(self, **kw):
        self.suppressions.append(SuppressionDraft(**kw))
