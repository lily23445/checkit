"""Copy the local SQLite demo database into PostgreSQL (e.g. Supabase) without re-running detection.

Usage (from the repo root, with DATABASE_URL in .env pointing at Postgres):
    .\\.venv\\Scripts\\python -m scripts.sqlite_to_pg            # copy ./checkit.db, replacing target data
    .\\.venv\\Scripts\\python -m scripts.sqlite_to_pg --check    # only test the connection

The target schema is created from the models; existing rows in the target are deleted first.
"""
import sys
import time

from sqlalchemy import create_engine, func, select, text

from backend.core.db import Base, engine as target, init_db

SOURCE_URL = "sqlite:///./checkit.db"
CHUNK = 2000


def main(check_only: bool = False):
    if target.dialect.name != "postgresql":
        sys.exit(f"DATABASE_URL points at {target.dialect.name}, not PostgreSQL. Set it in .env first.")
    with target.connect() as c:
        print("connected:", c.execute(text("select version()")).scalar().split(",")[0])
    if check_only:
        return

    t0 = time.time()
    init_db()  # create tables on the target
    tables = Base.metadata.sorted_tables
    source = create_engine(SOURCE_URL)

    with target.begin() as tc:
        names = ", ".join(t.name for t in tables)
        tc.execute(text(f"TRUNCATE {names} RESTART IDENTITY CASCADE"))

    with source.connect() as sc:
        for t in tables:
            total = sc.execute(select(func.count()).select_from(t)).scalar()
            done = 0
            result = sc.execution_options(stream_results=True).execute(select(t))
            while True:
                rows = result.fetchmany(CHUNK)
                if not rows:
                    break
                with target.begin() as tc:
                    tc.execute(t.insert(), [dict(r._mapping) for r in rows])
                done += len(rows)
            print(f"  {t.name:<20} {done:>7}/{total} rows  ({time.time() - t0:.0f}s)")

    # integer primary keys: move each sequence past the copied ids
    with target.begin() as tc:
        for t in tables:
            pk = list(t.primary_key.columns)
            if len(pk) == 1 and pk[0].autoincrement is True:
                tc.execute(text(f"SELECT setval(pg_get_serial_sequence('{t.name}', '{pk[0].name}'), "
                                f"COALESCE((SELECT MAX({pk[0].name}) FROM {t.name}), 0) + 1, false)"))
    print(f"copy complete in {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main(check_only="--check" in sys.argv)
