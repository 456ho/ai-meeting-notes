import json
import sqlite3
import threading
from datetime import datetime
from pathlib import Path

DB_DIR = Path.home() / ".meeting-recorder"
DB_PATH = DB_DIR / "meetings.db"

SCHEMA_VERSION = 1

SCHEMA = """
CREATE TABLE IF NOT EXISTS schema_version (
    version INTEGER PRIMARY KEY
);

CREATE TABLE IF NOT EXISTS meetings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    created_at TEXT DEFAULT (datetime('now','localtime')),
    started_at TEXT,
    ended_at TEXT,
    duration_sec REAL DEFAULT 0,
    state TEXT DEFAULT 'idle',
    template TEXT DEFAULT 'general',
    notes TEXT DEFAULT '',
    is_favorite INTEGER DEFAULT 0,
    metadata TEXT DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS audio_tracks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    meeting_id INTEGER NOT NULL REFERENCES meetings(id) ON DELETE CASCADE,
    source TEXT NOT NULL,
    sample_rate INTEGER DEFAULT 16000,
    channels INTEGER DEFAULT 1,
    file_path TEXT,
    duration_sec REAL DEFAULT 0,
    chunk_count INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS audio_chunks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    track_id INTEGER NOT NULL REFERENCES audio_tracks(id) ON DELETE CASCADE,
    chunk_index INTEGER NOT NULL,
    start_time REAL NOT NULL,
    end_time REAL,
    file_path TEXT NOT NULL,
    size_bytes INTEGER DEFAULT 0,
    checksum TEXT
);

CREATE TABLE IF NOT EXISTS speakers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    meeting_id INTEGER NOT NULL REFERENCES meetings(id) ON DELETE CASCADE,
    label TEXT NOT NULL,
    display_name TEXT,
    track_source TEXT DEFAULT 'unknown'
);

CREATE TABLE IF NOT EXISTS utterances (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    meeting_id INTEGER NOT NULL REFERENCES meetings(id) ON DELETE CASCADE,
    track_id INTEGER REFERENCES audio_tracks(id),
    speaker_id INTEGER REFERENCES speakers(id),
    start_time REAL NOT NULL,
    end_time REAL NOT NULL,
    original_text TEXT DEFAULT '',
    corrected_text TEXT,
    language TEXT,
    confidence REAL DEFAULT 0,
    is_confirmed INTEGER DEFAULT 0,
    is_user_edited INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS summary_revisions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    meeting_id INTEGER NOT NULL REFERENCES meetings(id) ON DELETE CASCADE,
    type TEXT NOT NULL,
    version INTEGER DEFAULT 1,
    content TEXT DEFAULT '{}',
    evidence_ids TEXT DEFAULT '',
    created_at TEXT DEFAULT (datetime('now','localtime'))
);

CREATE TABLE IF NOT EXISTS task_queue (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    meeting_id INTEGER NOT NULL REFERENCES meetings(id) ON DELETE CASCADE,
    type TEXT NOT NULL,
    status TEXT DEFAULT 'pending',
    priority INTEGER DEFAULT 0,
    created_at TEXT DEFAULT (datetime('now','localtime')),
    started_at TEXT,
    completed_at TEXT,
    error TEXT,
    retry_count INTEGER DEFAULT 0,
    input_data TEXT DEFAULT '{}',
    output_data TEXT DEFAULT '{}'
);

CREATE INDEX IF NOT EXISTS idx_utterances_meeting ON utterances(meeting_id, start_time);
CREATE INDEX IF NOT EXISTS idx_chunks_track ON audio_chunks(track_id, chunk_index);
CREATE INDEX IF NOT EXISTS idx_tasks_status ON task_queue(status, priority DESC);
"""


