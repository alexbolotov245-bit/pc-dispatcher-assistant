"""Single owner of persistent state. Transactions serialize updates."""
import json, os, sqlite3
from contextlib import contextmanager
from urllib.request import Request, urlopen


class StorageConflict(RuntimeError):
    pass


def storage_rpc(name, payload):
    base = os.environ["SUPABASE_URL"].rstrip("/")
    key = os.environ["SUPABASE_ANON_KEY"]
    req = Request(base + "/rest/v1/rpc/" + name,
                  data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                  headers={"apikey": key, "Authorization": "Bearer " + key,
                           "Content-Type": "application/json"}, method="POST")
    with urlopen(req, timeout=12) as response:
        return json.load(response)


@contextmanager
def remote_transaction():
    secret = os.environ["DISPATCHER_STORAGE_SECRET"]
    snapshot = storage_rpc("dispatcher_read_v1", {"p_secret": secret})
    state = snapshot["data"]
    original = json.dumps(state, sort_keys=True, ensure_ascii=False)
    yield state
    if json.dumps(state, sort_keys=True, ensure_ascii=False) != original:
        if not storage_rpc("dispatcher_write_v1", {
            "p_secret": secret, "p_version": snapshot["version"], "p_data": state
        }):
            raise StorageConflict("Данные изменились. Повторите действие.")

@contextmanager
def transaction():
    if os.getenv("DISPATCHER_STORAGE_SECRET"):
        with remote_transaction() as state:
            yield state
        return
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

