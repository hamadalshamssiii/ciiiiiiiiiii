# -*- coding: utf-8 -*-
"""
نظام الأحوال — طبقة قاعدة البيانات (SQLite)
يُنشئ المخطط تلقائيًا عند أول تشغيل.
"""
import os
import sqlite3

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "data", "ahwal.db")

SCHEMA = """
PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS users (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    username        TEXT NOT NULL UNIQUE COLLATE NOCASE,
    full_name       TEXT NOT NULL,
    password_hash   TEXT NOT NULL,
    role            TEXT NOT NULL DEFAULT 'officer',   -- admin | officer
    secret_pin_hash TEXT,                              -- رمز قسم المهام السرية (مشفّر)
    created_at      INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
    token       TEXT PRIMARY KEY,
    user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    secret_ok   INTEGER NOT NULL DEFAULT 0,            -- هل فُتح قفل القسم السري في هذه الجلسة
    created_at  INTEGER NOT NULL,
    expires_at  INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS status_logs (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    log_date        TEXT NOT NULL,                     -- YYYY-MM-DD
    log_time        TEXT NOT NULL,
    shift           TEXT NOT NULL,                     -- صباحية | مسائية | ليلية
    supervisor      TEXT,
    employee_count  INTEGER NOT NULL DEFAULT 0,
    reports_count   INTEGER NOT NULL DEFAULT 0,
    notes           TEXT,
    tasks_done      TEXT,                              -- المهام المنجزة خلال الوردية
    chief_notes     TEXT,
    recorded_by     INTEGER NOT NULL REFERENCES users(id),
    created_at      INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS incidents (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    title       TEXT NOT NULL,
    severity    TEXT NOT NULL DEFAULT 'low',           -- low | medium | critical
    location    TEXT,
    description TEXT,
    status      TEXT NOT NULL DEFAULT 'open',          -- open | resolved
    recorded_by INTEGER NOT NULL REFERENCES users(id),
    closed_by   INTEGER REFERENCES users(id),
    closed_at   INTEGER,
    created_at  INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS detainees (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL,
    time_in     TEXT,
    reason      TEXT,
    ward        TEXT,                                  -- العنبر / الجناح
    location    TEXT,
    notes       TEXT,
    status      TEXT NOT NULL DEFAULT 'pending',       -- pending | handed
    time_out    TEXT,
    handed_by   INTEGER REFERENCES users(id),
    recorded_by INTEGER NOT NULL REFERENCES users(id),
    created_at  INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS detainee_photos (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    detainee_id INTEGER NOT NULL REFERENCES detainees(id) ON DELETE CASCADE,
    filename    TEXT NOT NULL,
    created_at  INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS secret_tasks (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    title       TEXT NOT NULL,
    assignee    TEXT,
    priority    TEXT NOT NULL DEFAULT 'عادية',          -- عادية | عالية
    details     TEXT,
    status      TEXT NOT NULL DEFAULT 'open',           -- open | done
    recorded_by INTEGER NOT NULL REFERENCES users(id),
    created_at  INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_log (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    INTEGER REFERENCES users(id),
    action     TEXT NOT NULL,
    entity     TEXT NOT NULL,
    entity_id  INTEGER,
    created_at INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_status_date   ON status_logs(log_date);
CREATE INDEX IF NOT EXISTS idx_inc_status    ON incidents(status, severity);
CREATE INDEX IF NOT EXISTS idx_det_status    ON detainees(status);
CREATE INDEX IF NOT EXISTS idx_sessions_exp  ON sessions(expires_at);
"""


def get_connection() -> sqlite3.Connection:
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db() -> None:
    conn = get_connection()
    conn.executescript(SCHEMA)
    # ترحيل: إضافة عمود المهام المنجزة للقواعد القديمة
    cols = [r[1] for r in conn.execute("PRAGMA table_info(status_logs)")]
    if "tasks_done" not in cols:
        conn.execute("ALTER TABLE status_logs ADD COLUMN tasks_done TEXT")
    dcols = [r[1] for r in conn.execute("PRAGMA table_info(detainees)")]
    if "ward" not in dcols:
        conn.execute("ALTER TABLE detainees ADD COLUMN ward TEXT")
    conn.commit()
    conn.close()


if __name__ == "__main__":
    init_db()
    print("✓ تم إنشاء قاعدة البيانات في:", DB_PATH)
