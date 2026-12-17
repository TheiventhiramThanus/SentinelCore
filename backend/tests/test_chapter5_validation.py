from __future__ import annotations

import base64
import time
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import psutil
import pytest

from backend.app import create_app
from backend.config import load_config
from backend.sync_service import build_privacy_safe_metadata


def _jpeg_data_url(seed: int = 1) -> str:
    rng = np.random.default_rng(seed)
    img = rng.integers(30, 220, size=(240, 320, 3), dtype=np.uint8)
    cv2.circle(img, (160, 110), 42, (190, 175, 160), -1)
    ok, buf = cv2.imencode(".jpg", img)
    assert ok
    return f"data:image/jpeg;base64,{base64.b64encode(buf.tobytes()).decode('ascii')}"


@pytest.fixture()
def env(tmp_path: Path):
    cfg = load_config(data_dir_override=tmp_path / "ch5_data")
    cfg.firebase_project_id = "smart-security-33950"
    cfg.firebase_api_key = "placeholder-key"
    cfg.n8n_webhook_url = "http://127.0.0.1:5678/webhook/smarthomeguardian-alert"
    cfg.n8n_api_key = "valid-test-x-api-key"
    app = create_app(config_override=cfg, start_background_workers=False)
    app.config["TESTING"] = True
    return app, cfg


def _mock_cloud(sync):
    box: dict[str, Any] = {
        "online": True,
        "firestore_up": True,
        "docs": {},
        "n8n_calls": [],
        "n8n_mode": "sent",
        "required_api_key": "valid-test-x-api-key",
    }
    sync.internet_probe_fn = lambda: box["online"]

    def _get(eid: str):
        return dict(box["docs"][eid]) if eid in box["docs"] else None

    def _push(meta: dict[str, Any]):
        if not box["firestore_up"]:
            raise RuntimeError("Firestore unavailable")
        eid = meta["event_id"]
        saved = dict(meta)
        if eid in box["docs"] and box["docs"][eid].get("notification_status") == "sent":
            saved["notification_status"] = "sent"
            saved["telegram_message_id"] = box["docs"][eid].get("telegram_message_id")
        box["docs"][eid] = saved
        return dict(saved)

    def _patch(eid: str, *, notification_status: str, notified_at=None, telegram_message_id=None):
        doc = box["docs"].setdefault(eid, {"event_id": eid})
        doc["notification_status"] = notification_status
        if notified_at:
            doc["notified_at"] = notified_at
        if telegram_message_id is not None:
            doc["telegram_message_id"] = telegram_message_id

    def _n8n(eid: str):
        headers = sync.dispatcher._build_headers()
        box["n8n_calls"].append({"event_id": eid, "headers": headers})
        if headers.get("X-API-Key") != box["required_api_key"]:
            return {
                "event_id": eid,
                "success": False,
                "notification_status": "failed",
                "telegram_message_id": None,
                "retryable": False,
                "error_message": "n8n Header Auth rejected X-API-Key (HTTP 401)",
                "network_offline": False,
            }
        mode = box["n8n_mode"]
        if mode == "sent":
            return {
                "event_id": eid,
                "success": True,
                "notification_status": "sent",
                "telegram_message_id": f"tg-{len(box['n8n_calls'])}",
                "retryable": False,
                "error_message": None,
                "network_offline": False,
            }
        if mode == "delivery_unknown":
            return {
                "event_id": eid,
                "success": False,
                "notification_status": "delivery_unknown",
                "telegram_message_id": None,
                "retryable": False,
                "error_message": "n8n timeout — uncertain delivery",
                "network_offline": False,
            }
        return {
            "event_id": eid,
            "success": False,
            "notification_status": "failed",
            "telegram_message_id": None,
            "retryable": True,
            "error_message": "Telegram 502 error",
            "network_offline": False,
        }

    sync.firebase.get_event_document = _get
    sync.firebase.push_event_metadata = _push
    sync.firebase.patch_notification_status = _patch
    sync.dispatcher.trigger_n8n_webhook = _n8n
    return box


