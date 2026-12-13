from __future__ import annotations

import logging
import socket
import threading
import time
from typing import Any

import requests

from .config import AppConfig
from .database import SentinelDatabase, now_iso_str, now_local_str, split_camera_name_location

logger = logging.getLogger("sentinelcore.sync")


def check_internet_available(timeout: float = 2.0) -> bool:
    """Fast non-blocking socket probe to verify external internet reachability."""
    targets = [("firestore.googleapis.com", 443), ("8.8.8.8", 53), ("1.1.1.1", 53)]
    for host, port in targets:
        try:
            with socket.create_connection((host, port), timeout=timeout):
                return True
        except OSError:
            continue
    return False


def _to_firestore_fields(doc: dict[str, Any]) -> dict[str, Any]:
    """Converts a flat Python metadata dict into Firestore REST API Value objects."""
    fields: dict[str, Any] = {}
    for k, v in doc.items():
        if v is None:
            fields[k] = {"nullValue": None}
        elif isinstance(v, bool):
            fields[k] = {"booleanValue": v}
        elif isinstance(v, int):
            fields[k] = {"integerValue": str(v)}
        elif isinstance(v, float):
            fields[k] = {"doubleValue": v}
        else:
            fields[k] = {"stringValue": str(v)}
    return {"fields": fields}


def _from_firestore_fields(raw_doc: dict[str, Any]) -> dict[str, Any]:
    fields = raw_doc.get("fields", {})
    out: dict[str, Any] = {}
    for k, wrapper in fields.items():
        if "stringValue" in wrapper:
            out[k] = wrapper["stringValue"]
        elif "booleanValue" in wrapper:
            out[k] = bool(wrapper["booleanValue"])
        elif "integerValue" in wrapper:
            out[k] = int(wrapper["integerValue"])
        elif "doubleValue" in wrapper:
            out[k] = float(wrapper["doubleValue"])
        elif "nullValue" in wrapper:
            out[k] = None
    return out


def build_privacy_safe_metadata(event: dict[str, Any], _system_name: str = "") -> dict[str, Any]:
    """
    Produces the exact Firestore `security_events/{event_id}` schema expected by n8n:
      - event_id, detection_type, confirmed, system_armed, camera_name, camera_location,
        detected_at (original ISO-8601 timestamp — never replaced!), alarm_activated,
        evidence_saved, offline_event, notification_status.
    No family member photographs, evidence JPEGs, or facial embeddings are ever included.
    """
    cam_combined = str(event.get("camera", "CAM 01 · Main Entrance"))
    fallback_name, fallback_loc = split_camera_name_location(cam_combined)
    cam_name = str(event.get("cameraName") or fallback_name)
    cam_loc = str(event.get("cameraLocation") or fallback_loc)

    det_type = str(event["type"])
    confirmed = bool(event.get("confirmed", det_type in ("unknown", "known")))
    system_armed = bool(event.get("systemArmed", True))
    offline_event = bool(event.get("wasOfflineAtDetection", False))

    raw_notif = str(event.get("notificationStatus", ""))
    if raw_notif in ("sent", "skipped", "failed", "delivery_unknown", "pending"):
        notif_status = raw_notif
    elif det_type == "unknown" and confirmed and system_armed:
        notif_status = "pending"
    else:
        notif_status = "skipped"

    detected_iso = str(event.get("detectedIso") or "")
    if not detected_iso:
        raw_time = str(event["time"])
        detected_iso = raw_time if "T" in raw_time else f"{raw_time.replace(' ', 'T')}+05:30"

    doc: dict[str, Any] = {
        "event_id": str(event["id"]),
        "detection_type": det_type,
        "confirmed": confirmed,
        "system_armed": system_armed,
        "camera_name": cam_name,
        "camera_location": cam_loc,
        "detected_at": detected_iso,
        "alarm_activated": bool(event.get("alarm", False)),
        "evidence_saved": bool(event.get("evidence", False)),
        "offline_event": offline_event,
        "notification_status": notif_status,
    }
    if event.get("notifiedAt"):
        doc["notified_at"] = str(event["notifiedAt"])
    if event.get("telegramMessageId"):
        doc["telegram_message_id"] = str(event["telegramMessageId"])
    return doc


