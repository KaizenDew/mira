from __future__ import annotations

import json
import re
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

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
                CREATE TABLE IF NOT EXISTS conversation_summaries (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    first_message_id INTEGER NOT NULL,
                    last_message_id INTEGER NOT NULL,
                    started_at TEXT NOT NULL,
                    ended_at TEXT NOT NULL,
                    summary TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS tool_stats (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    ok INTEGER NOT NULL,
                    duration_ms INTEGER NOT NULL,
                    error TEXT NOT NULL DEFAULT '',
                    at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_tool_stats_at ON tool_stats(at);
                CREATE TABLE IF NOT EXISTS model_stats (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    model TEXT NOT NULL,
                    ok INTEGER NOT NULL,
                    first_token_ms INTEGER,
                    duration_ms INTEGER NOT NULL,
                    at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_model_stats_at ON model_stats(at);
                CREATE TABLE IF NOT EXISTS memories (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    text TEXT NOT NULL,
                    category TEXT NOT NULL DEFAULT 'diğer',
                    importance INTEGER NOT NULL DEFAULT 3,
                    source TEXT NOT NULL DEFAULT 'user',
                    pinned INTEGER NOT NULL DEFAULT 0,
                    uses INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    last_used_at TEXT
                );
                CREATE TABLE IF NOT EXISTS meta (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS notified (
                    key TEXT PRIMARY KEY,
                    at TEXT NOT NULL
                );
                """
            )
            self._fts = self._init_fts(conn)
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
    def _init_fts(conn: sqlite3.Connection) -> bool:
        """Geçmiş sohbet araması için tam metin dizini (FTS5). Yoksa LIKE aramasına düşülür."""
        tokenize = "tokenize='unicode61 remove_diacritics 2'"
        try:
            for table, source, column in (
                ("messages_fts", "messages", "content"),
                ("summaries_fts", "conversation_summaries", "summary"),
                ("memories_fts", "memories", "text"),
            ):
                exists = conn.execute("SELECT 1 FROM sqlite_master WHERE name = ?", (table,)).fetchone()
                conn.executescript(
                    f"""
                    CREATE VIRTUAL TABLE IF NOT EXISTS {table} USING fts5({column}, content='{source}', content_rowid='id', {tokenize});
                    CREATE TRIGGER IF NOT EXISTS {table}_ai AFTER INSERT ON {source} BEGIN
                        INSERT INTO {table}(rowid, {column}) VALUES (new.id, new.{column});
                    END;
                    CREATE TRIGGER IF NOT EXISTS {table}_ad AFTER DELETE ON {source} BEGIN
                        INSERT INTO {table}({table}, rowid, {column}) VALUES ('delete', old.id, old.{column});
                    END;
                    CREATE TRIGGER IF NOT EXISTS {table}_au AFTER UPDATE OF {column} ON {source} BEGIN
                        INSERT INTO {table}({table}, rowid, {column}) VALUES ('delete', old.id, old.{column});
                        INSERT INTO {table}(rowid, {column}) VALUES (new.id, new.{column});
                    END;
                    """
                )
                if not exists:  # eski veritabanı: var olan kayıtlar dizine eklenir
                    conn.execute(f"INSERT INTO {table}({table}) VALUES ('rebuild')")
            return True
        except sqlite3.OperationalError:
            return False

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

    def last_message_before(self, seconds: int = 5) -> datetime | None:
        """Şu andan en az `seconds` önce yazılmış son mesajın zamanı (az önce kaydedilen mesaj sayılmaz)."""
        cutoff = (datetime.now() - timedelta(seconds=seconds)).isoformat(timespec="seconds")
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT created_at FROM messages WHERE created_at <= ? ORDER BY id DESC LIMIT 1", (cutoff,)
            ).fetchone()
        try:
            return datetime.fromisoformat(row["created_at"]) if row else None
        except ValueError:
            return None

    def clear_messages(self) -> None:
        """Sohbet ekranını temizler; önceden çıkarılmış özetler (uzun süreli hafıza) kalır."""
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM messages")

    def forget_conversations(self) -> dict[str, int]:
        """Sohbet geçmişini ve tüm sohbet özetlerini siler."""
        with self._lock, self._connect() as conn:
            msgs = conn.execute("DELETE FROM messages").rowcount
            sums = conn.execute("DELETE FROM conversation_summaries").rowcount
        return {"messages": msgs, "summaries": sums}

    # ---- Sohbet özetleri & geçmişte arama ----
    def pending_summary_messages(self, keep_recent: int = 20, min_batch: int = 16, max_batch: int = 60) -> list[dict[str, Any]]:
        """Henüz özetlenmemiş, modele zaten giden son `keep_recent` mesajdan eski mesajlar.

        `min_batch`'ten azsa boş döner (her birkaç mesajda bir model çağrısı yapılmasın).
        """
        with self._lock, self._connect() as conn:
            done = conn.execute("SELECT COALESCE(MAX(last_message_id), 0) FROM conversation_summaries").fetchone()[0]
            top = conn.execute("SELECT COALESCE(MAX(id), 0) FROM messages").fetchone()[0]
            rows = conn.execute(
                "SELECT id, role, content, created_at FROM messages WHERE id > ? AND id <= ? ORDER BY id ASC LIMIT ?",
                (done, top - keep_recent, max_batch),
            ).fetchall()
        return [dict(r) for r in rows] if len(rows) >= min_batch else []

    def add_summary(self, first_id: int, last_id: int, started_at: str, ended_at: str, summary: str) -> dict[str, Any]:
        clean = summary.strip()[:2000]
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "INSERT INTO conversation_summaries (first_message_id, last_message_id, started_at, ended_at, summary, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (first_id, last_id, started_at, ended_at, clean, self._now_iso()),
            )
        return {"id": cur.lastrowid, "started_at": started_at, "ended_at": ended_at, "summary": clean}

    def recent_summaries(self, limit: int = 3) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT id, started_at, ended_at, summary FROM conversation_summaries ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [dict(r) for r in reversed(rows)]

    @staticmethod
    def _fts_query(query: str) -> str:
        """Kullanıcı sözünden güvenli FTS ifadesi: her kelime önek olarak, VEYA ile."""
        words = [w for w in re.findall(r"\w+", query.lower()) if len(w) >= 2][:8]
        return " OR ".join(f'"{w}"*' for w in words)

    def search_history(self, query: str, limit: int = 8) -> list[dict[str, Any]]:
        """Eski sohbet özetlerinde ve mesajlarda arar; en ilgili sonuçlar önce."""
        limit = max(1, min(int(limit or 8), 20))
        found: list[dict[str, Any]] = []
        with self._lock, self._connect() as conn:
            expr = self._fts_query(query)
            if not expr:
                return []
            if self._fts:
                sums = conn.execute(
                    "SELECT s.started_at AS at, s.ended_at AS until, s.summary AS text FROM summaries_fts f"
                    " JOIN conversation_summaries s ON s.id = f.rowid WHERE summaries_fts MATCH ? ORDER BY rank LIMIT ?",
                    (expr, limit),
                ).fetchall()
                msgs = conn.execute(
                    "SELECT m.created_at AS at, m.role AS role, snippet(messages_fts, 0, '', '', '…', 24) AS text FROM messages_fts f"
                    " JOIN messages m ON m.id = f.rowid WHERE messages_fts MATCH ? ORDER BY rank LIMIT ?",
                    (expr, limit),
                ).fetchall()
            else:
                like = f"%{query.strip()}%"
                sums = conn.execute(
                    "SELECT started_at AS at, ended_at AS until, summary AS text FROM conversation_summaries"
                    " WHERE summary LIKE ? ORDER BY id DESC LIMIT ?",
                    (like, limit),
                ).fetchall()
                msgs = conn.execute(
                    "SELECT created_at AS at, role, substr(content, 1, 240) AS text FROM messages WHERE content LIKE ? ORDER BY id DESC LIMIT ?",
                    (like, limit),
                ).fetchall()
        found += [{"kind": "summary", **dict(r)} for r in sums]
        found += [{"kind": "message", **dict(r)} for r in msgs]
        return found[:limit]

    # ---- Uzun süreli anılar (kategorili, önem puanlı) ----
    MEMORY_CATEGORIES = ("kişisel", "tercih", "ilişki", "iş", "sağlık", "hedef", "alışkanlık", "diğer")

    @staticmethod
    def _norm_memory(text: str) -> str:
        return " ".join(re.findall(r"\w+", text.lower()))

    def add_memory(
        self, text: str, category: str = "diğer", importance: int = 3, source: str = "user", replaces: int | None = None
    ) -> dict[str, Any]:
        """Anıyı ekler. Aynı anı (ya da `replaces` verilen eski kayıt) varsa yenisi onun yerine geçer."""
        clean = " ".join(str(text).split())[:500]
        if not clean:
            raise ValueError("Anı boş olamaz")
        cat = category if category in self.MEMORY_CATEGORIES else "diğer"
        try:
            imp = max(1, min(5, int(importance or 3)))
        except (TypeError, ValueError):
            imp = 3
        now = self._now_iso()
        norm = self._norm_memory(clean)
        with self._lock, self._connect() as conn:
            target = None
            if replaces:
                try:
                    row = conn.execute("SELECT id FROM memories WHERE id = ?", (int(replaces),)).fetchone()
                except (TypeError, ValueError):
                    row = None
                target = row["id"] if row else None
            if target is None:
                for row in conn.execute("SELECT id, text FROM memories"):
                    if self._norm_memory(row["text"]) == norm:
                        target = row["id"]
                        break
            if target is not None:
                conn.execute(
                    "UPDATE memories SET text = ?, category = ?, importance = MAX(importance, ?), updated_at = ? WHERE id = ?",
                    (clean, cat, imp, now, target),
                )
                mid, updated = target, True
            else:
                cur = conn.execute(
                    "INSERT INTO memories (text, category, importance, source, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
                    (clean, cat, imp, source, now, now),
                )
                mid, updated = cur.lastrowid, False
        return {"id": mid, "text": clean, "category": cat, "importance": imp, "updated": updated}

    def list_memories(self, limit: int = 200) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM memories ORDER BY pinned DESC, importance DESC, updated_at DESC LIMIT ?", (limit,)
            ).fetchall()
        return [dict(r) for r in rows]

    def delete_memory(self, memory_id: int) -> bool:
        with self._lock, self._connect() as conn:
            return conn.execute("DELETE FROM memories WHERE id = ?", (int(memory_id),)).rowcount > 0

    def set_memory_pinned(self, memory_id: int, pinned: bool) -> bool:
        with self._lock, self._connect() as conn:
            return conn.execute("UPDATE memories SET pinned = ? WHERE id = ?", (1 if pinned else 0, int(memory_id))).rowcount > 0

    def search_memories(self, query: str, limit: int = 8) -> list[dict[str, Any]]:
        expr = self._fts_query(query)
        if not expr:
            return []
        with self._lock, self._connect() as conn:
            if self._fts:
                rows = conn.execute(
                    "SELECT m.* FROM memories_fts f JOIN memories m ON m.id = f.rowid WHERE memories_fts MATCH ?"
                    " ORDER BY rank LIMIT ?",
                    (expr, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM memories WHERE text LIKE ? ORDER BY importance DESC LIMIT ?", (f"%{query.strip()}%", limit)
                ).fetchall()
        return [dict(r) for r in rows]

    def relevant_memories(self, text: str = "", limit: int = 12) -> list[dict[str, Any]]:
        """Sistem istemine girecek anılar: sabitlenmiş ve çok önemli olanlar + bu mesajla ilgili olanlar."""
        with self._lock, self._connect() as conn:
            core = [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM memories WHERE pinned = 1 OR importance >= 4"
                    " ORDER BY pinned DESC, importance DESC, updated_at DESC LIMIT ?",
                    (limit,),
                )
            ]
        seen = {m["id"] for m in core}
        related = [m for m in (self.search_memories(text, 6) if text.strip() else []) if m["id"] not in seen]
        if related:
            now = self._now_iso()
            with self._lock, self._connect() as conn:
                conn.executemany(
                    "UPDATE memories SET uses = uses + 1, last_used_at = ? WHERE id = ?", [(now, m["id"]) for m in related]
                )
        return core + related

    def get_meta(self, key: str, default: str = "") -> str:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else default

    def set_meta(self, key: str, value: str) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO meta (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value", (key, value)
            )

    def messages_after(self, message_id: int, keep_recent: int = 0, limit: int = 60) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            top = conn.execute("SELECT COALESCE(MAX(id), 0) FROM messages").fetchone()[0]
            rows = conn.execute(
                "SELECT id, role, content, created_at FROM messages WHERE id > ? AND id <= ? ORDER BY id ASC LIMIT ?",
                (message_id, top - keep_recent, limit),
            ).fetchall()
        return [dict(r) for r in rows]

    def was_notified(self, key: str) -> bool:
        with self._lock, self._connect() as conn:
            return conn.execute("SELECT 1 FROM notified WHERE key = ?", (key,)).fetchone() is not None

    def mark_notified(self, key: str) -> None:
        with self._lock, self._connect() as conn:
            conn.execute("INSERT OR REPLACE INTO notified (key, at) VALUES (?, ?)", (key, self._now_iso()))
            cutoff = (datetime.now() - timedelta(days=7)).isoformat(timespec="seconds")
            conn.execute("DELETE FROM notified WHERE at < ?", (cutoff,))

    # ---- Kullanım istatistikleri ----
    def record_tool_call(self, name: str, ok: bool, duration_ms: int, error: str = "") -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO tool_stats (name, ok, duration_ms, error, at) VALUES (?, ?, ?, ?, ?)",
                (name, int(ok), int(duration_ms), error[:160], self._now_iso()),
            )

    def record_model_call(self, model: str, ok: bool, duration_ms: int, first_token_ms: int | None) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO model_stats (model, ok, first_token_ms, duration_ms, at) VALUES (?, ?, ?, ?, ?)",
                (model, int(ok), first_token_ms, int(duration_ms), self._now_iso()),
            )

    def recent_model_calls(self, models: list[str], hours: int = 24, limit: int = 10) -> dict[str, list[dict[str, Any]]]:
        """Her model için son `hours` saatteki en yeni `limit` çağrı (yeniden eskiye)."""
        since = (datetime.now() - timedelta(hours=hours)).isoformat(timespec="seconds")
        out: dict[str, list[dict[str, Any]]] = {}
        with self._lock, self._connect() as conn:
            for name in dict.fromkeys(m for m in models if m):
                rows = conn.execute(
                    "SELECT ok, first_token_ms, duration_ms FROM model_stats WHERE model = ? AND at >= ?"
                    " ORDER BY id DESC LIMIT ?",
                    (name, since, int(limit)),
                ).fetchall()
                out[name] = [dict(r) for r in rows]
        return out

    def prune_stats(self, keep_days: int = 30) -> None:
        cutoff = (datetime.now() - timedelta(days=keep_days)).isoformat(timespec="seconds")
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM tool_stats WHERE at < ?", (cutoff,))
            conn.execute("DELETE FROM model_stats WHERE at < ?", (cutoff,))

    def usage_stats(self, days: int = 7) -> dict[str, Any]:
        days = max(1, min(int(days or 7), 30))
        since = (datetime.now() - timedelta(days=days)).isoformat(timespec="seconds")
        with self._lock, self._connect() as conn:
            tools = conn.execute(
                "SELECT name, COUNT(*) AS calls, SUM(1 - ok) AS errors, CAST(AVG(duration_ms) AS INTEGER) AS avg_ms,"
                " MAX(duration_ms) AS max_ms FROM tool_stats WHERE at >= ? GROUP BY name ORDER BY calls DESC",
                (since,),
            ).fetchall()
            per_day = conn.execute(
                "SELECT substr(at, 1, 10) AS day, COUNT(*) AS calls, SUM(1 - ok) AS errors FROM tool_stats"
                " WHERE at >= ? GROUP BY day ORDER BY day",
                (since,),
            ).fetchall()
            errors = conn.execute(
                "SELECT name, error, at FROM tool_stats WHERE at >= ? AND ok = 0 ORDER BY id DESC LIMIT 10",
                (since,),
            ).fetchall()
            model_rows = conn.execute(
                "SELECT model, ok, first_token_ms, duration_ms FROM model_stats WHERE at >= ? ORDER BY id",
                (since,),
            ).fetchall()
            counts = {
                "messages": conn.execute("SELECT COUNT(*) FROM messages WHERE created_at >= ?", (since,)).fetchone()[0],
                "summaries": conn.execute("SELECT COUNT(*) FROM conversation_summaries").fetchone()[0],
                "notes": conn.execute("SELECT COUNT(*) FROM notes").fetchone()[0],
                "facts": conn.execute("SELECT COUNT(*) FROM facts").fetchone()[0],
            }

        def pct(values: list[int], q: float) -> int | None:
            if not values:
                return None
            ordered = sorted(values)
            return ordered[min(len(ordered) - 1, int(round(q * (len(ordered) - 1))))]

        models: dict[str, dict[str, Any]] = {}
        for r in model_rows:
            m = models.setdefault(r["model"], {"model": r["model"], "calls": 0, "errors": 0, "_ft": [], "_dur": []})
            m["calls"] += 1
            m["errors"] += 0 if r["ok"] else 1
            if r["first_token_ms"] is not None:
                m["_ft"].append(r["first_token_ms"])
            m["_dur"].append(r["duration_ms"])
        model_list = []
        for m in models.values():
            ft, dur = m.pop("_ft"), m.pop("_dur")
            m.update(first_token_p50=pct(ft, 0.5), first_token_p95=pct(ft, 0.95), duration_p50=pct(dur, 0.5), duration_p95=pct(dur, 0.95))
            model_list.append(m)

        tool_list = [dict(r) for r in tools]
        return {
            "days": days,
            "totals": {
                "tool_calls": sum(t["calls"] for t in tool_list),
                "tool_errors": sum(t["errors"] or 0 for t in tool_list),
                "model_calls": sum(m["calls"] for m in model_list),
                **counts,
            },
            "tools": tool_list,
            "per_day": [dict(r) for r in per_day],
            "recent_errors": [dict(r) for r in errors],
            "models": model_list,
        }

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