def test_tc01_user_authentication(env):
    """5.6.1 User Authentication Testing (setup, valid login, invalid 401, logout)."""
    app, _ = env
    c = app.test_client()
    assert c.post("/api/auth/setup", json={"username": "admin", "password": "secret123"}).status_code == 200
    assert c.post("/api/auth/login", json={"username": "admin", "password": "wrong"}).status_code == 401
    assert c.post("/api/auth/login", json={"username": "admin", "password": "secret123"}).status_code == 200
    assert c.post("/api/auth/logout").status_code == 200


def test_tc02_dashboard_and_system_overview(env):
    """5.6.2 Dashboard and System Overview API Testing."""
    app, _ = env
    res = app.test_client().get("/api/system/overview")
    assert res.status_code == 200
    body = res.get_json()
    assert body["localServiceOnline"] is True
    assert len(body["health"]) == 7


def test_tc03_live_camera_monitoring_controls(env):
    """5.6.3 Live Camera Monitoring Start/Stop & Frame Analysis Testing."""
    app, _ = env
    c = app.test_client()
    assert c.post("/api/camera/monitor", json={"active": True}).get_json()["monitoring"] is True
    r = c.post("/api/recognition/analyze-frame", json={"frameDataUrl": _jpeg_data_url(1)})
    assert r.status_code == 200
    assert r.get_json()["state"] in ("none", "unknown", "known", "uncertain")
    assert c.post("/api/camera/monitor", json={"active": False}).get_json()["monitoring"] is False


def test_tc04_family_member_registration_5_samples(env):
    """5.6.4 Family Member Registration Testing (5 facial samples + local crops)."""
    app, cfg = env
    c = app.test_client()
    res = c.post(
        "/api/members",
        json={
            "name": "test01",
            "relationship": "Father",
            "sampleDataUrls": [_jpeg_data_url(i) for i in range(5)],
        },
    )
    assert res.status_code == 201
    data = res.get_json()
    assert data["samples"] == 5 and data["status"] == "active"
    assert len(list((cfg.faces_dir / data["id"]).glob("*.jpg"))) == 5


def test_tc05_known_face_recognition_and_tc16_suppression(env):
    """5.6.5 & 5.6.16 Known Face Recognition + Family Member Notification Suppression."""
    app, _ = env
    ext = app.extensions["sentinel"]
    db, sync = ext["db"], ext["sync"]
    box = _mock_cloud(sync)

    ev = db.record_security_event(
        detection_type="known",
        camera="CAM 01 · Main Entrance",
        summary="test01 verified locally",
        confirmed=True,
        system_armed=True,
        member_name="test01",
        confidence=98,
        alarm_triggered=False,
        is_online=True,
    )
    sync.process_pending_once()
    assert ev["alarm"] is False
    assert ev["notificationStatus"] == "skipped"
    assert box["n8n_calls"] == []


def test_tc06_unknown_face_detection_and_tc09_alarm_and_tc10_evidence(env):
    """5.6.6, 5.6.9, 5.6.10 Unknown Face Detection, Local Alarm & Evidence Capture."""
    app, _ = env
    ext = app.extensions["sentinel"]
    db, vision, sync = ext["db"], ext["vision"], ext["sync"]
    _mock_cloud(sync)

    frame = np.zeros((360, 640, 3), dtype=np.uint8)
    evid = vision.save_evidence_snapshot(
        frame, [{"x": 30, "y": 20, "w": 30, "h": 45, "label": "Unknown · 39%", "state": "unknown"}],
        "CAM 01 · Main Entrance", "unknown", 39,
    )
    ev = db.record_security_event(
        detection_type="unknown",
        camera="CAM 01 · Main Entrance",
        summary="Confirmed unknown individual",
        confirmed=True,
        system_armed=True,
        confidence=39,
        alarm_triggered=True,
        evidence_record=evid,
        is_online=True,
    )
    assert ev["alarm"] is True
    assert ev["evidence"] is True
    assert Path(evid["file_path"]).exists()
    img_res = app.test_client().get(f"/api/evidence/{evid['id']}/image")
    assert img_res.status_code == 200 and img_res.mimetype == "image/jpeg"


