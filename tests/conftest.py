"""Unit tests run without a database: modules only build the engine object, they never connect.
A placeholder URL is used when DATABASE_URL isn't set (CI)."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("DATABASE_URL", "postgresql+psycopg://test:test@localhost:1/test")
os.environ.setdefault("RUN_SCHEDULER", "false")