class FirebaseFirestoreClient:
    """
    Handles Firebase Cloud Firestore `security_events` reads/writes and native Python
    `on_snapshot()` real-time listener via Firebase Admin SDK (with REST fallback).
    """

    def __init__(self, config: AppConfig) -> None:
        self.config = config
        self._admin_app: Any = None
        self._admin_db: Any = None
        self._admin_rtdb: Any = None
        self._snapshot_unsub: Any = None
        self._rtdb_listener: Any = None
        self._init_admin_sdk_if_configured()

    def _init_admin_sdk_if_configured(self) -> None:
        sa_path = self.config.firebase_service_account_path.strip()
        if not sa_path:
            return
        try:
            import firebase_admin  # type: ignore[import-not-found]
            from firebase_admin import credentials, db as rtdb_mod, firestore  # type: ignore[import-not-found]

            if not firebase_admin._apps:
                cred = credentials.Certificate(sa_path)
                self._admin_app = firebase_admin.initialize_app(
                    cred,
                    {
                        "projectId": self.config.firebase_project_id,
                        "databaseURL": self.config.firebase_database_url or None,
                    },
                )
            else:
                self._admin_app = firebase_admin.get_app()

            try:
                self._admin_db = firestore.client()
            except Exception as fs_exc:
                logger.warning("Firestore Admin client init note: %s", fs_exc)

            if self.config.firebase_database_url:
                self._admin_rtdb = rtdb_mod
        except Exception as exc:
            logger.warning("Firebase Admin SDK init skipped (%s); falling back to REST API.", exc)

    @property
    def is_configured(self) -> bool:
        if self._admin_app is not None or self._admin_db is not None:
            return True
        return bool(self.config.firebase_project_id or self.config.firebase_database_url)

    def _firestore_doc_url(self, event_id: str) -> str:
        base = (
            f"https://firestore.googleapis.com/v1/projects/{self.config.firebase_project_id}"
            f"/databases/(default)/documents/security_events/{event_id}"
        )
        if self.config.firebase_api_key:
            return f"{base}?key={self.config.firebase_api_key}"
        return base

    def _firestore_collection_url(self) -> str:
        base = (
            f"https://firestore.googleapis.com/v1/projects/{self.config.firebase_project_id}"
            f"/databases/(default)/documents/security_events?pageSize=20"
        )
        if self.config.firebase_api_key:
            return f"{base}&key={self.config.firebase_api_key}"
        return base

    def get_event_document(self, event_id: str) -> dict[str, Any] | None:
        if self._admin_db is not None:
            try:
                snap = self._admin_db.collection("security_events").document(event_id).get()
                if snap.exists:
                    return snap.to_dict() or None
            except Exception:
                return None
        if self.config.firebase_project_id:
            try:
                resp = requests.get(self._firestore_doc_url(event_id), timeout=5.0)
                if resp.status_code == 200:
                    return _from_firestore_fields(resp.json())
            except requests.RequestException:
                pass
        return None

    def push_event_metadata(self, metadata: dict[str, Any]) -> dict[str, Any]:
        """
        Writes event metadata to Firestore `security_events/{event_id}`.
        Never overwrites an already-`sent` document in Firestore back to `pending`.
        Returns the effective document state (including recovered `sent` state if already notified).
        """
        if not self.is_configured:
            raise RuntimeError("Firebase project/database URL is not configured")
        event_id = str(metadata["event_id"])

        existing = self.get_event_document(event_id)
        payload = dict(metadata)
        if existing and existing.get("notification_status") == "sent":
            payload["notification_status"] = "sent"
            if existing.get("notified_at"):
                payload["notified_at"] = existing["notified_at"]
            if existing.get("telegram_message_id") is not None:
                payload["telegram_message_id"] = existing["telegram_message_id"]

        if self._admin_app is not None:
            wrote_any = False
            admin_errors: list[str] = []
            if self._admin_db is not None:
                try:
                    self._admin_db.collection("security_events").document(event_id).set(
                        payload, merge=True
                    )
                    wrote_any = True
                except Exception as exc:
                    admin_errors.append(f"Firestore Admin: {exc}")
            if self._admin_rtdb is not None:
                try:
                    self._admin_rtdb.reference(f"security_events/{event_id}").update(payload)
                    wrote_any = True
                except Exception as exc:
                    admin_errors.append(f"RTDB Admin: {exc}")
            if not wrote_any:
                raise RuntimeError("; ".join(admin_errors) or "Firebase Admin write failed")
            return payload

        firestore_ok = False
        rtdb_ok = False
        errors: list[str] = []

        if self.config.firebase_project_id:
            try:
                resp = requests.patch(
                    self._firestore_doc_url(event_id),
                    json=_to_firestore_fields(payload),
                    timeout=6.0,
                )
                if resp.status_code < 400:
                    firestore_ok = True
                else:
                    errors.append(f"Firestore HTTP {resp.status_code}")
            except requests.RequestException as exc:
                errors.append(f"Firestore {exc.__class__.__name__}")

        if self.config.firebase_database_url:
            try:
                rtdb_url = f"{self.config.firebase_database_url}/security_events/{event_id}.json"
                rtdb_resp = requests.patch(rtdb_url, json=payload, timeout=5.0)
                if rtdb_resp.status_code < 400:
                    rtdb_ok = True
                else:
                    errors.append(f"RTDB HTTP {rtdb_resp.status_code}")
            except requests.RequestException as exc:
                errors.append(f"RTDB {exc.__class__.__name__}")

        if not firestore_ok and not rtdb_ok:
            raise RuntimeError("; ".join(errors) or "Firebase write failed")
        return payload

    def patch_notification_status(
        self,
        event_id: str,
        *,
        notification_status: str,
        notified_at: str | None = None,
        telegram_message_id: str | None = None,
    ) -> None:
        """
        Updates ONLY `notification_status`, `notified_at`, and `telegram_message_id` on the
        Firestore `security_events/{event_id}` document while preserving all existing fields.
        """
        patch: dict[str, Any] = {"notification_status": notification_status}
        if notified_at:
            patch["notified_at"] = notified_at
        if telegram_message_id is not None:
            patch["telegram_message_id"] = telegram_message_id

        if self._admin_db is not None:
            self._admin_db.collection("security_events").document(event_id).set(patch, merge=True)
            if self._admin_rtdb is not None:
                try:
                    self._admin_rtdb.reference(f"security_events/{event_id}").update(patch)
                except Exception:
                    pass
            return

        if self.config.firebase_project_id:
            masks = "&".join(f"updateMask.fieldPaths={k}" for k in patch)
            base_url = self._firestore_doc_url(event_id)
            sep = "&" if "?" in base_url else "?"
            resp = requests.patch(
                f"{base_url}{sep}{masks}",
                json=_to_firestore_fields(patch),
                timeout=6.0,
            )
            if resp.status_code >= 400:
                raise RuntimeError(f"Firestore status patch HTTP {resp.status_code}")

    def fetch_recent_pending_intrusion_docs(self) -> list[dict[str, Any]]:
        if not self.is_configured:
            return []
        if self._admin_db is not None:
            try:
                from google.cloud.firestore_v1.base_query import FieldFilter  # type: ignore[import-not-found]

                snaps = (
                    self._admin_db.collection("security_events")
                    .where(filter=FieldFilter("notification_status", "==", "pending"))
                    .limit(20)
                    .stream()
                )
                return [s.to_dict() for s in snaps if s.exists]
            except Exception:
                return []

        if self.config.firebase_project_id:
            try:
                resp = requests.get(self._firestore_collection_url(), timeout=5.0)
                if resp.status_code < 400:
                    docs = [_from_firestore_fields(d) for d in resp.json().get("documents", [])]
                    return [d for d in docs if d.get("notification_status") == "pending"]
            except requests.RequestException:
                pass
        return []

    def start_native_snapshot_listener(self, on_pending_doc: Any) -> bool:
        """
        Attaches native Python `on_snapshot()` listener on Firestore `security_events`
        filtering for `notification_status == 'pending'`.
        """
        if self._admin_db is not None:
            try:
                from google.cloud.firestore_v1.base_query import FieldFilter  # type: ignore[import-not-found]

                col = self._admin_db.collection("security_events")
                list(col.limit(1).stream())

                def _callback(col_snapshot: Any, changes: Any, read_time: Any) -> None:
                    for change in changes:
                        if getattr(change.type, "name", "") in ("ADDED", "MODIFIED"):
                            data = change.document.to_dict() or {}
                            if "event_id" not in data:
                                data["event_id"] = change.document.id
                            if data.get("notification_status") == "pending":
                                on_pending_doc(data)

                query = col.where(filter=FieldFilter("notification_status", "==", "pending"))
                self._snapshot_unsub = query.on_snapshot(_callback)
                return True
            except Exception as exc:
                logger.info("Firestore native on_snapshot unavailable (%s); checking RTDB.", exc)

        if self._admin_rtdb is not None:
            try:

                def _rtdb_cb(event: Any) -> None:
                    data = getattr(event, "data", None)
                    if not isinstance(data, dict):
                        return
                    if "event_id" in data and data.get("notification_status") == "pending":
                        on_pending_doc(data)
                    else:
                        for val in data.values():
                            if (
                                isinstance(val, dict)
                                and val.get("notification_status") == "pending"
                            ):
                                on_pending_doc(val)

                self._rtdb_listener = self._admin_rtdb.reference("security_events").listen(
                    _rtdb_cb
                )
                return True
            except Exception as exc:
                logger.warning("RTDB stream listener skipped: %s", exc)
        return False

    def test_connection(self) -> tuple[bool, int, str]:
        t0 = time.perf_counter()
        if not self.is_configured:
            return False, 0, "Firebase project ID / RTDB URL not configured"

        statuses: list[str] = []
        ok_any = False

        if self._admin_app is not None:
            if self._admin_db is not None:
                try:
                    list(self._admin_db.collection("security_events").limit(1).stream())
                    ok_any = True
                    statuses.append("Firestore Admin SDK connected")
                except Exception as exc:
                    statuses.append(f"Firestore ({exc.__class__.__name__})")
            if self._admin_rtdb is not None:
                try:
                    self._admin_rtdb.reference("security_events").get(shallow=True)
                    ok_any = True
                    statuses.append("Realtime DB Admin SDK connected")
                except Exception as exc:
                    statuses.append(f"RTDB ({exc.__class__.__name__})")
            ms = int((time.perf_counter() - t0) * 1000)
            return ok_any, ms, f"{self.config.firebase_project_id}: {', '.join(statuses)}"

        if self.config.firebase_project_id:
            try:
                resp = requests.get(self._firestore_collection_url(), timeout=5.0)
                if resp.status_code < 400:
                    ok_any = True
                    statuses.append("Firestore connected")
                else:
                    statuses.append(f"Firestore HTTP {resp.status_code}")
            except requests.RequestException as exc:
                statuses.append(f"Firestore unreachable ({exc.__class__.__name__})")

        if self.config.firebase_database_url:
            try:
                r_resp = requests.get(
                    f"{self.config.firebase_database_url}/security_events.json?shallow=true",
                    timeout=5.0,
                )
                if r_resp.status_code < 400:
                    ok_any = True
                    statuses.append("Realtime DB connected")
                else:
                    statuses.append(f"RTDB HTTP {r_resp.status_code}")
            except requests.RequestException as exc:
                statuses.append(f"RTDB unreachable ({exc.__class__.__name__})")

        ms = int((time.perf_counter() - t0) * 1000)
        return ok_any, ms, f"{self.config.firebase_project_id}: {', '.join(statuses)}"


