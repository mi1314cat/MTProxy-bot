"""TPM metadata database (SQLite)."""

import sqlite3
import os
import json
from datetime import datetime


class TPMDatabase:
    """SQLite metadata store for TPM (user notes, bindings, audit, settings)."""

    def __init__(self, db_path="/var/lib/tpm/tpm.db"):
        self.db_path = db_path
        os.makedirs(os.path.dirname(db_path), exist_ok=True)
        self.conn = sqlite3.connect(db_path)
        self.conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self):
        c = self.conn.cursor()
        c.executescript("""
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS user_meta (
                username TEXT PRIMARY KEY,
                telegram_id INTEGER,
                notes TEXT,
                created_by TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS audit_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT NOT NULL,
                action TEXT NOT NULL,
                target TEXT,
                details TEXT,
                operator TEXT
            );
            CREATE TABLE IF NOT EXISTS bot_state (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
        """)
        self.conn.commit()

    def close(self):
        self.conn.close()

    # --- Settings ---

    def get_setting(self, key, default=None):
        c = self.conn.cursor()
        c.execute("SELECT value FROM settings WHERE key=?", (key,))
        row = c.fetchone()
        if row:
            return row["value"]
        return default

    def set_setting(self, key, value):
        now = datetime.utcnow().isoformat()
        c = self.conn.cursor()
        c.execute(
            "INSERT INTO settings (key, value, updated_at) VALUES (?,?,?) "
            "ON CONFLICT(key) DO UPDATE SET value=?, updated_at=?",
            (key, str(value), now, str(value), now),
        )
        self.conn.commit()

    def get_int_setting(self, key, default=0):
        v = self.get_setting(key)
        if v is None:
            return default
        try:
            return int(v)
        except ValueError:
            return default

    # --- User metadata ---

    def get_user_meta(self, username):
        c = self.conn.cursor()
        c.execute("SELECT * FROM user_meta WHERE username=?", (username,))
        row = c.fetchone()
        if row:
            return dict(row)
        return None

    def set_user_meta(self, username, telegram_id=None, notes=None, created_by=None):
        now = datetime.utcnow().isoformat()
        c = self.conn.cursor()
        existing = self.get_user_meta(username)
        if existing:
            fields = []
            vals = []
            if telegram_id is not None:
                fields.append("telegram_id=?")
                vals.append(telegram_id)
            if notes is not None:
                fields.append("notes=?")
                vals.append(notes)
            if created_by is not None:
                fields.append("created_by=?")
                vals.append(created_by)
            fields.append("updated_at=?")
            vals.append(now)
            vals.append(username)
            c.execute(f"UPDATE user_meta SET {', '.join(fields)} WHERE username=?", vals)
        else:
            c.execute(
                "INSERT INTO user_meta (username, telegram_id, notes, created_by, created_at, updated_at) "
                "VALUES (?,?,?,?,?,?)",
                (username, telegram_id, notes, created_by, now, now),
            )
        self.conn.commit()

    def delete_user_meta(self, username):
        c = self.conn.cursor()
        c.execute("DELETE FROM user_meta WHERE username=?", (username,))
        self.conn.commit()

    # --- Audit log ---

    def add_audit(self, action, target=None, details=None, operator="admin"):
        now = datetime.utcnow().isoformat()
        c = self.conn.cursor()
        c.execute(
            "INSERT INTO audit_log (timestamp, action, target, details, operator) VALUES (?,?,?,?,?)",
            (now, action, target, details, operator),
        )
        self.conn.commit()

    def get_audit_log(self, limit=50):
        c = self.conn.cursor()
        c.execute("SELECT * FROM audit_log ORDER BY id DESC LIMIT ?", (limit,))
        return [dict(r) for r in c.fetchall()]

    # --- Bot state ---

    def get_bot_state(self, key, default=None):
        c = self.conn.cursor()
        c.execute("SELECT value FROM bot_state WHERE key=?", (key,))
        row = c.fetchone()
        if row:
            return row["value"]
        return default

    def set_bot_state(self, key, value):
        now = datetime.utcnow().isoformat()
        c = self.conn.cursor()
        c.execute(
            "INSERT INTO bot_state (key, value, updated_at) VALUES (?,?,?) "
            "ON CONFLICT(key) DO UPDATE SET value=?, updated_at=?",
            (key, str(value), now, str(value), now),
        )
        self.conn.commit()
