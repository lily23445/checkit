from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = ""  # PostgreSQL (Supabase) connection string, set in .env
    # keep small for hosted poolers (Supabase free tier allows ~15 session-mode clients)
    db_pool_size: int = 5
    db_max_overflow: int = 5
    redis_url: str = "redis://localhost:6380/0"
    secret_key: str = "change-me-demo-secret-key-at-least-32-chars"
    processing_mode: str = "inline"  # inline | celery
    demo_mode: bool = True
    demo_password: str = "demo1234"
    webhook_key_rfid: str = "rfid-test-key"
    webhook_key_biometric: str = "biometric-test-key"
    webhook_key_face: str = "face-test-key"
    tenant_timezone: str = "Asia/Kolkata"
    access_token_minutes: int = 60 * 12
    # Outgoing email for the monthly wrap-up and daily digest (empty host = email off)
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""
    smtp_starttls: bool = True
    # Or hand mail to an n8n workflow (n8n/checkit-email-sender.json) that sends it, e.g. through Brevo.
    # When set, this is used instead of SMTP_HOST. SMTP_FROM is still the sender address.
    mail_webhook_url: str = ""
    mail_webhook_secret: str = ""
    # Optional LLM wording of case summaries (Groq). Empty = rule-based summary only.
    groq_api_key: str = ""
    groq_model: str = "openai/gpt-oss-120b"
    run_scheduler: bool = True  # sends scheduled mails; one instance is enough (a DB lock prevents doubles)


@lru_cache
def get_settings() -> Settings:
    return Settings()


# Default tenant configuration. Every value is editable from /setup.
DEFAULT_TENANT_CONFIG: dict = {
    "campus": {"lat": 19.0436, "lng": 72.8634, "radius_m": 600},
    "campus_cidrs": ["10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "127.0.0.0/8"],
    "public_base_url": "",
    "grace_minutes": 10,
    # Web (portal) check-in for in-person classes: open only in the last N minutes of the class (0 = off),
    # and only from a phone whose location is inside the campus area. Remote classes are exempt.
    "portal_window_minutes": 10,
    "portal_require_location": True,
    # Fingerprint / face (passkey) at check-in: off | if_registered (once a student registers, every check-in
    # needs it) | required (students must register before they can check in)
    "passkey_mode": "if_registered",
    "early_minutes": 15,
    "early_leave_minutes": 10,  # a gate exit more than this before class ends (no re-entry) = left early
    # Defaulter line and term end, used by the student attendance planner and the monthly wrap-up
    "min_attendance_percent": 75,
    "term_end_date": "",  # YYYY-MM-DD; empty = end of next month
    # Organization mode only: shift policy behind timesheets, late marks, half days, overtime and loss of pay
    "workforce": {
        "shift_start": "08:30", "shift_end": "15:30",
        "grace_minutes": 10,           # punch-in later than start + grace = late mark
        "early_leave_minutes": 15,     # punch-out earlier than end - this = early leave
        "full_day_hours": 6.5,         # at least this on site = full day
        "half_day_hours": 3.5,         # at least this (but under a full day) = half day; less = absent
        "overtime_after_hours": 8.0,   # hours beyond this are overtime
        "late_marks_per_half_day": 3,  # every N late marks in a month cost half a day of pay
        "weekly_off": [5, 6],          # Mon=0 ... Sun=6
        "habitual_late_alert": 4,      # late marks in the month that raise an HR alert
        "overtime_alert_hours": 20,    # monthly overtime that raises an HR alert
        "missing_punch_alert": 3,      # in-without-out days that raise a regularization alert
    },
    # Emails. recipients: [{"name", "email", "department" (empty = whole institution)}]
    "monthly_report": {"auto": False, "recipients": []},  # auto = send last month's on the 1st
    "daily_digest": {"auto": False, "recipients": [], "hour": 8},
    "qr_rotation_s": 20,
    "clock_tolerance_s": 90,
    "free_rebinds_per_30d": 1,
    "walking_speed_m_per_min": 80,
    "rules": {
        # id: {enabled, params}
        "P1": {"enabled": True},
        "P2": {"enabled": True, "burst_window_s": 120, "burst_persons": 3},
        "P3": {"enabled": True},
        "P4": {"enabled": True, "min_confidence": 0.80},
        "P5": {"enabled": True},
        "Q1": {"enabled": True, "min_expired_attempts": 2},
        "Q2": {"enabled": True, "late_code_age_s": 25},
        "DB1": {"enabled": True},
        "I1": {"enabled": True, "late_hours": 24},
        "C1": {"enabled": True},
        "C2": {"enabled": True, "window_min": 10},
        "C3": {"enabled": True, "overlap_min": 5},
        "C4": {"enabled": True, "extra_m": 300, "max_accuracy_m": 500},
        "C5": {"enabled": True, "min_sessions": 3},
        "C6": {"enabled": True},
        "T1": {"enabled": True, "min_persons": 5, "min_share": 0.15},
        "O1": {"enabled": True, "hours": 14},
        "ML1": {"enabled": True},
        "B1": {"enabled": True, "min_support": 4, "min_lift": 3.0},
    },
}