class AlertAutomationDispatcher:
    """
    Triggers self-hosted n8n (`POST /webhook/smarthomeguardian-alert`) with Header Auth
    (`X-API-Key`) and `{ "event_id": "<event_id>" }` so n8n fetches and validates the
    authoritative document directly from Firestore `security_events/{event_id}`.
    """

    def __init__(self, config: AppConfig, db: SentinelDatabase) -> None:
        self.config = config
        self.db = db

    def get_n8n_url(self) -> str:
        settings = self.db.get_settings()
        saved = str(settings["integrations"].get("n8nWebhookUrl", "")).strip()
        return saved or self.config.n8n_webhook_url

    def get_n8n_api_key(self) -> str:
        return self.db.get_local_n8n_api_key() or self.config.n8n_api_key

    @property
    def has_direct_telegram(self) -> bool:
        return bool(self.config.telegram_bot_token and self.config.telegram_chat_id)

    def _build_headers(self) -> dict[str, str]:
        headers: dict[str, str] = {"Content-Type": "application/json"}
        api_key = self.get_n8n_api_key()
        if api_key:
            headers["X-API-Key"] = api_key
        return headers

    def trigger_n8n_webhook(self, event_id: str) -> dict[str, Any]:
        """
        Sends `{ "event_id": event_id }` to n8n and normalizes the structured response:
          { event_id, success, notification_status, telegram_message_id, retryable, error_message }
        """
        webhook_url = self.get_n8n_url()
        if not webhook_url:
            return {
                "event_id": event_id,
                "success": False,
                "notification_status": "failed",
                "telegram_message_id": None,
                "retryable": True,
                "error_message": "n8n webhook URL is not configured",
                "network_offline": False,
            }

        try:
            resp = requests.post(
                webhook_url,
                json={"event_id": event_id},
                headers=self._build_headers(),
                timeout=12.0,
            )
        except requests.Timeout:
            # Uncertain timeout while waiting for n8n Respond to Webhook node:
            # disable blind auto-retry until Firestore status check confirms not sent!
            return {
                "event_id": event_id,
                "success": False,
                "notification_status": "delivery_unknown",
                "telegram_message_id": None,
                "retryable": False,
                "error_message": "n8n webhook timed out — delivery outcome uncertain (check Firestore before manual retry)",
                "network_offline": False,
            }
        except requests.ConnectionError as exc:
            offline_now = not check_internet_available(timeout=1.5)
            return {
                "event_id": event_id,
                "success": False,
                "notification_status": "failed",
                "telegram_message_id": None,
                "retryable": True,
                "error_message": f"n8n connection refused/unreachable ({exc.__class__.__name__})",
                "network_offline": offline_now,
            }
        except requests.RequestException as exc:
            return {
                "event_id": event_id,
                "success": False,
                "notification_status": "failed",
                "telegram_message_id": None,
                "retryable": True,
                "error_message": f"n8n request error: {exc}",
                "network_offline": False,
            }

        body: dict[str, Any] = {}
        try:
            parsed = resp.json()
            if isinstance(parsed, dict):
                body = parsed
            elif isinstance(parsed, list) and parsed and isinstance(parsed[0], dict):
                body = parsed[0]
        except ValueError:
            body = {}

        if 200 <= resp.status_code < 300:
            raw_status = str(body.get("notification_status", "")).strip().lower()
            success_flag = bool(body.get("success", raw_status in ("sent", "skipped", "")))
            tg_msg_id = body.get("telegram_message_id")
            tg_msg_id_str = str(tg_msg_id) if tg_msg_id is not None and str(tg_msg_id) != "" else None

            if raw_status in ("sent", "skipped", "failed", "delivery_unknown"):
                norm_status = raw_status
            elif success_flag:
                norm_status = "sent"
            else:
                norm_status = "failed"

            retryable_default = norm_status == "failed"
            retryable = bool(body.get("retryable", retryable_default))
            if norm_status in ("sent", "skipped", "delivery_unknown"):
                retryable = False

            return {
                "event_id": event_id,
                "success": success_flag,
                "notification_status": norm_status,
                "telegram_message_id": tg_msg_id_str,
                "retryable": retryable,
                "error_message": body.get("error_message"),
                "network_offline": False,
            }

        if resp.status_code in (401, 403):
            return {
                "event_id": event_id,
                "success": False,
                "notification_status": "failed",
                "telegram_message_id": None,
                "retryable": False,
                "error_message": f"n8n Header Auth rejected X-API-Key (HTTP {resp.status_code})",
                "network_offline": False,
            }

        return {
            "event_id": event_id,
            "success": False,
            "notification_status": str(body.get("notification_status", "failed")),
            "telegram_message_id": (
                str(body["telegram_message_id"])
                if body.get("telegram_message_id") is not None
                else None
            ),
            "retryable": bool(body.get("retryable", True)),
            "error_message": str(
                body.get("error_message") or f"n8n webhook HTTP {resp.status_code}"
            ),
            "network_offline": False,
        }

    def test_n8n(self) -> tuple[bool, int, str]:
        url = self.get_n8n_url()
        if not url:
            return False, 0, "n8n webhook URL is empty"
        t0 = time.perf_counter()
        try:
            resp = requests.post(
                url,
                json={"event_id": "PING-HEALTHCHECK", "ping": True},
                headers=self._build_headers(),
                timeout=6.0,
            )
            ms = int((time.perf_counter() - t0) * 1000)
            if resp.status_code < 400:
                return True, ms, f"n8n webhook reachable (HTTP {resp.status_code})"
            if resp.status_code in (401, 403):
                return False, ms, f"n8n reachable, but X-API-Key Header Auth returned HTTP {resp.status_code}"
            return False, ms, f"n8n webhook returned HTTP {resp.status_code}"
        except requests.RequestException as exc:
            ms = int((time.perf_counter() - t0) * 1000)
            return False, ms, f"Cannot reach n8n webhook: {exc}"

    def test_telegram(self) -> tuple[bool, int, str]:
        if not self.config.telegram_bot_token:
            return (
                True,
                0,
                "Telegram credentials (@SmartHomeGuardianAlert_bot) are managed inside your self-hosted n8n workflow",
            )
        t0 = time.perf_counter()
        try:
            resp = requests.get(
                f"https://api.telegram.org/bot{self.config.telegram_bot_token}/getMe",
                timeout=5.0,
            )
            ms = int((time.perf_counter() - t0) * 1000)
            if resp.status_code == 200:
                bot_user = resp.json().get("result", {}).get("username", "bot")
                return True, ms, f"Telegram Bot @{bot_user} reachable"
            return False, ms, f"Telegram API returned HTTP {resp.status_code}"
        except requests.RequestException as exc:
            ms = int((time.perf_counter() - t0) * 1000)
            return False, ms, f"Telegram API unreachable: {exc}"