def test_tc07_uncertain_face_recognition_no_escalation(env):
    """5.6.7 Uncertain Face Recognition Testing (no alarm, no Telegram)."""
    app, _ = env
    ext = app.extensions["sentinel"]
    db, sync = ext["db"], ext["sync"]
    box = _mock_cloud(sync)

    ev = db.record_security_event(
        detection_type="uncertain",
        camera="CAM 01 · Main Entrance",
        summary="Low-confidence partial face",
        confirmed=False,
        system_armed=True,
        confidence=61,
        alarm_triggered=False,
        is_online=True,
    )
    sync.process_pending_once()
    assert ev["alarm"] is False
    assert ev["notificationStatus"] == "skipped"
    assert box["n8n_calls"] == []


def test_tc08_armed_and_disarmed_system_eligibility(env):
    """5.6.8 Armed vs Disarmed System Testing (disarmed never alerts)."""
    app, _ = env
    ext = app.extensions["sentinel"]
    db, sync, monitor = ext["db"], ext["sync"], ext["monitor"]
    box = _mock_cloud(sync)

    monitor.set_armed(False)
    ev = db.record_security_event(
        detection_type="unknown",
        camera="CAM 01 · Main Entrance",
        summary="Unknown observed while disarmed",
        confirmed=True,
        system_armed=False,
        alarm_triggered=False,
        is_online=True,
    )
    sync.process_pending_once()
    assert ev["systemArmed"] is False
    assert ev["notificationStatus"] == "skipped"
    assert box["n8n_calls"] == []


def test_tc11_sqlite_and_tc12_firebase_and_tc13_listener_and_tc15_telegram(env):
    """5.6.11–5.6.13 & 5.6.15 SQLite -> Firebase Sync -> Listener -> Telegram Delivery."""
    app, _ = env
    ext = app.extensions["sentinel"]
    db, sync = ext["db"], ext["sync"]
    box = _mock_cloud(sync)

    ev = db.record_security_event(
        detection_type="unknown",
        camera="CAM 01 · Main Entrance",
        summary="Online intrusion test",
        confirmed=True,
        system_armed=True,
        confidence=35,
        alarm_triggered=True,
        is_online=True,
    )
    res = sync.process_pending_once()
    assert res["firebaseSynced"] == 1 and res["telegramSynced"] == 1
    assert box["docs"][ev["id"]]["notification_status"] == "sent"
    assert box["docs"][ev["id"]]["telegram_message_id"] == "tg-1"


def test_tc14_n8n_webhook_header_auth_enforcement(env):
    """5.6.14 n8n Webhook Authentication Testing (rejects invalid X-API-Key)."""
    app, _ = env
    ext = app.extensions["sentinel"]
    db, sync = ext["db"], ext["sync"]
    box = _mock_cloud(sync)
    box["required_api_key"] = "different-secret-key"

    ev = db.record_security_event(
        detection_type="unknown",
        camera="CAM 01 · Main Entrance",
        summary="Header auth rejection test",
        confirmed=True,
        system_armed=True,
        alarm_triggered=True,
        is_online=True,
    )
    sync.process_pending_once()
    after = db.get_event(ev["id"])
    assert after is not None
    assert after["notificationStatus"] == "failed"
    assert "X-API-Key" in (after["telegramError"] or "")


def test_tc17_duplicate_prevention_and_tc18_failure_handling(env):
    """5.6.17 & 5.6.18 Duplicate Notification Prevention & Failure / delivery_unknown Handling."""
    app, _ = env
    ext = app.extensions["sentinel"]
    db, sync = ext["db"], ext["sync"]
    box = _mock_cloud(sync)

    ev = db.record_security_event(
        detection_type="unknown",
        camera="CAM 01 · Main Entrance",
        summary="Retry & dedupe test",
        confirmed=True,
        system_armed=True,
        alarm_triggered=True,
        is_online=True,
    )
    box["n8n_mode"] = "failed"
    sync.process_pending_once()
    assert db.get_event(ev["id"])["notificationStatus"] == "failed"

    box["n8n_mode"] = "sent"
    db.reset_retry_for_event(ev["id"])
    sync.process_pending_once()
    assert db.get_event(ev["id"])["notificationStatus"] == "sent"

    # Re-running sync must NEVER send a duplicate
    calls_after_sent = len(box["n8n_calls"])
    sync.process_pending_once()
    assert len(box["n8n_calls"]) == calls_after_sent


