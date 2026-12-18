import csv
import io

from backend.services import digest, monthly_report as mr
from backend.services.identity import norm_name


def month(**over):
    m = {"tenant": "Demo Institute", "department": None, "month": "2026-11", "month_label": "November 2026",
         "from": "2026-11-01", "to": "2026-11-30", "partial": False, "threshold": 75.0,
         "attendance": {"percent": 71.2, "attended": 712, "total": 1000, "late": 40, "late_pct": 5.6, "left_early": 3,
                        "weak_pct": 12.0, "excused": 5, "prev_percent": 74.0, "prev_label": "October", "delta": -2.8},
         "weeks": [{"week": "2026-11-02", "label": "Week of 02 Nov", "percent": 70.0, "sessions": 300}],
         "units_label": "Department", "units": [{"name": "IT", "percent": 68.0, "marks": 400}],
         "defaulters": [{"name": "A <script>", "id": "R1", "group": "IT-A", "department": "IT", "attended": 5,
                         "sessions": 10, "percent": 50.0, "late": 1}] * 20,
         "defaulter_count": 20, "people_counted": 100, "sessions": {"held": 90, "cancelled": 2},
         "cases": {"new": 12, "high": 3, "med": 4, "low": 5, "confirmed": 2, "dismissed": 1, "still_open": 9,
                   "open_now": {"high": 2, "med": 1, "low": 0}},
         "top_rules": [{"rule": "P3", "label": "Off campus network", "count": 7}], "leaves_approved": 4}
    m.update(over)
    m["highlights"] = mr.highlights(m)
    return m


def test_highlights_read_like_sentences():
    h = mr.highlights(month())
    assert h[0] == "Attendance fell 2.8 points to 71.2% compared with October."
    assert any("IT has the lowest" in x for x in h)
    assert any("20 of 100 students" in x for x in h)
    assert any("weak evidence" in x for x in h)


def test_email_html_escapes_and_truncates():
    html = mr.render_html(month(), "https://checkit.example")
    assert "<script>" not in html and "A &lt;script&gt;" in html
    assert "+ 5 more in the attached CSV" in html
    assert "https://checkit.example/dashboard" in html
    assert "Left class early" in html


def test_defaulters_csv():
    rows = list(csv.reader(io.StringIO(mr.defaulters_csv(month()).decode("utf-8-sig"))))
    assert rows[0][:3] == ["name", "roll_no", "class"] and len(rows) == 21


def test_month_helpers():
    assert mr.prev_month(2027, 1) == (2026, 12)
    assert mr.month_bounds(2028, 2)[1].day == 29


def test_digest_renders_alarms():
    d = {"tenant": "X", "day": "2026-12-17", "day_label": "Thursday 17 December", "attendance": 80.8, "marks": 900,
         "late": 4, "new_cases": {"high": 6, "med": 3, "low": 7}, "open_cases": {"high": 116, "med": 64, "low": 244},
         "oldest_high_days": 9, "top_rules": [{"label": "Off network", "count": 5}],
         "alarms": [{"message": "Rule fired 40 times", "likely_cause": "campus network list out of date"}]}
    html = digest.render_html(d, "https://x")
    assert "Rule fired 40 times" in html and "9 days" in html and "https://x/flags" in html
    assert "ALARM" in digest.render_text(d)


def test_name_normalisation_for_duplicates():
    assert norm_name("Dr. Riya  S. Patil") == norm_name("patil riya s")
    assert norm_name("Prof Amit Shah") == "amit shah"
    assert norm_name("Amit Shah") != norm_name("Amit Sharma")
