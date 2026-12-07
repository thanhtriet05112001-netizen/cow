"""Lưu trữ: tài khoản, nhật ký sự kiện từng tài khoản, trạng thái phiên. SQLite (local) hoặc Postgres (DATABASE_URL)."""
import hashlib, hmac, json, os, secrets
from datetime import datetime, timezone

import streamlit as st
from sqlalchemy import create_engine, text


def _cfg(k, d=""):
    try:
        return st.secrets[k]
    except Exception:
        return os.environ.get(k, d)


@st.cache_resource
def engine():
    url = _cfg("DATABASE_URL", "sqlite:///data/app.db")
        kw = {"pool_pre_ping": True}
    if url.startswith(("postgres://", "postgresql://")):
        url = "postgresql+psycopg://" + url.split("://", 1)[1]
    if url.startswith("postgresql+psycopg://"):
        kw["connect_args"] = {"prepare_threshold": None}
    if url.startswith("sqlite:///"):
        os.makedirs("data", exist_ok=True)
    e = create_engine(url, **kw)
    with e.begin() as c:
        c.execute(text("CREATE TABLE IF NOT EXISTS users(username TEXT PRIMARY KEY, salt TEXT, pw TEXT, created TEXT)"))
        c.execute(text("CREATE TABLE IF NOT EXISTS events(ts TEXT, username TEXT, session TEXT, event TEXT, payload TEXT)"))
        c.execute(text("CREATE TABLE IF NOT EXISTS state(username TEXT PRIMARY KEY, data TEXT, updated TEXT)"))
    return e


now = lambda: datetime.now(timezone.utc).isoformat()
_h = lambda pw, salt: hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(salt), 200_000).hex()


def create_user(u, pw):
    salt = secrets.token_hex(16)
    with engine().begin() as c:
        if c.execute(text("SELECT 1 FROM users WHERE username=:u"), {"u": u}).first():
            return False
        c.execute(text("INSERT INTO users VALUES(:u,:s,:p,:t)"), {"u": u, "s": salt, "p": _h(pw, salt), "t": now()})
    return True


def set_password(u, pw):
    salt = secrets.token_hex(16)
    with engine().begin() as c:
        c.execute(text("UPDATE users SET salt=:s, pw=:p WHERE username=:u"), {"u": u, "s": salt, "p": _h(pw, salt)})


def check_user(u, pw):
    with engine().begin() as c:
        row = c.execute(text("SELECT salt, pw FROM users WHERE username=:u"), {"u": u}).first()
    return bool(row) and hmac.compare_digest(row[1], _h(pw, row[0]))


def list_users():
    with engine().begin() as c:
        return [r[0] for r in c.execute(text("SELECT username FROM users ORDER BY username"))]


def add_event(u, session, event, payload):
    with engine().begin() as c:
        c.execute(text("INSERT INTO events VALUES(:t,:u,:s,:e,:p)"),
                  {"t": now(), "u": u, "s": session, "e": event, "p": json.dumps(payload, ensure_ascii=False, default=str)})


def events(u=None):
    q, args = "SELECT ts, username, session, event, payload FROM events", {}
    if u:
        q, args = q + " WHERE username=:u", {"u": u}
    with engine().begin() as c:
        rows = c.execute(text(q + " ORDER BY ts"), args).fetchall()
    return [{"ts": r[0], "username": r[1], "session": r[2], "event": r[3], "payload": json.loads(r[4] or "{}")} for r in rows]


def load_state(u):
    with engine().begin() as c:
        row = c.execute(text("SELECT data FROM state WHERE username=:u"), {"u": u}).first()
    return json.loads(row[0]) if row else {}


def save_state(u, data_json):
    with engine().begin() as c:
        c.execute(text("INSERT INTO state(username,data,updated) VALUES(:u,:d,:t) ON CONFLICT(username) DO UPDATE SET data=excluded.data, updated=excluded.updated"),
                  {"u": u, "d": data_json, "t": now()})


def all_states():
    with engine().begin() as c:
        return {r[0]: json.loads(r[1]) for r in c.execute(text("SELECT username, data FROM state"))}
