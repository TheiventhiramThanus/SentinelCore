from __future__ import annotations

import json
import secrets
import sqlite3
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Iterator

LEGACY_N8N_URL = "http://localhost:5678/webhook/sentinelcore-alert"
DEFAULT_N8N_URL = "http://localhost:5678/webhook/smarthomeguardian-alert"

DEFAULT_SETTINGS: dict[str, Any] = {
    "general": {
        "systemName": "SmartHomeGuardian · SentinelCore",
        "cameraName": "CAM 01 · Main Entrance",
        "timezone": "Asia/Colombo",
        "dateTimeFormat": "24h",
    },
    "ai": {
        "model": "Facenet512",
        "threshold": 0.72,
        "confirmationSeconds": 3,
        "cooldownSeconds": 30,
    },
    "security": {
        "armedByDefault": True,
        "alarmSound": "siren-high",
        "alarmVolume": 80,
        "autoEvidenceCapture": True,
    },
    "storage": {
        "usedGb": 0.0,
        "totalGb": 100.0,
        "evidenceGb": 0.0,
        "databaseGb": 0.0,
        "retentionDays": 30,
    },
    "integrations": {
        "firebaseStatus": "not_configured",
        "n8nWebhookUrl": DEFAULT_N8N_URL,
        "hasN8nApiKey": False,
        "telegramStatus": "not_configured",
        "autoSyncOnReconnect": True,
        "retryIntervalSeconds": 15,
        "syncBatchSize": 25,
    },
}


def now_local_str() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def now_iso_str() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def today_str() -> str:
    return datetime.now().strftime("%Y-%m-%d")


def generate_event_id() -> str:
    stamp = datetime.now().strftime("%Y%m%d")
    suffix = secrets.token_hex(3).upper()
    return f"EVT-{stamp}-{suffix}"


def generate_evidence_id() -> str:
    stamp = datetime.now().strftime("%Y%m%d")
    suffix = secrets.token_hex(2).upper()
    return f"IMG-{stamp}-{suffix}"


def split_camera_name_location(combined: str) -> tuple[str, str]:
    if "·" in combined:
        left, _, right = combined.partition("·")
        return left.strip() or "CAM 01", right.strip() or "Main Entrance"
    if " - " in combined:
        left, _, right = combined.partition(" - ")
        return left.strip() or "CAM 01", right.strip() or "Main Entrance"
    return combined.strip() or "CAM 01", "Main Entrance"


def make_initials(name: str) -> str:
    parts = [p for p in name.strip().split() if p]
    if not parts:
        return "FM"
    if len(parts) == 1:
        return parts[0][:2].upper()
    return f"{parts[0][0]}{parts[-1][0]}".upper()


