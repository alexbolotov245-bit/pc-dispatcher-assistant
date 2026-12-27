"""Single owner of persistent state. Transactions serialize updates."""
import json, os, sqlite3
from contextlib import contextmanager

@contextmanager
def transaction():
    url = os.getenv("DATABASE_URL")
    if url:
        import psycopg
        with psycopg.connect(url) as db:
            db.execute("SELECT pg_advisory_xact_lock(71492031)")
            db.execute("CREATE TABLE IF NOT EXISTS dispatcher_state (id INTEGER PRIMARY KEY, data TEXT NOT NULL)")
            row = db.execute("SELECT data FROM dispatcher_state WHERE id=1").fetchone()
            state = json.loads(row[0]) if row else {}
            yield state
            db.execute("INSERT INTO dispatcher_state VALUES (1,%s) ON CONFLICT(id) DO UPDATE SET data=EXCLUDED.data", (json.dumps(state, ensure_ascii=False),))
    else:
        if os.getenv("VERCEL"):
            raise RuntimeError("DATABASE_URL is required on Vercel")
        with sqlite3.connect(os.getenv("SQLITE_PATH", "dispatcher.db"), timeout=20) as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("CREATE TABLE IF NOT EXISTS dispatcher_state (id INTEGER PRIMARY KEY, data TEXT NOT NULL)")
            row = db.execute("SELECT data FROM dispatcher_state WHERE id=1").fetchone()
            state = json.loads(row[0]) if row else {}
            yield state
            db.execute("INSERT OR REPLACE INTO dispatcher_state VALUES (1,?)", (json.dumps(state, ensure_ascii=False),))

