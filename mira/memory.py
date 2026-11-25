from __future__ import annotations

from contextlib import contextmanager
import sqlite3
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator


class MemoryStore:
    """Taşınabilir tek-dosya SQLite hafıza deposu (notlar, hatırlatmalar, kişisel bilgiler, geçmiş)."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._init_db()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def _init_db(self) -> None:
        with self._lock, self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS notes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    content TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS reminders (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    text TEXT NOT NULL,
                    remind_at TEXT NOT NULL,
                    done INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS facts (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS routines (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL UNIQUE,
                    prompt TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                """
            )
            count = conn.execute("SELECT COUNT(*) FROM routines").fetchone()[0]
            if count == 0:
                now = self._now_iso()
                defaults = [
                    ("Günaydın", "Günaydın Mira, bugünkü özetimi ver: saat, hava durumu ve bekleyen hatırlatmalarım."),
                    ("Çalışma Modu", "Çalışma modunu başlat: VS Code'u aç, sesi %30 yap ve bekleyen hatırlatmalarımı söyle."),
                    ("Sistem Kontrolü", "Bilgisayarımın anlık CPU, RAM, disk ve pil durumunu kontrol edip kısaca raporla."),
                ]
                conn.executemany(
                    "INSERT INTO routines (name, prompt, created_at) VALUES (?, ?, ?)",
                    [(n, p, now) for n, p in defaults],
                )

    @staticmethod
    def _now_iso() -> str:
        return datetime.now().isoformat(timespec="seconds")

    # ---- Notlar ----
    def add_note(self, title: str, content: str) -> dict[str, Any]:
        now = self._now_iso()
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "INSERT INTO notes (title, content, created_at) VALUES (?, ?, ?)",
                (title.strip() or "Not", content.strip(), now),
            )
            return {"id": cur.lastrowid, "title": title.strip() or "Not", "content": content.strip(), "created_at": now}

    def list_notes(self, query: str | None = None, limit: int = 20) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            if query and query.strip():
                like = f"%{query.strip()}%"
                rows = conn.execute(
                    "SELECT id, title, content, created_at FROM notes WHERE title LIKE ? OR content LIKE ? ORDER BY id DESC LIMIT ?",
                    (like, like, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT id, title, content, created_at FROM notes ORDER BY id DESC LIMIT ?",
                    (limit,),
                ).fetchall()
            return [dict(r) for r in rows]

    def delete_note(self, note_id: int) -> bool:
        with self._lock, self._connect() as conn:
            cur = conn.execute("DELETE FROM notes WHERE id = ?", (note_id,))
            return cur.rowcount > 0

    # ---- Hatırlatmalar ----
    def add_reminder(self, text: str, remind_at_iso: str) -> dict[str, Any]:
        now = self._now_iso()
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "INSERT INTO reminders (text, remind_at, done, created_at) VALUES (?, ?, 0, ?)",
                (text.strip(), remind_at_iso, now),
            )
            return {"id": cur.lastrowid, "text": text.strip(), "remind_at": remind_at_iso, "done": False}

    def list_reminders(self, include_done: bool = False) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            if include_done:
                rows = conn.execute(
                    "SELECT id, text, remind_at, done, created_at FROM reminders ORDER BY remind_at ASC"
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT id, text, remind_at, done, created_at FROM reminders WHERE done = 0 ORDER BY remind_at ASC"
                ).fetchall()
            return [dict(r) for r in rows]

    def get_due_reminders(self, now_iso: str | None = None) -> list[dict[str, Any]]:
        now = now_iso or self._now_iso()
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT id, text, remind_at FROM reminders WHERE done = 0 AND remind_at <= ? ORDER BY remind_at ASC",
                (now,),
            ).fetchall()
            return [dict(r) for r in rows]

    def mark_reminder_done(self, reminder_id: int) -> None:
        with self._lock, self._connect() as conn:
            conn.execute("UPDATE reminders SET done = 1 WHERE id = ?", (reminder_id,))

    # ---- Kalıcı Kişisel Hafıza (Tercihler / Bilgiler) ----
    def save_fact(self, key: str, value: str) -> dict[str, str]:
        now = self._now_iso()
        k = key.strip().lower()
        v = value.strip()
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO facts (key, value, updated_at) VALUES (?, ?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
                (k, v, now),
            )
        return {"key": k, "value": v, "updated_at": now}

    def list_facts(self) -> list[dict[str, str]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute("SELECT key, value, updated_at FROM facts ORDER BY key ASC").fetchall()
            return [dict(r) for r in rows]

    # ---- Sohbet Geçmişi ----
    def add_message(self, role: str, content: str) -> None:
        if not content.strip():
            return
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO messages (role, content, created_at) VALUES (?, ?, ?)",
                (role, content.strip(), self._now_iso()),
            )

    def get_recent_messages(self, limit: int = 24) -> list[dict[str, str]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT role, content FROM messages ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return [{"role": r["role"], "content": r["content"]} for r in reversed(rows)]

    def clear_messages(self) -> None:
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM messages")

    # ---- Özel Rutinler / Makrolar ----
    def save_routine(self, name: str, prompt: str) -> dict[str, Any]:
        now = self._now_iso()
        clean_name = name.strip()
        clean_prompt = prompt.strip()
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO routines (name, prompt, created_at) VALUES (?, ?, ?) "
                "ON CONFLICT(name) DO UPDATE SET prompt = excluded.prompt, created_at = excluded.created_at",
                (clean_name, clean_prompt, now),
            )
        return {"name": clean_name, "prompt": clean_prompt, "created_at": now}

    def list_routines(self) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute("SELECT id, name, prompt, created_at FROM routines ORDER BY id ASC").fetchall()
            return [dict(r) for r in rows]

    def delete_routine(self, name: str) -> bool:
        with self._lock, self._connect() as conn:
            cur = conn.execute("DELETE FROM routines WHERE lower(name) = lower(?)", (name.strip(),))
            return cur.rowcount > 0