class OfflineSyncEngine:
    """
    Hybrid Offline-First Orchestrator:
    1. Flushes pending SQLite `security_events` to Firebase Firestore when internet is available.
    2. Runs a Python Firestore `on_snapshot()` listener on `notification_status == 'pending'`.
    3. Acquires a persistent SQLite processing lock per `event_id` so concurrent threads
       never send duplicate Telegram alerts.
    4. Calls n8n (`POST /webhook/smarthomeguardian-alert` with `X-API-Key` and `{"event_id": ...}`),
       reconciles `sent` / `skipped` / `failed` / `delivery_unknown` in SQLite & Firestore,
       and retries ONLY the Firestore status update if Telegram succeeded while Firestore patch failed.
    """

    def __init__(
        self,
        config: AppConfig,
        db: SentinelDatabase,
        firebase: FirebaseFirestoreClient | None = None,
        dispatcher: AlertAutomationDispatcher | None = None,
        internet_probe_fn: Any = None,
    ) -> None:
        self.config = config
        self.db = db
        self.firebase = firebase or FirebaseFirestoreClient(config)
        self.dispatcher = dispatcher or AlertAutomationDispatcher(config, db)
        self.internet_probe_fn = internet_probe_fn or check_internet_available

        self.online: bool = False
        self.last_sync_at: str | None = None
        self._wake_event = threading.Event()
        self._stop_event = threading.Event()
        self._worker_thread: threading.Thread | None = None
        self._native_listener_active: bool = False

    def is_online(self) -> bool:
        return self.online

    def notify_new_event(self, _event: dict[str, Any] | None = None) -> None:
        self._wake_event.set()

    def start(self) -> None:
        if self._worker_thread and self._worker_thread.is_alive():
            return
        self._stop_event.clear()
        self.online = bool(self.internet_probe_fn())
        self._native_listener_active = self.firebase.start_native_snapshot_listener(
            self._on_firestore_pending_doc
        )
        self._worker_thread = threading.Thread(target=self._run_loop, daemon=True)
        self._worker_thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        self._wake_event.set()

    def _on_firestore_pending_doc(self, firestore_doc: dict[str, Any]) -> None:
        """Invoked by Python `on_snapshot()` whenever a pending document appears in Firestore."""
        event_id = str(firestore_doc.get("event_id") or firestore_doc.get("eventId") or "").strip()
        if not event_id:
            return
        # Validate locally before even acquiring lock: skip non-unknown/unconfirmed/disarmed
        if (
            firestore_doc.get("detection_type") != "unknown"
            or not firestore_doc.get("confirmed", False)
            or not firestore_doc.get("system_armed", False)
        ):
            self.db.record_n8n_notification_outcome(
                event_id,
                notification_status="skipped",
                retryable=False,
            )
            return

        self.process_single_event_alert(
            event_id,
            was_delayed=bool(firestore_doc.get("offline_event", False)),
        )

    def process_single_event_alert(self, event_id: str, was_delayed: bool = False) -> bool:
        """
        Thread-safe, idempotent n8n trigger protected by persistent SQLite state lock.
        Returns True if the event transitioned to `sent` or `skipped`.
        """
        if self.db.is_notification_already_sent(event_id):
            return True

        # Check if Firestore already shows `notification_status == 'sent'` (status recovery)
        remote_doc = self.firebase.get_event_document(event_id)
        if remote_doc and remote_doc.get("notification_status") == "sent":
            self.db.reconcile_sent_from_firestore(
                event_id,
                telegram_message_id=(
                    str(remote_doc["telegram_message_id"])
                    if remote_doc.get("telegram_message_id") is not None
                    else None
                ),
                notified_at=(
                    str(remote_doc["notified_at"]) if remote_doc.get("notified_at") else None
                ),
            )
            return True

        # Persistent concurrent processing lock in SQLite
        if not self.db.try_acquire_notification_lock(event_id):
            return False

        outcome = self.dispatcher.trigger_n8n_webhook(event_id)
        status = str(outcome["notification_status"])
        tg_msg_id = outcome.get("telegram_message_id")
        notified_at = now_iso_str()

        # Rule 7: If Telegram succeeded (message ID returned or status=='sent'), ensure Firestore
        # reflects `notification_status: 'sent'`. If Firestore update fails, preserve `sent` in
        # SQLite (`retryable=0`) and retry ONLY the Firestore status update later!
        if status == "sent" or tg_msg_id is not None:
            fs_patched = True
            try:
                check_doc = self.firebase.get_event_document(event_id)
                if not check_doc or check_doc.get("notification_status") != "sent":
                    self.firebase.patch_notification_status(
                        event_id,
                        notification_status="sent",
                        notified_at=notified_at,
                        telegram_message_id=tg_msg_id,
                    )
            except Exception as exc:
                logger.warning("Firestore status patch deferred for %s: %s", event_id, exc)
                fs_patched = False

            self.db.record_n8n_notification_outcome(
                event_id,
                notification_status="sent",
                telegram_message_id=tg_msg_id,
                notified_at=notified_at,
                retryable=False,
                firestore_status_synced=fs_patched,
                was_delayed=was_delayed,
            )
            return True

        if status == "skipped":
            self.db.record_n8n_notification_outcome(
                event_id,
                notification_status="skipped",
                retryable=False,
            )
            return True

        # If timeout / uncertain outcome occurred, check Firestore once before locking out retry
        if status == "delivery_unknown":
            post_doc = self.firebase.get_event_document(event_id)
            if post_doc and post_doc.get("notification_status") == "sent":
                self.db.reconcile_sent_from_firestore(
                    event_id,
                    telegram_message_id=(
                        str(post_doc["telegram_message_id"])
                        if post_doc.get("telegram_message_id") is not None
                        else None
                    ),
                    notified_at=(
                        str(post_doc["notified_at"]) if post_doc.get("notified_at") else None
                    ),
                )
                return True

        self.db.record_n8n_notification_outcome(
            event_id,
            notification_status=status,
            retryable=bool(outcome.get("retryable", True)),
            error_message=outcome.get("error_message"),
            stay_pending_offline=bool(outcome.get("network_offline", False)),
        )
        return False

    def process_pending_once(self) -> dict[str, int]:
        """
        Single deterministic pass over:
        1. Pending SQLite -> Firestore event metadata sync
        2. Deferred Firestore `notification_status='sent'` patches (without re-sending Telegram!)
        3. Retryable `telegram` queue items (once already synced to Firestore)
        """
        self.online = bool(self.internet_probe_fn())
        settings = self.db.get_settings()
        system_name = str(settings["general"].get("systemName", "SmartHomeGuardian"))
        batch_size = int(settings["integrations"].get("syncBatchSize", 25))

        synced_fb = 0
        synced_tg = 0

        if not self.online:
            return {"firebaseSynced": 0, "telegramSynced": 0, "online": 0}

        # Step 1: Retry deferred Firestore `notification_status: sent` patches ONLY (no Telegram resend)
        for ev in self.db.fetch_events_needing_firestore_status_patch(limit=batch_size):
            try:
                self.firebase.patch_notification_status(
                    ev["id"],
                    notification_status="sent",
                    notified_at=ev.get("notifiedAt") or now_iso_str(),
                    telegram_message_id=ev.get("telegramMessageId"),
                )
                self.db.mark_firestore_status_patched(ev["id"])
            except Exception:
                pass

        # Step 2: Synchronise pending SQLite event metadata to Firebase Cloud Firestore
        due_fb = self.db.fetch_due_queue_items("firebase", limit=batch_size)
        for ev in due_fb:
            meta = build_privacy_safe_metadata(ev, system_name)
            if not self.firebase.is_configured:
                self.db.mark_channel_retry_or_failed(
                    ev["id"],
                    "firebase",
                    "Firebase credentials not configured on local backend",
                    stay_pending=True,
                )
                continue
            try:
                effective_doc = self.firebase.push_event_metadata(meta)
                self.db.mark_channel_synced(ev["id"], "firebase")
                synced_fb += 1
                self.last_sync_at = now_local_str()

                if effective_doc.get("notification_status") == "sent":
                    self.db.reconcile_sent_from_firestore(
                        ev["id"],
                        telegram_message_id=(
                            str(effective_doc["telegram_message_id"])
                            if effective_doc.get("telegram_message_id") is not None
                            else None
                        ),
                        notified_at=(
                            str(effective_doc["notified_at"])
                            if effective_doc.get("notified_at")
                            else None
                        ),
                    )
                    synced_tg += 1
                elif (
                    not self._native_listener_active
                    and effective_doc.get("notification_status") == "pending"
                ):
                    if self.process_single_event_alert(
                        ev["id"], was_delayed=bool(effective_doc.get("offline_event", False))
                    ):
                        synced_tg += 1
            except Exception as exc:
                still_online = bool(self.internet_probe_fn())
                self.db.mark_channel_retry_or_failed(
                    ev["id"],
                    "firebase",
                    str(exc),
                    stay_pending=not still_online,
                )

        # Step 3: Process due retryable `telegram` items whose Firestore doc is already synced
        due_tg = self.db.fetch_due_queue_items("telegram", limit=batch_size)
        for ev in due_tg:
            if self.process_single_event_alert(
                ev["id"], was_delayed=bool(ev.get("wasOfflineAtDetection", False))
            ):
                synced_tg += 1

        return {"firebaseSynced": synced_fb, "telegramSynced": synced_tg, "online": 1}

    def _run_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                settings = self.db.get_settings()
                auto_sync = bool(settings["integrations"].get("autoSyncOnReconnect", True))
                interval = max(
                    5, int(settings["integrations"].get("retryIntervalSeconds", 15))
                )
                if auto_sync:
                    self.process_pending_once()
                else:
                    self.online = bool(self.internet_probe_fn())
            except Exception as exc:
                logger.warning("Sync worker cycle error: %s", exc)
                interval = 15

            self._wake_event.wait(timeout=float(interval))
            self._wake_event.clear()
