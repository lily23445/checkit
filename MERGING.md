# Merging safely (4 people, one Supabase database)

1. `git pull` before you start, and again before you push.
2. Run `.\scripts\check.ps1`. It must end with **All checks passed**. GitHub runs the same checks on every push and pull request.
3. Never run the seed against the shared database. It erases everything, which is why it refuses without `--yes`.
4. Schema changes: add new columns to the models only. `init_db` adds missing columns on start-up. Never rename or drop a column someone else's code still reads.
5. A new feature needs a test in `tests/` for its pure logic (no database). See `tests/test_planner.py`.
6. Config defaults go in `DEFAULT_TENANT_CONFIG` (`backend/core/config.py`), so older databases pick them up.
7. Secrets stay in `.env`, which is never committed: the database URL, `SECRET_KEY` and `SMTP_*`.
