"""SQLite session store: versions of each report (for refinement history) and feedback."""
import json, sqlite3, time, uuid
from . import config


def _db():
    config.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(config.DB_PATH)
    c.execute("""CREATE TABLE IF NOT EXISTS versions(session_id TEXT, version INT, instruction TEXT, request TEXT,
                 profile TEXT, report TEXT, context TEXT, created REAL, PRIMARY KEY(session_id, version))""")
    c.execute("CREATE TABLE IF NOT EXISTS feedback(session_id TEXT, version INT, rating INT, comment TEXT, created REAL)")
    return c


def new_session():
    return uuid.uuid4().hex[:12]


def save_version(sid, version, instruction, request, profile, report, context):
    with _db() as c:
        c.execute("INSERT OR REPLACE INTO versions VALUES (?,?,?,?,?,?,?,?)",
                  (sid, version, instruction, request, json.dumps(profile), json.dumps(report), json.dumps(context), time.time()))


def get_versions(sid):
    with _db() as c:
        rows = c.execute("SELECT version,instruction,request,profile,report,context FROM versions WHERE session_id=? ORDER BY version", (sid,)).fetchall()
    return [{"version": r[0], "instruction": r[1], "request": r[2], "profile": json.loads(r[3]),
             "report": json.loads(r[4]), "context": json.loads(r[5])} for r in rows]


def save_feedback(sid, version, rating, comment):
    with _db() as c:
        c.execute("INSERT INTO feedback VALUES (?,?,?,?,?)", (sid, version, rating, comment[:500], time.time()))