class Database:
    def __init__(self, db_path=None):
        self._path = Path(db_path) if db_path else DB_PATH
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = None
        self._lock = threading.Lock()

    def connect(self):
        self._conn = sqlite3.connect(str(self._path), check_same_thread=False, timeout=30)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA foreign_keys=ON")
        self._conn.execute("PRAGMA busy_timeout=30000")
        self._init_schema()
        return self

    def _init_schema(self):
        self._conn.executescript(SCHEMA)
        row = self._conn.execute(
            "SELECT version FROM schema_version ORDER BY version DESC LIMIT 1"
        ).fetchone()
        if row is None:
            self._conn.execute(
                "INSERT INTO schema_version (version) VALUES (?)", (SCHEMA_VERSION,)
            )
        self._conn.commit()

    def close(self):
        if self._conn:
            self._conn.close()
            self._conn = None

    # --- Meetings ---

    def create_meeting(self, title, template="general"):
        cur = self._conn.execute(
            "INSERT INTO meetings (title, template) VALUES (?, ?)",
            (title, template),
        )
        self._conn.commit()
        return cur.lastrowid

    def update_meeting(self, meeting_id, **kwargs):
        sets = ", ".join(f"{k}=?" for k in kwargs)
        vals = list(kwargs.values()) + [meeting_id]
        self._conn.execute(f"UPDATE meetings SET {sets} WHERE id=?", vals)
        self._conn.commit()

    def get_meeting(self, meeting_id):
        row = self._conn.execute(
            "SELECT * FROM meetings WHERE id=?", (meeting_id,)
        ).fetchone()
        return dict(row) if row else None

    def list_meetings(self, limit=50, offset=0):
        rows = self._conn.execute(
            "SELECT * FROM meetings ORDER BY created_at DESC LIMIT ? OFFSET ?",
            (limit, offset),
        ).fetchall()
        return [dict(r) for r in rows]

    def delete_meeting(self, meeting_id):
        self._conn.execute("DELETE FROM meetings WHERE id=?", (meeting_id,))
        self._conn.commit()

    def clear_meeting_data(self, meeting_id):
        """Delete utterances and speakers for a meeting (for re-transcription)."""
        with self._lock:
            self._conn.execute("DELETE FROM utterances WHERE meeting_id=?", (meeting_id,))
            self._conn.execute("DELETE FROM speakers WHERE meeting_id=?", (meeting_id,))
            self._conn.commit()

    # --- Audio tracks ---

    def create_track(self, meeting_id, source, sample_rate=16000, channels=1):
        cur = self._conn.execute(
            "INSERT INTO audio_tracks (meeting_id, source, sample_rate, channels) VALUES (?,?,?,?)",
            (meeting_id, source, sample_rate, channels),
        )
        self._conn.commit()
        return cur.lastrowid

    def add_chunk(self, track_id, chunk_index, start_time, file_path, end_time=None, size_bytes=0, checksum=None):
        self._conn.execute(
            "INSERT INTO audio_chunks (track_id, chunk_index, start_time, end_time, file_path, size_bytes, checksum) VALUES (?,?,?,?,?,?,?)",
            (track_id, chunk_index, start_time, end_time, file_path, size_bytes, checksum),
        )
        self._conn.execute(
            "UPDATE audio_tracks SET chunk_count = chunk_count + 1 WHERE id=?",
            (track_id,),
        )
        self._conn.commit()

    def get_chunks(self, track_id):
        rows = self._conn.execute(
            "SELECT * FROM audio_chunks WHERE track_id=? ORDER BY chunk_index",
            (track_id,),
        ).fetchall()
        return [dict(r) for r in rows]

    # --- Utterances ---

    def add_utterance(self, meeting_id, start_time, end_time, original_text, **kwargs):
        cols = ["meeting_id", "start_time", "end_time", "original_text"] + list(kwargs.keys())
        vals = [meeting_id, start_time, end_time, original_text] + list(kwargs.values())
        placeholders = ",".join("?" * len(cols))
        cur = self._conn.execute(
            f"INSERT INTO utterances ({','.join(cols)}) VALUES ({placeholders})", vals
        )
        self._conn.commit()
        return cur.lastrowid

    def get_utterances(self, meeting_id):
        rows = self._conn.execute(
            "SELECT * FROM utterances WHERE meeting_id=? ORDER BY start_time",
            (meeting_id,),
        ).fetchall()
        return [dict(r) for r in rows]

    def update_utterance(self, utterance_id, **kwargs):
        sets = ", ".join(f"{k}=?" for k in kwargs)
        vals = list(kwargs.values()) + [utterance_id]
        self._conn.execute(f"UPDATE utterances SET {sets} WHERE id=?", vals)
        self._conn.commit()

    def delete_utterance(self, utterance_id):
        self._conn.execute("DELETE FROM utterances WHERE id=?", (utterance_id,))
        self._conn.commit()

    # --- Speakers ---

    def add_speaker(self, meeting_id, label, display_name=None, track_source="unknown"):
        cur = self._conn.execute(
            "INSERT INTO speakers (meeting_id, label, display_name, track_source) VALUES (?,?,?,?)",
            (meeting_id, label, display_name, track_source),
        )
        self._conn.commit()
        return cur.lastrowid

    def get_speakers(self, meeting_id):
        rows = self._conn.execute(
            "SELECT * FROM speakers WHERE meeting_id=?", (meeting_id,)
        ).fetchall()
        return [dict(r) for r in rows]

    # --- Summary ---

    def add_summary(self, meeting_id, summary_type, content, evidence_ids="", version=1):
        if isinstance(content, dict):
            content_str = json.dumps(content, ensure_ascii=False)
        else:
            content_str = content
        cur = self._conn.execute(
            "INSERT INTO summary_revisions (meeting_id, type, version, content, evidence_ids) VALUES (?,?,?,?,?)",
            (meeting_id, summary_type, version, content_str, evidence_ids),
        )
        self._conn.commit()
        return cur.lastrowid

    def get_latest_summary(self, meeting_id, summary_type):
        row = self._conn.execute(
            "SELECT * FROM summary_revisions WHERE meeting_id=? AND type=? ORDER BY version DESC LIMIT 1",
            (meeting_id, summary_type),
        ).fetchone()
        return dict(row) if row else None

    # --- Task queue ---

    def enqueue_task(self, meeting_id, task_type, priority=0, input_data=None):
        cur = self._conn.execute(
            "INSERT INTO task_queue (meeting_id, type, priority, input_data) VALUES (?,?,?,?)",
            (meeting_id, task_type, priority, json.dumps(input_data or {}, ensure_ascii=False)),
        )
        self._conn.commit()
        return cur.lastrowid

    def claim_next_task(self):
        row = self._conn.execute(
            "SELECT * FROM task_queue WHERE status='pending' ORDER BY priority DESC, created_at ASC LIMIT 1"
        ).fetchone()
        if row:
            self._conn.execute(
                "UPDATE task_queue SET status='running', started_at=datetime('now','localtime') WHERE id=?",
                (row["id"],),
            )
            self._conn.commit()
            return dict(row)
        return None

    def complete_task(self, task_id, output_data=None):
        self._conn.execute(
            "UPDATE task_queue SET status='completed', completed_at=datetime('now','localtime'), output_data=? WHERE id=?",
            (json.dumps(output_data or {}, ensure_ascii=False), task_id),
        )
        self._conn.commit()

    def fail_task(self, task_id, error_msg, retry=False):
        if retry:
            self._conn.execute(
                "UPDATE task_queue SET status='pending', error=?, retry_count=retry_count+1 WHERE id=?",
                (error_msg, task_id),
            )
        else:
            self._conn.execute(
                "UPDATE task_queue SET status='failed', error=?, completed_at=datetime('now','localtime') WHERE id=?",
                (error_msg, task_id),
            )
        self._conn.commit()

    def get_pending_tasks(self, meeting_id=None):
        if meeting_id:
            rows = self._conn.execute(
                "SELECT * FROM task_queue WHERE meeting_id=? AND status IN ('pending','running') ORDER BY priority DESC",
                (meeting_id,),
            ).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT * FROM task_queue WHERE status IN ('pending','running') ORDER BY priority DESC"
            ).fetchall()
        return [dict(r) for r in rows]