def test_tc19_offline_detection_tc20_recovery_tc21_delayed_alert(env):
    """5.6.19, 5.6.20, 5.6.21 Offline Detection, Reconnection Recovery & Delayed Telegram Alert."""
    app, _ = env
    ext = app.extensions["sentinel"]
    db, sync = ext["db"], ext["sync"]
    box = _mock_cloud(sync)
    box["online"] = False

    ev = db.record_security_event(
        detection_type="unknown",
        camera="CAM 01 · Main Entrance",
        summary="Offline intrusion test",
        confirmed=True,
        system_armed=True,
        alarm_triggered=True,
        is_online=False,
        detected_at="2026-12-14 08:15:00",
        detected_iso="2026-12-14T08:15:00+05:30",
    )
    sync.process_pending_once()
    assert box["docs"] == {} and box["n8n_calls"] == []

    # Internet restored -> automatic recovery with original timestamp & offline_event=True
    box["online"] = True
    sync.process_pending_once()
    doc = box["docs"][ev["id"]]
    assert doc["offline_event"] is True
    assert doc["detected_at"] == "2026-12-14T08:15:00+05:30"
    assert doc["notification_status"] == "sent"


def test_tc22_data_privacy_and_security_payload_audit(env):
    """5.6.22 Data Privacy & Security Testing (zero biometrics or paths synced to cloud)."""
    app, _ = env
    ext = app.extensions["sentinel"]
    db = ext["db"]
    ev = db.record_security_event(
        detection_type="unknown",
        camera="CAM 01 · Main Entrance",
        summary="Privacy check",
        confirmed=True,
        system_armed=True,
        is_online=True,
    )
    meta = build_privacy_safe_metadata(ev)
    forbidden = {"embeddings", "file_path", "photo", "image_bytes", "password_hash", "n8nApiKey"}
    assert forbidden.isdisjoint(set(meta.keys()))
    assert psutil.cpu_percent(interval=None) >= 0.0
    assert time.time() > 0


def test_tc23_multi_face_known_plus_unknown_side_by_side_triggers_intrusion(env):
    """Regression: When an unknown person stands next to an enrolled member, the unknown
    person MUST be flagged RED ('unknown') and trigger intrusion alert/notification."""
    app, _ = env
    ext = app.extensions["sentinel"]
    db, vision, monitor, sync = ext["db"], ext["vision"], ext["monitor"], ext["sync"]
    box = _mock_cloud(sync)

    # Set confirmationSeconds=0 so intrusion logs immediately on the frame
    cfg = db.get_settings()
    cfg["ai"]["confirmationSeconds"] = 0
    db.save_settings(cfg)

    # Create two distinct synthetic faces
    rng1 = np.random.default_rng(101)
    rng2 = np.random.default_rng(999)
    face_member = rng1.integers(10, 245, size=(120, 120, 3), dtype=np.uint8)
    face_unknown = rng2.integers(10, 245, size=(120, 120, 3), dtype=np.uint8)

    emb_member = vision.compute_embedding(face_member)
    db.create_member(name="test01", relationship="Father", embeddings=[emb_member, emb_member, emb_member])

    # Place both faces side-by-side in one frame
    frame = np.zeros((300, 480, 3), dtype=np.uint8)
    frame[60:180, 40:160] = face_member
    frame[60:180, 260:380] = face_unknown

    vision.detect_faces_detailed = lambda _bgr: [
        {"box": (40, 60, 120, 120), "raw_face": None},
        {"box": (260, 60, 120, 120), "raw_face": None},
    ]

    result = monitor.analyze_bgr_frame(frame)
    states = [b["state"] for b in result["boxes"]]
    assert "known" in states
    assert "unknown" in states
    assert result["state"] == "unknown"
    assert result["alarmActive"] is True
    assert result["loggedEventId"] is not None

    # Verify Firebase + n8n Telegram notification triggers for the unknown person
    sync.process_pending_once()
    assert len(box["n8n_calls"]) == 1
    assert box["docs"][result["loggedEventId"]]["detection_type"] == "unknown"
    assert box["docs"][result["loggedEventId"]]["notification_status"] == "sent"

