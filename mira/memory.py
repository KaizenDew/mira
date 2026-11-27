from __future__ import annotations

from contextlib import contextmanager
import json
import sqlite3
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator

from mira import skills


# Sohbet geçmişinde tutulan en fazla mesaj; modele yalnızca son ~20'si gider, gerisi dosyayı şişiriyordu
MAX_MESSAGES = 2000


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
                    created_at TEXT NOT NULL,
                    triggers_json TEXT NOT NULL DEFAULT '[]'
                );
                CREATE TABLE IF NOT EXISTS work_profiles (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL UNIQUE,
                    apps_json TEXT NOT NULL DEFAULT '[]',
                    urls_json TEXT NOT NULL DEFAULT '[]',
                    description TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS clipboard_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    text TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                """
            )
            # Eski veritabanı: rutinlere tetikleyici sözler sütunu eklenir
            columns = {r["name"] for r in conn.execute("PRAGMA table_info(routines)")}
            if "triggers_json" not in columns:
                conn.execute("ALTER TABLE routines ADD COLUMN triggers_json TEXT NOT NULL DEFAULT '[]'")
            count = conn.execute("SELECT COUNT(*) FROM routines").fetchone()[0]
            if count == 0:
                now = self._now_iso()
                defaults = [
                    ("Günaydın", "Günaydın Mira, bugünkü özetimi ver: saat, hava durumu ve bekleyen hatırlatmalarım."),
                    ("Çalışma Modu", "Çalışma modunu başlat: VS Code'u aç, sesi %30 yap ve bekleyen hatırlatmalarımı söyle."),
                    ("Sistem Kontrolü", "Bilgisayarımın anlık CPU, RAM, disk, pil, tarih/saat ve ağ durumunu kontrol edip kısaca raporla."),
                ]
                conn.executemany(
                    "INSERT INTO routines (name, prompt, created_at) VALUES (?, ?, ?)",
                    [(n, p, now) for n, p in defaults],
                )
            p_count = conn.execute("SELECT COUNT(*) FROM work_profiles").fetchone()[0]
            if p_count == 0:
                now = self._now_iso()
                default_profiles = [
                    ("Kodlama", json.dumps(["vscode", "terminal", "chrome"]), json.dumps([]), "Yazılım geliştirme ortamı"),
                    ("Odak", json.dumps(["notepad", "spotify"]), json.dumps([]), "Sade ve odaklanmış çalışma"),
                    ("Günlük", json.dumps(["chrome", "whatsapp"]), json.dumps([]), "Günlük iletişim ve tarayıcı"),
                ]
                conn.executemany(
                    "INSERT INTO work_profiles (name, apps_json, urls_json, description, created_at) VALUES (?, ?, ?, ?, ?)",
                    [(n, a, u, d, now) for n, a, u, d in default_profiles],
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
            conn.execute(
                "DELETE FROM messages WHERE id <= (SELECT MAX(id) FROM messages) - ?",
                (MAX_MESSAGES,),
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

    # ---- Beceriler / Rutinler ----
    def _find_routine_name(self, name: str) -> str | None:
        """Büyük/küçük harf ve noktalama farkını yok sayarak kayıtlı adı bulur (SQLite lower() Türkçe bilmez)."""
        wanted = skills.normalize(name)
        return next((r["name"] for r in self.list_routines() if skills.normalize(r["name"]) == wanted), None)

    def save_routine(self, name: str, prompt: str, triggers: Any = None) -> dict[str, Any]:
        """triggers None ise var olan kaydın tetikleyicileri korunur."""
        now = self._now_iso()
        clean_name = self._find_routine_name(name) or name.strip()
        clean_prompt = prompt.strip()
        if not clean_name or not clean_prompt:
            raise ValueError("Beceri adı ve yapılacak adımlar gerekli.")
        if triggers is None:
            existing = next((r for r in self.list_routines() if r["name"] == clean_name), None)
            clean = existing["triggers"] if existing else []
        else:
            clean = skills.clean_triggers(triggers)
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO routines (name, prompt, triggers_json, created_at) VALUES (?, ?, ?, ?) "
                "ON CONFLICT(name) DO UPDATE SET prompt = excluded.prompt, triggers_json = excluded.triggers_json, "
                "created_at = excluded.created_at",
                (clean_name, clean_prompt, json.dumps(clean, ensure_ascii=False), now),
            )
        return {"name": clean_name, "prompt": clean_prompt, "triggers": clean, "created_at": now}

    def list_routines(self) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT id, name, prompt, triggers_json, created_at FROM routines ORDER BY id ASC"
            ).fetchall()
        return [
            {
                "id": r["id"],
                "name": r["name"],
                "prompt": r["prompt"],
                "triggers": json.loads(r["triggers_json"] or "[]"),
                "created_at": r["created_at"],
            }
            for r in rows
        ]

    def delete_routine(self, name: str) -> bool:
        """Adla ya da tetikleyici sözle siler."""
        wanted = skills.normalize(name)
        if not wanted:
            return False
        target = self._find_routine_name(name) or next(
            (r["name"] for r in self.list_routines() if wanted in {skills.normalize(t) for t in r["triggers"]}),
            None,
        )
        if target is None:
            return False
        with self._lock, self._connect() as conn:
            cur = conn.execute("DELETE FROM routines WHERE name = ?", (target,))
            return cur.rowcount > 0

    # ---- Çalışma Profilleri (Uygulama & URL Grupları) ----
    @staticmethod
    def _row_to_profile(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "name": row["name"],
            "apps": json.loads(row["apps_json"] or "[]"),
            "urls": json.loads(row["urls_json"] or "[]"),
            "description": row["description"] or "",
            "created_at": row["created_at"],
        }

    def save_profile(
        self,
        name: str,
        apps: list[str],
        urls: list[str] | None = None,
        description: str = "",
    ) -> dict[str, Any]:
        now = self._now_iso()
        clean_name = name.strip()
        clean_apps = [a.strip() for a in (apps or []) if str(a).strip()]
        clean_urls = [u.strip() for u in (urls or []) if str(u).strip()]
        clean_desc = (description or "").strip()
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO work_profiles (name, apps_json, urls_json, description, created_at) VALUES (?, ?, ?, ?, ?) "
                "ON CONFLICT(name) DO UPDATE SET apps_json = excluded.apps_json, urls_json = excluded.urls_json, "
                "description = excluded.description, created_at = excluded.created_at",
                (clean_name, json.dumps(clean_apps, ensure_ascii=False), json.dumps(clean_urls, ensure_ascii=False), clean_desc, now),
            )
            row = conn.execute(
                "SELECT id, name, apps_json, urls_json, description, created_at FROM work_profiles WHERE name = ?",
                (clean_name,),
            ).fetchone()
            return self._row_to_profile(row)

    def list_profiles(self) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT id, name, apps_json, urls_json, description, created_at FROM work_profiles ORDER BY id ASC"
            ).fetchall()
            return [self._row_to_profile(r) for r in rows]

    def get_profile(self, name: str) -> dict[str, Any] | None:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT id, name, apps_json, urls_json, description, created_at FROM work_profiles WHERE lower(name) = lower(?)",
                (name.strip(),),
            ).fetchone()
            return self._row_to_profile(row) if row else None

    def delete_profile(self, name: str) -> bool:
        with self._lock, self._connect() as conn:
            cur = conn.execute("DELETE FROM work_profiles WHERE lower(name) = lower(?)", (name.strip(),))
            return cur.rowcount > 0

    # ---- Pano Geçmişi ----
    def add_clipboard_entry(self, text: str) -> dict[str, Any] | None:
        clean = text.strip()
        if not clean:
            return None
        now = self._now_iso()
        with self._lock, self._connect() as conn:
            last = conn.execute("SELECT text FROM clipboard_history ORDER BY id DESC LIMIT 1").fetchone()
            if last and last["text"] == clean:
                return {"text": clean, "created_at": now}
            cur = conn.execute(
                "INSERT INTO clipboard_history (text, created_at) VALUES (?, ?)",
                (clean[:4000], now),
            )
            # Son 30 kaydı tut
            conn.execute(
                "DELETE FROM clipboard_history WHERE id NOT IN (SELECT id FROM clipboard_history ORDER BY id DESC LIMIT 30)"
            )
            return {"id": cur.lastrowid, "text": clean[:4000], "created_at": now}

    def list_clipboard_history(self, limit: int = 10) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT id, text, created_at FROM clipboard_history ORDER BY id DESC LIMIT ?",
                (max(1, min(30, int(limit))),),
            ).fetchall()
            return [dict(r) for r in rows]