class SentinelDatabase:
    """Thread-safe SQLite storage for offline-first events, facial metadata, and sync queues."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self._write_lock = threading.RLock()
        self.init_schema()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), timeout=15.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def init_schema(self) -> None:
        with self._write_lock, self.connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS admins (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    username TEXT NOT NULL UNIQUE,
                    password_hash TEXT NOT NULL,
                    role TEXT NOT NULL DEFAULT 'admin',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS sessions (
                    token TEXT PRIMARY KEY,
                    admin_id INTEGER NOT NULL,
                    username TEXT NOT NULL,
                    role TEXT NOT NULL DEFAULT 'admin',
                    created_at TEXT NOT NULL,
                    expires_epoch REAL NOT NULL,
                    FOREIGN KEY (admin_id) REFERENCES admins(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS members (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    relationship TEXT NOT NULL,
                    notes TEXT,
                    registered_at TEXT NOT NULL,
                    last_seen_at TEXT NOT NULL DEFAULT 'Never',
                    status TEXT NOT NULL DEFAULT 'active',
                    sample_count INTEGER NOT NULL DEFAULT 0,
                    embeddings_json TEXT NOT NULL DEFAULT '[]',
                    avatar_tone TEXT NOT NULL DEFAULT 'bg-primary/10 text-primary'
                );

                CREATE TABLE IF NOT EXISTS events (
                    id TEXT PRIMARY KEY,
                    detected_at TEXT NOT NULL,
                    detected_iso TEXT NOT NULL DEFAULT '',
                    detected_epoch REAL NOT NULL,
                    date TEXT NOT NULL,
                    type TEXT NOT NULL,
                    confirmed INTEGER NOT NULL DEFAULT 1,
                    system_armed INTEGER NOT NULL DEFAULT 1,
                    member_id TEXT,
                    member_name TEXT,
                    confidence INTEGER,
                    camera TEXT NOT NULL,
                    camera_name TEXT NOT NULL DEFAULT 'CAM 01',
                    camera_location TEXT NOT NULL DEFAULT 'Main Entrance',
                    alarm_triggered INTEGER NOT NULL DEFAULT 0,
                    evidence_id TEXT,
                    summary TEXT NOT NULL,
                    was_offline_at_detection INTEGER NOT NULL DEFAULT 0,
                    firebase_status TEXT NOT NULL DEFAULT 'pending',
                    firebase_synced_at TEXT,
                    firebase_attempts INTEGER NOT NULL DEFAULT 0,
                    firebase_error TEXT,
                    telegram_status TEXT NOT NULL DEFAULT 'pending',
                    telegram_sent_at TEXT,
                    telegram_attempts INTEGER NOT NULL DEFAULT 0,
                    telegram_error TEXT,
                    notification_status TEXT NOT NULL DEFAULT 'pending',
                    telegram_message_id TEXT,
                    notified_at TEXT,
                    retryable INTEGER NOT NULL DEFAULT 1,
                    firestore_status_synced INTEGER NOT NULL DEFAULT 1,
                    processing_lock_epoch REAL NOT NULL DEFAULT 0
                );

                CREATE INDEX IF NOT EXISTS idx_events_detected_epoch ON events(detected_epoch DESC);
                CREATE INDEX IF NOT EXISTS idx_events_type ON events(type);
                CREATE INDEX IF NOT EXISTS idx_events_date ON events(date);

                CREATE TABLE IF NOT EXISTS evidence (
                    id TEXT PRIMARY KEY,
                    event_id TEXT NOT NULL,
                    file_path TEXT NOT NULL,
                    captured_at TEXT NOT NULL,
                    captured_epoch REAL NOT NULL,
                    date TEXT NOT NULL,
                    type TEXT NOT NULL,
                    camera TEXT NOT NULL,
                    confidence INTEGER NOT NULL DEFAULT 0,
                    file_size_kb INTEGER NOT NULL DEFAULT 0,
                    resolution TEXT NOT NULL DEFAULT '640×480',
                    FOREIGN KEY (event_id) REFERENCES events(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS sync_queue (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_id TEXT NOT NULL,
                    channel TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'pending',
                    attempts INTEGER NOT NULL DEFAULT 0,
                    next_retry_epoch REAL NOT NULL DEFAULT 0,
                    last_error TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    UNIQUE(event_id, channel),
                    FOREIGN KEY (event_id) REFERENCES events(id) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_sync_queue_due
                    ON sync_queue(channel, status, next_retry_epoch);

                CREATE TABLE IF NOT EXISTS notification_dedupe (
                    event_id TEXT PRIMARY KEY,
                    dispatched_at TEXT NOT NULL,
                    via TEXT NOT NULL,
                    was_delayed INTEGER NOT NULL DEFAULT 0,
                    telegram_message_id TEXT
                );

                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value_json TEXT NOT NULL
                );
                """
            )
            self._migrate_existing_columns(conn)
            for key, val in DEFAULT_SETTINGS.items():
                conn.execute(
                    "INSERT OR IGNORE INTO settings (key, value_json) VALUES (?, ?)",
                    (key, json.dumps(val)),
                )
            # Upgrade legacy webhook path to smarthomeguardian-alert automatically
            integ_row = conn.execute(
                "SELECT value_json FROM settings WHERE key = 'integrations'"
            ).fetchone()
            if integ_row:
                integ = json.loads(integ_row["value_json"])
                if integ.get("n8nWebhookUrl") == LEGACY_N8N_URL:
                    integ["n8nWebhookUrl"] = DEFAULT_N8N_URL
                    conn.execute(
                        "UPDATE settings SET value_json = ? WHERE key = 'integrations'",
                        (json.dumps(integ),),
                    )

    def _migrate_existing_columns(self, conn: sqlite3.Connection) -> None:
        existing_cols = {
            r["name"] for r in conn.execute("PRAGMA table_info(events)").fetchall()
        }
        migrations = [
            ("detected_iso", "TEXT NOT NULL DEFAULT ''"),
            ("confirmed", "INTEGER NOT NULL DEFAULT 1"),
            ("system_armed", "INTEGER NOT NULL DEFAULT 1"),
            ("camera_name", "TEXT NOT NULL DEFAULT 'CAM 01'"),
            ("camera_location", "TEXT NOT NULL DEFAULT 'Main Entrance'"),
            ("notification_status", "TEXT NOT NULL DEFAULT 'pending'"),
            ("telegram_message_id", "TEXT"),
            ("notified_at", "TEXT"),
            ("retryable", "INTEGER NOT NULL DEFAULT 1"),
            ("firestore_status_synced", "INTEGER NOT NULL DEFAULT 1"),
            ("processing_lock_epoch", "REAL NOT NULL DEFAULT 0"),
        ]
        for col_name, col_def in migrations:
            if col_name not in existing_cols:
                conn.execute(f"ALTER TABLE events ADD COLUMN {col_name} {col_def}")

        dedupe_cols = {
            r["name"] for r in conn.execute("PRAGMA table_info(notification_dedupe)").fetchall()
        }
        if "telegram_message_id" not in dedupe_cols:
            conn.execute("ALTER TABLE notification_dedupe ADD COLUMN telegram_message_id TEXT")

    # ---------- Settings & Local-Only Write-Only Secrets ----------
    def get_local_n8n_api_key(self) -> str:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT value_json FROM settings WHERE key = 'local_secrets'"
            ).fetchone()
            if not row:
                return ""
            data = json.loads(row["value_json"])
            return str(data.get("n8nApiKey", ""))

    def set_local_n8n_api_key(self, api_key: str) -> None:
        with self._write_lock, self.connect() as conn:
            row = conn.execute(
                "SELECT value_json FROM settings WHERE key = 'local_secrets'"
            ).fetchone()
            data = json.loads(row["value_json"]) if row else {}
            data["n8nApiKey"] = api_key.strip()
            conn.execute(
                "INSERT OR REPLACE INTO settings (key, value_json) VALUES ('local_secrets', ?)",
                (json.dumps(data),),
            )

    def get_settings(self) -> dict[str, Any]:
        result = json.loads(json.dumps(DEFAULT_SETTINGS))
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT key, value_json FROM settings WHERE key != 'local_secrets'"
            ).fetchall()
            for row in rows:
                key = row["key"]
                if key in result:
                    saved = json.loads(row["value_json"])
                    if isinstance(saved, dict) and isinstance(result[key], dict):
                        result[key].update(saved)
                    else:
                        result[key] = saved
        result["integrations"]["hasN8nApiKey"] = bool(self.get_local_n8n_api_key())
        return result

    def save_settings(self, payload: dict[str, Any]) -> dict[str, Any]:
        if isinstance(payload.get("integrations"), dict):
            integ_in = dict(payload["integrations"])
            raw_key = integ_in.pop("n8nApiKey", None)
            if isinstance(raw_key, str) and raw_key.strip():
                self.set_local_n8n_api_key(raw_key.strip())
            payload = {**payload, "integrations": integ_in}

        current = self.get_settings()
        with self._write_lock, self.connect() as conn:
            for section in ("general", "ai", "security", "storage", "integrations"):
                if section in payload and isinstance(payload[section], dict):
                    current[section].update(payload[section])
                    current[section].pop("n8nApiKey", None)
                    conn.execute(
                        "INSERT OR REPLACE INTO settings (key, value_json) VALUES (?, ?)",
                        (section, json.dumps(current[section])),
                    )
        current["integrations"]["hasN8nApiKey"] = bool(self.get_local_n8n_api_key())
        return current

    # ---------- Family Members (facial embeddings remain strictly local!) ----------
    def list_members(self, include_embeddings: bool = False) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute("SELECT * FROM members ORDER BY registered_at DESC, id DESC").fetchall()
        items: list[dict[str, Any]] = []
        for r in rows:
            item: dict[str, Any] = {
                "id": r["id"],
                "name": r["name"],
                "relationship": r["relationship"],
                "registered": r["registered_at"],
                "lastSeen": r["last_seen_at"],
                "status": r["status"],
                "samples": r["sample_count"],
                "initials": make_initials(r["name"]),
                "avatarTone": r["avatar_tone"],
            }
            if r["notes"]:
                item["notes"] = r["notes"]
            if include_embeddings:
                item["embeddings"] = json.loads(r["embeddings_json"] or "[]")
            items.append(item)
        return items

    def get_member(self, member_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            r = conn.execute("SELECT * FROM members WHERE id = ?", (member_id,)).fetchone()
        if not r:
            return None
        item: dict[str, Any] = {
            "id": r["id"],
            "name": r["name"],
            "relationship": r["relationship"],
            "registered": r["registered_at"],
            "lastSeen": r["last_seen_at"],
            "status": r["status"],
            "samples": r["sample_count"],
            "initials": make_initials(r["name"]),
            "avatarTone": r["avatar_tone"],
            "embeddings": json.loads(r["embeddings_json"] or "[]"),
        }
        if r["notes"]:
            item["notes"] = r["notes"]
        return item

    def create_member(
        self,
        name: str,
        relationship: str,
        embeddings: list[list[float]],
        notes: str | None = None,
        member_id: str | None = None,
    ) -> dict[str, Any]:
        with self._write_lock, self.connect() as conn:
            if not member_id:
                count_row = conn.execute("SELECT COUNT(*) AS c FROM members").fetchone()
                idx = (int(count_row["c"]) if count_row else 0) + 1
                member_id = f"M-{idx:03d}"
                while conn.execute("SELECT 1 FROM members WHERE id = ?", (member_id,)).fetchone():
                    idx += 1
                    member_id = f"M-{idx:03d}"

            sample_count = len(embeddings)
            status = "active" if sample_count >= 3 else "incomplete"
            reg_date = today_str()
            tones = [
                "bg-primary/10 text-primary",
                "bg-success/10 text-success",
                "bg-accent text-primary",
            ]
            tone = tones[hash(member_id) % len(tones)]
            conn.execute(
                """
                INSERT INTO members
                (id, name, relationship, notes, registered_at, last_seen_at, status, sample_count, embeddings_json, avatar_tone)
                VALUES (?, ?, ?, ?, ?, 'Never', ?, ?, ?, ?)
                """,
                (
                    member_id,
                    name.strip(),
                    relationship.strip() or "Family",
                    notes.strip() if notes else None,
                    reg_date,
                    status,
                    sample_count,
                    json.dumps(embeddings),
                    tone,
                ),
            )
        created = self.get_member(member_id)
        if not created:
            raise RuntimeError("Failed to create member")
        created.pop("embeddings", None)
        return created

    def update_member(self, member_id: str, patch: dict[str, Any]) -> dict[str, Any] | None:
        existing = self.get_member(member_id)
        if not existing:
            return None
        name = str(patch.get("name", existing["name"])).strip() or existing["name"]
        rel = str(patch.get("relationship", existing["relationship"])).strip() or existing["relationship"]
        notes = patch.get("notes", existing.get("notes"))
        notes_clean = str(notes).strip() if notes else None
        with self._write_lock, self.connect() as conn:
            conn.execute(
                "UPDATE members SET name = ?, relationship = ?, notes = ? WHERE id = ?",
                (name, rel, notes_clean, member_id),
            )
            if name != existing["name"]:
                conn.execute(
                    "UPDATE events SET member_name = ?, summary = REPLACE(summary, ?, ?) WHERE member_id = ?",
                    (name, existing["name"], name, member_id),
                )
        updated = self.get_member(member_id)
        if updated:
            updated.pop("embeddings", None)
        return updated

    def add_member_embeddings(self, member_id: str, new_embeddings: list[list[float]]) -> int:
        existing = self.get_member(member_id)
        if not existing:
            raise KeyError(member_id)
        combined = list(existing["embeddings"]) + new_embeddings
        status = "active" if len(combined) >= 3 else "incomplete"
        with self._write_lock, self.connect() as conn:
            conn.execute(
                "UPDATE members SET sample_count = ?, status = ?, embeddings_json = ? WHERE id = ?",
                (len(combined), status, json.dumps(combined), member_id),
            )
        return len(combined)

    def touch_member_seen(self, member_id: str, timestamp: str) -> None:
        with self._write_lock, self.connect() as conn:
            conn.execute("UPDATE members SET last_seen_at = ? WHERE id = ?", (timestamp, member_id))

    def delete_member(self, member_id: str) -> bool:
        with self._write_lock, self.connect() as conn:
            cur = conn.execute("DELETE FROM members WHERE id = ?", (member_id,))
            return cur.rowcount > 0

    # ---------- Security Events, Local Evidence & Offline Queue ----------
    def record_security_event(
        self,
        *,
        detection_type: str,
        camera: str,
        summary: str,
        confirmed: bool = True,
        system_armed: bool = True,
        member_id: str | None = None,
        member_name: str | None = None,
        confidence: int | None = None,
        alarm_triggered: bool = False,
        evidence_record: dict[str, Any] | None = None,
        is_online: bool = True,
        event_id: str | None = None,
        detected_at: str | None = None,
        detected_iso: str | None = None,
        detected_epoch: float | None = None,
    ) -> dict[str, Any]:
        """
        Atomically saves an event (and optional local evidence) to SQLite FIRST,
        and enqueues Firebase + Telegram jobs in the persistent SQLite queue.
        """
        eid = event_id or generate_event_id()
        ts = detected_at or now_local_str()
        iso_ts = detected_iso or (
            f"{ts.replace(' ', 'T')}+05:30" if detected_at else now_iso_str()
        )
        epoch = detected_epoch if detected_epoch is not None else time.time()
        date_part = ts[:10]
        was_offline = 0 if is_online else 1
        cam_name, cam_loc = split_camera_name_location(camera)

        # Rule 3: Send Telegram alerts ONLY when unknown + confirmed + system_armed!
        needs_telegram = bool(detection_type == "unknown" and confirmed and system_armed)
        initial_telegram_status = "pending" if needs_telegram else "synced"
        initial_notif_status = "pending" if needs_telegram else "skipped"
        initial_retryable = 1 if needs_telegram else 0
        evidence_id = evidence_record["id"] if evidence_record else None

        with self._write_lock, self.connect() as conn:
            conn.execute(
                """
                INSERT INTO events (
                    id, detected_at, detected_iso, detected_epoch, date, type,
                    confirmed, system_armed, member_id, member_name,
                    confidence, camera, camera_name, camera_location,
                    alarm_triggered, evidence_id, summary,
                    was_offline_at_detection, firebase_status, telegram_status,
                    notification_status, retryable, firestore_status_synced
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?, ?, 1)
                """,
                (
                    eid,
                    ts,
                    iso_ts,
                    epoch,
                    date_part,
                    detection_type,
                    1 if confirmed else 0,
                    1 if system_armed else 0,
                    member_id,
                    member_name,
                    confidence,
                    camera,
                    cam_name,
                    cam_loc,
                    1 if alarm_triggered else 0,
                    evidence_id,
                    summary,
                    was_offline,
                    initial_telegram_status,
                    initial_notif_status,
                    initial_retryable,
                ),
            )

            if evidence_record:
                conn.execute(
                    """
                    INSERT INTO evidence (
                        id, event_id, file_path, captured_at, captured_epoch, date,
                        type, camera, confidence, file_size_kb, resolution
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        evidence_record["id"],
                        eid,
                        str(evidence_record["file_path"]),
                        ts,
                        epoch,
                        date_part,
                        detection_type,
                        camera,
                        int(confidence or 0),
                        int(evidence_record.get("file_size_kb", 0)),
                        str(evidence_record.get("resolution", "640×480")),
                    ),
                )

            conn.execute(
                """
                INSERT OR IGNORE INTO sync_queue
                (event_id, channel, status, attempts, next_retry_epoch, created_at, updated_at)
                VALUES (?, 'firebase', 'pending', 0, 0, ?, ?)
                """,
                (eid, ts, ts),
            )

            if needs_telegram:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO sync_queue
                    (event_id, channel, status, attempts, next_retry_epoch, created_at, updated_at)
                    VALUES (?, 'telegram', 'pending', 0, 0, ?, ?)
                    """,
                    (eid, ts, ts),
                )

            if member_id and detection_type == "known":
                conn.execute(
                    "UPDATE members SET last_seen_at = ? WHERE id = ?",
                    (ts, member_id),
                )

        event = self.get_event(eid)
        if not event:
            raise RuntimeError("Event persistence failed")
        return event

    def _row_to_event(self, r: sqlite3.Row) -> dict[str, Any]:
        cols = r.keys()
        cam_name, cam_loc = split_camera_name_location(r["camera"])
        return {
            "id": r["id"],
            "time": r["detected_at"],
            "detectedIso": (r["detected_iso"] if "detected_iso" in cols and r["detected_iso"] else f"{r['detected_at'].replace(' ', 'T')}+05:30"),
            "detectedEpoch": r["detected_epoch"],
            "date": r["date"],
            "type": r["type"],
            "confirmed": bool(r["confirmed"]) if "confirmed" in cols else True,
            "systemArmed": bool(r["system_armed"]) if "system_armed" in cols else True,
            "memberId": r["member_id"],
            "member": r["member_name"],
            "confidence": r["confidence"],
            "camera": r["camera"],
            "cameraName": r["camera_name"] if ("camera_name" in cols and r["camera_name"]) else cam_name,
            "cameraLocation": r["camera_location"] if ("camera_location" in cols and r["camera_location"]) else cam_loc,
            "alarm": bool(r["alarm_triggered"]),
            "evidence": r["evidence_id"] is not None,
            "evidenceId": r["evidence_id"],
            "wasOfflineAtDetection": bool(r["was_offline_at_detection"]),
            "firebase": r["firebase_status"],
            "firebaseSyncedAt": r["firebase_synced_at"],
            "firebaseAttempts": r["firebase_attempts"],
            "firebaseError": r["firebase_error"],
            "telegram": r["telegram_status"],
            "telegramSentAt": r["telegram_sent_at"],
            "telegramAttempts": r["telegram_attempts"],
            "telegramError": r["telegram_error"],
            "notificationStatus": r["notification_status"] if "notification_status" in cols else "pending",
            "telegramMessageId": r["telegram_message_id"] if "telegram_message_id" in cols else None,
            "notifiedAt": r["notified_at"] if "notified_at" in cols else None,
            "retryable": bool(r["retryable"]) if "retryable" in cols else True,
            "firestoreStatusSynced": bool(r["firestore_status_synced"]) if "firestore_status_synced" in cols else True,
            "summary": r["summary"],
        }

    def get_event(self, event_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            r = conn.execute("SELECT * FROM events WHERE id = ?", (event_id,)).fetchone()
        return self._row_to_event(r) if r else None

    def list_events(
        self,
        *,
        search: str = "",
        detection_type: str = "",
        date: str = "",
        page: int = 1,
        page_size: int = 50,
    ) -> dict[str, Any]:
        clauses: list[str] = []
        params: list[Any] = []

        if detection_type and detection_type != "all":
            clauses.append("type = ?")
            params.append(detection_type)
        if date and date != "all":
            clauses.append("date = ?")
            params.append(date)
        if search.strip():
            q = f"%{search.strip().lower()}%"
            clauses.append(
                "(LOWER(id) LIKE ? OR LOWER(COALESCE(member_name, '')) LIKE ? OR LOWER(summary) LIKE ?)"
            )
            params.extend([q, q, q])

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        offset = max(0, (page - 1) * page_size)

        with self.connect() as conn:
            total_row = conn.execute(
                f"SELECT COUNT(*) AS c FROM events {where_sql}", params
            ).fetchone()
            total = int(total_row["c"]) if total_row else 0
            rows = conn.execute(
                f"SELECT * FROM events {where_sql} ORDER BY detected_epoch DESC LIMIT ? OFFSET ?",
                [*params, page_size, offset],
            ).fetchall()

        return {"items": [self._row_to_event(r) for r in rows], "total": total}

    # ---------- Persistent Concurrent Lock & Independent Sync Queue ----------
    def fetch_due_queue_items(self, channel: str, limit: int = 25) -> list[dict[str, Any]]:
        now_ep = time.time()
        with self.connect() as conn:
            if channel == "telegram":
                rows = conn.execute(
                    """
                    SELECT q.id AS queue_id, q.event_id, q.channel, q.attempts, e.*
                    FROM sync_queue q
                    JOIN events e ON e.id = q.event_id
                    WHERE q.channel = 'telegram'
                      AND q.status IN ('pending', 'failed')
                      AND q.next_retry_epoch <= ?
                      AND e.firebase_status = 'synced'
                      AND e.retryable = 1
                      AND e.notification_status IN ('pending', 'failed')
                    ORDER BY e.detected_epoch ASC
                    LIMIT ?
                    """,
                    (now_ep, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT q.id AS queue_id, q.event_id, q.channel, q.attempts, e.*
                    FROM sync_queue q
                    JOIN events e ON e.id = q.event_id
                    WHERE q.channel = ?
                      AND q.status IN ('pending', 'failed')
                      AND q.next_retry_epoch <= ?
                    ORDER BY e.detected_epoch ASC
                    LIMIT ?
                    """,
                    (channel, now_ep, limit),
                ).fetchall()
        items: list[dict[str, Any]] = []
        for r in rows:
            ev = self._row_to_event(r)
            ev["queueId"] = r["queue_id"]
            ev["queueAttempts"] = r["attempts"]
            items.append(ev)
        return items

    def fetch_events_needing_firestore_status_patch(self, limit: int = 20) -> list[dict[str, Any]]:
        """
        Rule 7: If Telegram succeeded (`notification_status='sent'`) but Firestore status update
        failed, return those events so ONLY the Firestore status update is retried!
        """
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM events
                WHERE notification_status = 'sent'
                  AND firestore_status_synced = 0
                ORDER BY detected_epoch ASC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [self._row_to_event(r) for r in rows]

    def mark_firestore_status_patched(self, event_id: str) -> None:
        with self._write_lock, self.connect() as conn:
            conn.execute(
                "UPDATE events SET firestore_status_synced = 1 WHERE id = ?",
                (event_id,),
            )

    def try_acquire_notification_lock(self, event_id: str, stale_after_sec: float = 45.0) -> bool:
        """
        Persistent SQLite state lock preventing concurrent processing of the same event
        by the Python Firestore `on_snapshot` listener and the retry worker.
        """
        now_ep = time.time()
        stale_cutoff = now_ep - stale_after_sec
        with self._write_lock, self.connect() as conn:
            dedupe = conn.execute(
                "SELECT 1 FROM notification_dedupe WHERE event_id = ?", (event_id,)
            ).fetchone()
            if dedupe:
                return False

            cur = conn.execute(
                """
                UPDATE events
                SET notification_status = 'processing',
                    processing_lock_epoch = ?
                WHERE id = ?
                  AND retryable = 1
                  AND (
                      notification_status IN ('pending', 'failed')
                      OR (notification_status = 'processing' AND processing_lock_epoch < ?)
                  )
                """,
                (now_ep, event_id, stale_cutoff),
            )
            return cur.rowcount == 1

    def record_n8n_notification_outcome(
        self,
        event_id: str,
        *,
        notification_status: str,
        telegram_message_id: str | None = None,
        notified_at: str | None = None,
        retryable: bool = True,
        error_message: str | None = None,
        stay_pending_offline: bool = False,
        firestore_status_synced: bool = True,
        was_delayed: bool = False,
    ) -> None:
        ts = now_local_str()
        notif_ts = notified_at or now_iso_str()

        with self._write_lock, self.connect() as conn:
            if notification_status == "sent":
                conn.execute(
                    """
                    INSERT OR REPLACE INTO notification_dedupe
                    (event_id, dispatched_at, via, was_delayed, telegram_message_id)
                    VALUES (?, ?, 'n8n', ?, ?)
                    """,
                    (event_id, notif_ts, 1 if was_delayed else 0, telegram_message_id),
                )
                conn.execute(
                    """
                    UPDATE events
                    SET telegram_status = 'synced',
                        telegram_sent_at = ?,
                        telegram_attempts = telegram_attempts + 1,
                        telegram_error = NULL,
                        notification_status = 'sent',
                        telegram_message_id = ?,
                        notified_at = ?,
                        retryable = 0,
                        firestore_status_synced = ?,
                        processing_lock_epoch = 0
                    WHERE id = ?
                    """,
                    (ts, telegram_message_id, notif_ts, 1 if firestore_status_synced else 0, event_id),
                )
                conn.execute(
                    """
                    UPDATE sync_queue
                    SET status = 'synced', last_error = NULL, updated_at = ?
                    WHERE event_id = ? AND channel = 'telegram'
                    """,
                    (ts, event_id),
                )
                return

            if notification_status == "skipped":
                conn.execute(
                    """
                    UPDATE events
                    SET telegram_status = 'synced',
                        telegram_error = NULL,
                        notification_status = 'skipped',
                        retryable = 0,
                        processing_lock_epoch = 0
                    WHERE id = ?
                    """,
                    (event_id,),
                )
                conn.execute(
                    """
                    UPDATE sync_queue
                    SET status = 'synced', last_error = NULL, updated_at = ?
                    WHERE event_id = ? AND channel = 'telegram'
                    """,
                    (ts, event_id),
                )
                return

            if notification_status == "delivery_unknown" or not retryable:
                msg = (
                    error_message
                    or "Delivery outcome uncertain — automatic retry disabled to prevent duplicate Telegram alert"
                )
                conn.execute(
                    """
                    UPDATE events
                    SET telegram_status = 'failed',
                        telegram_attempts = telegram_attempts + 1,
                        telegram_error = ?,
                        notification_status = ?,
                        retryable = 0,
                        processing_lock_epoch = 0
                    WHERE id = ?
                    """,
                    (msg[:400], notification_status, event_id),
                )
                conn.execute(
                    """
                    UPDATE sync_queue
                    SET status = 'failed',
                        attempts = attempts + 1,
                        last_error = ?,
                        updated_at = ?
                    WHERE event_id = ? AND channel = 'telegram'
                    """,
                    (msg[:400], ts, event_id),
                )
                return

            # Retryable failure or offline wait
            q_row = conn.execute(
                "SELECT attempts FROM sync_queue WHERE event_id = ? AND channel = 'telegram'",
                (event_id,),
            ).fetchone()
            attempts = (int(q_row["attempts"]) if q_row else 0) + 1
            delay = min(300.0, 15.0 * (1.6 ** min(attempts - 1, 5)))
            next_ep = time.time() + delay
            ui_status = "pending" if stay_pending_offline else "failed"
            notif_state = "pending" if stay_pending_offline else "failed"
            msg = (error_message or "Telegram delivery failed")[:400]

            conn.execute(
                """
                UPDATE events
                SET telegram_status = ?,
                    telegram_attempts = ?,
                    telegram_error = ?,
                    notification_status = ?,
                    retryable = 1,
                    processing_lock_epoch = 0
                WHERE id = ?
                """,
                (ui_status, attempts, msg, notif_state, event_id),
            )
            conn.execute(
                """
                UPDATE sync_queue
                SET status = ?,
                    attempts = ?,
                    next_retry_epoch = ?,
                    last_error = ?,
                    updated_at = ?
                WHERE event_id = ? AND channel = 'telegram'
                """,
                (ui_status, attempts, next_ep, msg, ts, event_id),
            )

    def reconcile_sent_from_firestore(
        self,
        event_id: str,
        telegram_message_id: str | None = None,
        notified_at: str | None = None,
    ) -> None:
        """Recovers `sent` notification status from Firestore into SQLite without re-sending."""
        ev = self.get_event(event_id)
        if not ev or ev["notificationStatus"] == "sent":
            return
        self.record_n8n_notification_outcome(
            event_id,
            notification_status="sent",
            telegram_message_id=telegram_message_id,
            notified_at=notified_at,
            retryable=False,
            firestore_status_synced=True,
            was_delayed=bool(ev["wasOfflineAtDetection"]),
        )

    def mark_channel_synced(self, event_id: str, channel: str) -> None:
        ts = now_local_str()
        with self._write_lock, self.connect() as conn:
            conn.execute(
                """
                UPDATE sync_queue
                SET status = 'synced', last_error = NULL, updated_at = ?
                WHERE event_id = ? AND channel = ?
                """,
                (ts, event_id, channel),
            )
            if channel == "firebase":
                conn.execute(
                    """
                    UPDATE events
                    SET firebase_status = 'synced',
                        firebase_synced_at = ?,
                        firebase_attempts = firebase_attempts + 1,
                        firebase_error = NULL
                    WHERE id = ?
                    """,
                    (ts, event_id),
                )
            elif channel == "telegram":
                conn.execute(
                    """
                    UPDATE events
                    SET telegram_status = 'synced',
                        telegram_sent_at = ?,
                        telegram_attempts = telegram_attempts + 1,
                        telegram_error = NULL,
                        notification_status = 'sent',
                        retryable = 0,
                        processing_lock_epoch = 0
                    WHERE id = ?
                    """,
                    (ts, event_id),
                )

    def mark_channel_retry_or_failed(
        self,
        event_id: str,
        channel: str,
        error_msg: str,
        *,
        stay_pending: bool,
        base_backoff_sec: float = 15.0,
    ) -> None:
        if channel == "telegram":
            self.record_n8n_notification_outcome(
                event_id,
                notification_status="pending" if stay_pending else "failed",
                retryable=True,
                error_message=error_msg,
                stay_pending_offline=stay_pending,
            )
            return

        ts = now_local_str()
        new_status = "pending" if stay_pending else "failed"
        with self._write_lock, self.connect() as conn:
            q_row = conn.execute(
                "SELECT attempts FROM sync_queue WHERE event_id = ? AND channel = ?",
                (event_id, channel),
            ).fetchone()
            attempts = (int(q_row["attempts"]) if q_row else 0) + 1
            delay = min(300.0, base_backoff_sec * (1.6 ** min(attempts - 1, 5)))
            next_ep = time.time() + delay

            conn.execute(
                """
                UPDATE sync_queue
                SET status = ?, attempts = ?, next_retry_epoch = ?, last_error = ?, updated_at = ?
                WHERE event_id = ? AND channel = ?
                """,
                (new_status, attempts, next_ep, error_msg[:400], ts, event_id, channel),
            )
            conn.execute(
                """
                UPDATE events
                SET firebase_status = ?, firebase_attempts = ?, firebase_error = ?
                WHERE id = ?
                """,
                (new_status, attempts, error_msg[:400], event_id),
            )

    def reset_retry_for_event(self, event_id: str) -> bool:
        ts = now_local_str()
        with self._write_lock, self.connect() as conn:
            ev = conn.execute("SELECT * FROM events WHERE id = ?", (event_id,)).fetchone()
            if not ev:
                return False
            if ev["firebase_status"] != "synced":
                conn.execute(
                    """
                    INSERT INTO sync_queue (event_id, channel, status, attempts, next_retry_epoch, created_at, updated_at)
                    VALUES (?, 'firebase', 'pending', 0, 0, ?, ?)
                    ON CONFLICT(event_id, channel) DO UPDATE SET status='pending', next_retry_epoch=0, updated_at=excluded.updated_at
                    """,
                    (event_id, ts, ts),
                )
                conn.execute(
                    "UPDATE events SET firebase_status = 'pending' WHERE id = ?", (event_id,)
                )
            # Never resend already-sent events! Explicit manual retry is allowed for failed/pending.
            if ev["notification_status"] not in ("sent", "skipped") and ev["telegram_status"] != "synced":
                conn.execute(
                    """
                    INSERT INTO sync_queue (event_id, channel, status, attempts, next_retry_epoch, created_at, updated_at)
                    VALUES (?, 'telegram', 'pending', 0, 0, ?, ?)
                    ON CONFLICT(event_id, channel) DO UPDATE SET status='pending', next_retry_epoch=0, updated_at=excluded.updated_at
                    """,
                    (event_id, ts, ts),
                )
                conn.execute(
                    """
                    UPDATE events
                    SET telegram_status = 'pending',
                        notification_status = 'pending',
                        retryable = 1,
                        processing_lock_epoch = 0
                    WHERE id = ?
                    """,
                    (event_id,),
                )
        return True

    def reset_all_pending_and_failed(self) -> int:
        ts = now_local_str()
        with self._write_lock, self.connect() as conn:
            # Only reset retryable events (never auto-retry `delivery_unknown` or `sent`)
            cur = conn.execute(
                """
                UPDATE sync_queue
                SET next_retry_epoch = 0, status = 'pending', updated_at = ?
                WHERE status IN ('pending', 'failed')
                  AND (
                      channel = 'firebase'
                      OR event_id IN (
                          SELECT id FROM events WHERE retryable = 1 AND notification_status IN ('pending', 'failed')
                      )
                  )
                """,
                (ts,),
            )
            return cur.rowcount

    def is_notification_already_sent(self, event_id: str) -> bool:
        with self.connect() as conn:
            dedupe = conn.execute(
                "SELECT 1 FROM notification_dedupe WHERE event_id = ?", (event_id,)
            ).fetchone()
            if dedupe:
                return True
            ev = conn.execute(
                "SELECT telegram_status, notification_status FROM events WHERE id = ?",
                (event_id,),
            ).fetchone()
            if not ev:
                return False
            return ev["notification_status"] in ("sent", "skipped") or ev["telegram_status"] == "synced"

    # ---------- Evidence Gallery ----------
    def list_evidence(self, date: str = "") -> list[dict[str, Any]]:
        retention_days = int(self.get_settings()["storage"].get("retentionDays", 30))
        now_ep = time.time()
        with self.connect() as conn:
            if date and date != "all":
                rows = conn.execute(
                    "SELECT * FROM evidence WHERE date = ? ORDER BY captured_epoch DESC",
                    (date,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM evidence ORDER BY captured_epoch DESC"
                ).fetchall()
        items: list[dict[str, Any]] = []
        for r in rows:
            age_days = int((now_ep - float(r["captured_epoch"])) / 86400)
            items.append(
                {
                    "id": r["id"],
                    "eventId": r["event_id"],
                    "time": r["captured_at"],
                    "date": r["date"],
                    "type": r["type"],
                    "camera": r["camera"],
                    "confidence": r["confidence"],
                    "fileSizeKb": r["file_size_kb"],
                    "resolution": r["resolution"],
                    "retentionDaysLeft": max(0, retention_days - age_days),
                }
            )
        return items

    def get_evidence_row(self, evidence_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            r = conn.execute("SELECT * FROM evidence WHERE id = ?", (evidence_id,)).fetchone()
        return dict(r) if r else None

    def delete_evidence(self, evidence_id: str) -> bool:
        row = self.get_evidence_row(evidence_id)
        if not row:
            return False
        fpath = Path(row["file_path"])
        if fpath.exists():
            fpath.unlink(missing_ok=True)
        with self._write_lock, self.connect() as conn:
            conn.execute("DELETE FROM evidence WHERE id = ?", (evidence_id,))
            conn.execute(
                "UPDATE events SET evidence_id = NULL WHERE evidence_id = ?", (evidence_id,)
            )
        return True

    def purge_expired_evidence(self) -> int:
        retention_days = int(self.get_settings()["storage"].get("retentionDays", 30))
        cutoff = time.time() - (retention_days * 86400)
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT id, file_path FROM evidence WHERE captured_epoch < ?", (cutoff,)
            ).fetchall()
        removed = 0
        for r in rows:
            if self.delete_evidence(r["id"]):
                removed += 1
        return removed

    # ---------- Notifications Feed ----------
    def list_notifications(self, limit: int = 60) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM events ORDER BY detected_epoch DESC LIMIT ?", (limit,)
            ).fetchall()
        items: list[dict[str, Any]] = []
        for r in rows:
            ev_type = r["type"]
            delayed_tag = " [Delayed Offline Event]" if r["was_offline_at_detection"] else ""
            if ev_type == "unknown":
                msg = f"Unknown person confirmed at {r['camera']} — local alarm activated{delayed_tag}"
            elif ev_type == "uncertain":
                msg = f"Uncertain recognition at {r['camera']} — Telegram skipped by policy"
            elif ev_type == "known":
                msg = f"{r['member_name'] or 'Family member'} recognised at {r['camera']} — Telegram skipped"
            else:
                msg = f"Monitoring event recorded at {r['camera']}"

            err = r["telegram_error"] or r["firebase_error"]
            if not err and (r["firebase_status"] == "pending" or r["telegram_status"] == "pending"):
                err = "Queued locally in SQLite — will sync automatically when online"

            items.append(
                {
                    "id": f"N-{r['id']}",
                    "eventId": r["id"],
                    "message": msg,
                    "time": r["detected_at"],
                    "firebase": r["firebase_status"],
                    "telegram": r["telegram_status"],
                    "notificationStatus": r["notification_status"],
                    "telegramMessageId": r["telegram_message_id"],
                    "level": "alert" if ev_type == "unknown" else "info",
                    "retryCount": max(int(r["firebase_attempts"]), int(r["telegram_attempts"])),
                    "wasOffline": bool(r["was_offline_at_detection"]),
                    "errorReason": err,
                }
            )
        return items

    # ---------- Analytics & Dashboard Metrics ----------
    def dashboard_stats(self) -> dict[str, Any]:
        today = today_str()
        with self.connect() as conn:
            members_total = int(conn.execute("SELECT COUNT(*) AS c FROM members").fetchone()["c"])
            members_enrolled = int(
                conn.execute(
                    "SELECT COUNT(*) AS c FROM members WHERE status = 'active'"
                ).fetchone()["c"]
            )
            known_today = int(
                conn.execute(
                    "SELECT COUNT(*) AS c FROM events WHERE date = ? AND type = 'known'",
                    (today,),
                ).fetchone()["c"]
            )
            unknown_today = int(
                conn.execute(
                    "SELECT COUNT(*) AS c FROM events WHERE date = ? AND type = 'unknown'",
                    (today,),
                ).fetchone()["c"]
            )
            alerts_today = int(
                conn.execute(
                    "SELECT COUNT(*) AS c FROM events WHERE date = ? AND type IN ('unknown', 'uncertain')",
                    (today,),
                ).fetchone()["c"]
            )
            pending_queue = int(
                conn.execute(
                    "SELECT COUNT(*) AS c FROM sync_queue WHERE status IN ('pending', 'failed')"
                ).fetchone()["c"]
            )
            recent_rows = conn.execute(
                "SELECT * FROM events ORDER BY detected_epoch DESC LIMIT 8"
            ).fetchall()

        return {
            "registeredMembers": members_total,
            "enrolledMembers": members_enrolled,
            "knownToday": known_today,
            "unknownToday": unknown_today,
            "alertsToday": alerts_today,
            "pendingQueueCount": pending_queue,
            "recentEvents": [self._row_to_event(r) for r in recent_rows],
        }

    def analytics_summary(self) -> dict[str, Any]:
        now = datetime.now()
        daily: list[dict[str, Any]] = []
        with self.connect() as conn:
            for offset in range(6, -1, -1):
                day_dt = now - timedelta(days=offset)
                d_str = day_dt.strftime("%Y-%m-%d")
                label = day_dt.strftime("%a")
                known_c = int(
                    conn.execute(
                        "SELECT COUNT(*) AS c FROM events WHERE date = ? AND type = 'known'",
                        (d_str,),
                    ).fetchone()["c"]
                )
                unknown_c = int(
                    conn.execute(
                        "SELECT COUNT(*) AS c FROM events WHERE date = ? AND type IN ('unknown', 'uncertain')",
                        (d_str,),
                    ).fetchone()["c"]
                )
                daily.append({"day": label, "date": d_str, "known": known_c, "unknown": unknown_c})

            weekly: list[dict[str, Any]] = []
            for w_off in range(5, -1, -1):
                start_dt = (now - timedelta(days=(w_off * 7) + 6)).strftime("%Y-%m-%d")
                end_dt = (now - timedelta(days=w_off * 7)).strftime("%Y-%m-%d")
                iso_week = (now - timedelta(days=w_off * 7)).isocalendar()[1]
                cnt = int(
                    conn.execute(
                        "SELECT COUNT(*) AS c FROM events WHERE date BETWEEN ? AND ?",
                        (start_dt, end_dt),
                    ).fetchone()["c"]
                )
                weekly.append({"week": f"W{iso_week:02d}", "detections": cnt})

            hourly: list[dict[str, Any]] = []
            for bucket in range(0, 24, 2):
                h1 = f"{bucket:02d}"
                h2 = f"{bucket + 1:02d}"
                cnt = int(
                    conn.execute(
                        """
                        SELECT COUNT(*) AS c FROM events
                        WHERE type IN ('unknown', 'uncertain')
                          AND substr(detected_at, 12, 2) IN (?, ?)
                        """,
                        (h1, h2),
                    ).fetchone()["c"]
                )
                hourly.append({"hour": f"{h1}:00", "alerts": cnt})

            fb_delivered = int(
                conn.execute(
                    "SELECT COUNT(*) AS c FROM events WHERE firebase_status = 'synced'"
                ).fetchone()["c"]
            )
            fb_queued = int(
                conn.execute(
                    "SELECT COUNT(*) AS c FROM events WHERE firebase_status = 'pending'"
                ).fetchone()["c"]
            )
            fb_failed = int(
                conn.execute(
                    "SELECT COUNT(*) AS c FROM events WHERE firebase_status = 'failed'"
                ).fetchone()["c"]
            )

            tg_delivered = int(
                conn.execute(
                    "SELECT COUNT(*) AS c FROM events WHERE type = 'unknown' AND confirmed = 1 AND system_armed = 1 AND telegram_status = 'synced'"
                ).fetchone()["c"]
            )
            tg_queued = int(
                conn.execute(
                    "SELECT COUNT(*) AS c FROM events WHERE type = 'unknown' AND confirmed = 1 AND system_armed = 1 AND telegram_status = 'pending'"
                ).fetchone()["c"]
            )
            tg_failed = int(
                conn.execute(
                    "SELECT COUNT(*) AS c FROM events WHERE type = 'unknown' AND confirmed = 1 AND system_armed = 1 AND telegram_status = 'failed'"
                ).fetchone()["c"]
            )

        return {
            "daily": daily,
            "weekly": weekly,
            "hourlyAlerts": hourly,
            "delivery": {
                "firebase": {"delivered": fb_delivered, "queued": fb_queued, "failed": fb_failed},
                "telegram": {"delivered": tg_delivered, "queued": tg_queued, "failed": tg_failed},
            },
        }
