from __future__ import annotations

import base64
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import pytest

from backend.app import create_app
from backend.config import load_config
from backend.sync_service import build_privacy_safe_metadata


def _make_test_jpeg_data_url() -> str:
    img = np.zeros((240, 320, 3), dtype=np.uint8)
    cv2.circle(img, (160, 110), 45, (200, 200, 200), -1)
    ok, buf = cv2.imencode(".jpg", img)
    assert ok
    b64 = base64.b64encode(buf.tobytes()).decode("ascii")
    return f"data:image/jpeg;base64,{b64}"


@pytest.fixture()
def test_env(tmp_path: Path):
    cfg = load_config(data_dir_override=tmp_path / "sentinel_data")
    cfg.firebase_project_id = "smart-security-33950"
    cfg.firebase_api_key = "test-placeholder-key"
    cfg.n8n_webhook_url = "http://127.0.0.1:5678/webhook/smarthomeguardian-alert"
    cfg.n8n_api_key = "test-api-key-123"
    app = create_app(config_override=cfg, start_background_workers=False)
    app.config["TESTING"] = True
    return app, cfg


def _attach_fake_cloud(sync):
    state: dict[str, Any] = {
        "online": True,
        "firestore_up": True,
        "firestore_patch_up": True,
        "firestore_docs": {},
        "n8n_calls": [],
        "n8n_mode": "sent",  # sent | failed | delivery_unknown | skipped
    }

    sync.internet_probe_fn = lambda: state["online"]

    def _get_doc(event_id: str):
        return dict(state["firestore_docs"][event_id]) if event_id in state["firestore_docs"] else None

    def _push_doc(metadata: dict[str, Any]):
        if not state["firestore_up"]:
            raise RuntimeError("Firestore unavailable")
        eid = str(metadata["event_id"])
        existing = state["firestore_docs"].get(eid)
        saved = dict(metadata)
        if existing and existing.get("notification_status") == "sent":
            saved["notification_status"] = "sent"
            saved["telegram_message_id"] = existing.get("telegram_message_id")
            saved["notified_at"] = existing.get("notified_at")
        state["firestore_docs"][eid] = saved
        return dict(saved)

    def _patch_status(
        event_id: str,
        *,
        notification_status: str,
        notified_at: str | None = None,
        telegram_message_id: str | None = None,
    ):
        if not state["firestore_patch_up"]:
            raise RuntimeError("Firestore patch temporarily unavailable")
        doc = state["firestore_docs"].setdefault(event_id, {"event_id": event_id})
        doc["notification_status"] = notification_status
        if notified_at:
            doc["notified_at"] = notified_at
        if telegram_message_id is not None:
            doc["telegram_message_id"] = telegram_message_id

    def _trigger_n8n(event_id: str):
        state["n8n_calls"].append(event_id)
        mode = state["n8n_mode"]
        if mode == "sent":
            return {
                "event_id": event_id,
                "success": True,
                "notification_status": "sent",
                "telegram_message_id": f"tg-{len(state['n8n_calls'])}",
                "retryable": False,
                "error_message": None,
                "network_offline": False,
            }
        if mode == "skipped":
            return {
                "event_id": event_id,
                "success": True,
                "notification_status": "skipped",
                "telegram_message_id": None,
                "retryable": False,
                "error_message": None,
                "network_offline": False,
            }
        if mode == "delivery_unknown":
            return {
                "event_id": event_id,
                "success": False,
                "notification_status": "delivery_unknown",
                "telegram_message_id": None,
                "retryable": False,
                "error_message": "Timeout waiting for n8n",
                "network_offline": False,
            }
        return {
            "event_id": event_id,
            "success": False,
            "notification_status": "failed",
            "telegram_message_id": None,
            "retryable": True,
            "error_message": "Telegram 502 error",
            "network_offline": False,
        }

    sync.firebase.get_event_document = _get_doc
    sync.firebase.push_event_metadata = _push_doc
    sync.firebase.patch_notification_status = _patch_status
    sync.dispatcher.trigger_n8n_webhook = _trigger_n8n
    return state


def test_offline_admin_setup_and_login(test_env):
    app, _ = test_env
    client = app.test_client()

    sess = client.get("/api/auth/session").get_json()
    assert sess["authenticated"] is False
    assert sess["needsSetup"] is True

    setup_res = client.post(
        "/api/auth/setup",
        json={"username": "homeowner", "password": "strongpassword123"},
    )
    assert setup_res.status_code == 200
    assert client.post("/api/auth/login", json={"username": "homeowner", "password": "wrong"}).status_code == 401
    good_login = client.post(
        "/api/auth/login",
        json={"username": "homeowner", "password": "strongpassword123"},
    )
    assert good_login.status_code == 200
    assert good_login.get_json()["user"]["username"] == "homeowner"


def test_member_enrollment_keeps_biometrics_local(test_env):
    app, cfg = test_env
    client = app.test_client()

    sample_url = _make_test_jpeg_data_url()
    res = client.post(
        "/api/members",
        json={
            "name": "Rahul Sharma",
            "relationship": "Father",
            "notes": "Primary homeowner",
            "sampleDataUrls": [sample_url, sample_url, sample_url],
        },
    )
    assert res.status_code == 201
    member = res.get_json()
    assert member["id"] == "M-001"
    assert member["samples"] == 3
    assert member["status"] == "active"
    assert "embeddings" not in member
    assert len(list((cfg.faces_dir / "M-001").glob("*.jpg"))) == 3


def test_scenario_family_member_sends_no_telegram(test_env):
    app, _ = test_env
    ext = app.extensions["sentinel"]
    db, sync = ext["db"], ext["sync"]
    state = _attach_fake_cloud(sync)

    ev = db.record_security_event(
        detection_type="known",
        camera="CAM 01 · Main Entrance",
        summary="Registered member verified",
        confirmed=True,
        system_armed=True,
        member_name="Rahul Sharma",
        confidence=96,
        is_online=True,
    )
    assert ev["notificationStatus"] == "skipped"
    sync.process_pending_once()
    assert state["n8n_calls"] == []
    assert state["firestore_docs"][ev["id"]]["notification_status"] == "skipped"


def test_scenario_unknown_online_immediate_alert_and_schema(test_env):
    app, _ = test_env
    ext = app.extensions["sentinel"]
    db, sync = ext["db"], ext["sync"]
    state = _attach_fake_cloud(sync)

    ev = db.record_security_event(
        detection_type="unknown",
        camera="CAM 01 · Main Entrance",
        summary="Unknown intruder detected online",
        confirmed=True,
        system_armed=True,
        confidence=39,
        alarm_triggered=True,
        is_online=True,
    )
    res = sync.process_pending_once()
    assert res["firebaseSynced"] == 1
    assert res["telegramSynced"] == 1
    assert state["n8n_calls"] == [ev["id"]]

    fs_doc = state["firestore_docs"][ev["id"]]
    assert fs_doc["event_id"] == ev["id"]
    assert fs_doc["detection_type"] == "unknown"
    assert fs_doc["confirmed"] is True
    assert fs_doc["system_armed"] is True
    assert fs_doc["camera_name"] == "CAM 01"
    assert fs_doc["camera_location"] == "Main Entrance"
    assert fs_doc["offline_event"] is False
    assert fs_doc["notification_status"] == "sent"
    assert fs_doc["telegram_message_id"] == "tg-1"
    assert "embeddings" not in fs_doc
    assert "file_path" not in fs_doc


def test_scenario_offline_queue_then_delayed_alert_preserves_timestamp(test_env):
    app, _ = test_env
    ext = app.extensions["sentinel"]
    db, vision, sync = ext["db"], ext["vision"], ext["sync"]
    state = _attach_fake_cloud(sync)
    state["online"] = False

    dummy_frame = np.zeros((240, 320, 3), dtype=np.uint8)
    evid = vision.save_evidence_snapshot(
        dummy_frame,
        [{"x": 20, "y": 20, "w": 30, "h": 40, "label": "Unknown · 38%", "state": "unknown"}],
        "CAM 01 · Main Entrance",
        "unknown",
        38,
    )
    ev = db.record_security_event(
        detection_type="unknown",
        camera="CAM 01 · Main Entrance",
        summary="Offline intrusion detected",
        confirmed=True,
        system_armed=True,
        confidence=38,
        alarm_triggered=True,
        evidence_record=evid,
        is_online=False,
        detected_at="2026-12-13 09:12:44",
        detected_iso="2026-12-13T09:12:44+05:30",
    )

    assert Path(evid["file_path"]).exists()
    assert ev["wasOfflineAtDetection"] is True
    assert ev["notificationStatus"] == "pending"

    # Offline: nothing pushed
    sync.process_pending_once()
    assert state["firestore_docs"] == {}
    assert state["n8n_calls"] == []

    # Reconnect: sync metadata with original timestamp + offline_event=True
    state["online"] = True
    sync.process_pending_once()
    fs_doc = state["firestore_docs"][ev["id"]]
    assert fs_doc["offline_event"] is True
    assert fs_doc["detected_at"] == "2026-12-13T09:12:44+05:30"
    assert fs_doc["notification_status"] == "sent"
    assert state["n8n_calls"] == [ev["id"]]


def test_scenario_firebase_unavailable_remains_pending(test_env):
    app, _ = test_env
    ext = app.extensions["sentinel"]
    db, sync = ext["db"], ext["sync"]
    state = _attach_fake_cloud(sync)
    state["firestore_up"] = False

    ev = db.record_security_event(
        detection_type="unknown",
        camera="CAM 01 · Main Entrance",
        summary="Firebase down test",
        confirmed=True,
        system_armed=True,
        is_online=True,
    )
    sync.process_pending_once()
    refreshed = db.get_event(ev["id"])
    assert refreshed is not None
    assert refreshed["firebase"] == "failed"
    assert refreshed["notificationStatus"] == "pending"
    assert state["n8n_calls"] == []


def test_scenario_telegram_failure_retry_and_delivery_unknown_guard(test_env):
    app, _ = test_env
    ext = app.extensions["sentinel"]
    db, sync = ext["db"], ext["sync"]
    state = _attach_fake_cloud(sync)

    # 1. Retryable Telegram failure
    ev1 = db.record_security_event(
        detection_type="unknown",
        camera="CAM 01 · Main Entrance",
        summary="Telegram fail test",
        confirmed=True,
        system_armed=True,
        is_online=True,
    )
    state["n8n_mode"] = "failed"
    sync.process_pending_once()
    e1_after = db.get_event(ev1["id"])
    assert e1_after is not None
    assert e1_after["firebase"] == "synced"
    assert e1_after["notificationStatus"] == "failed"
    assert e1_after["retryable"] is True

    state["n8n_mode"] = "sent"
    db.reset_retry_for_event(ev1["id"])
    sync.process_pending_once()
    e1_sent = db.get_event(ev1["id"])
    assert e1_sent is not None
    assert e1_sent["notificationStatus"] == "sent"
    assert e1_sent["retryable"] is False

    # 2. Uncertain delivery outcome disables automatic retry
    ev2 = db.record_security_event(
        detection_type="unknown",
        camera="CAM 01 · Main Entrance",
        summary="Uncertain timeout test",
        confirmed=True,
        system_armed=True,
        is_online=True,
    )
    state["n8n_mode"] = "delivery_unknown"
    sync.process_pending_once()
    e2_after = db.get_event(ev2["id"])
    assert e2_after is not None
    assert e2_after["notificationStatus"] == "delivery_unknown"
    assert e2_after["retryable"] is False
    calls_before = len(state["n8n_calls"])
    db.reset_all_pending_and_failed()
    sync.process_pending_once()
    assert len(state["n8n_calls"]) == calls_before


def test_scenario_duplicate_prevention_and_deferred_firestore_patch(test_env):
    app, _ = test_env
    ext = app.extensions["sentinel"]
    db, sync = ext["db"], ext["sync"]
    state = _attach_fake_cloud(sync)

    ev = db.record_security_event(
        detection_type="unknown",
        camera="CAM 01 · Main Entrance",
        summary="Deferred Firestore patch test",
        confirmed=True,
        system_armed=True,
        is_online=True,
    )
    # Telegram succeeds, Firestore status patch fails temporarily
    state["firestore_patch_up"] = False
    sync.process_pending_once()

    e_mid = db.get_event(ev["id"])
    assert e_mid is not None
    assert e_mid["notificationStatus"] == "sent"
    assert e_mid["firestoreStatusSynced"] is False
    assert state["n8n_calls"] == [ev["id"]]

    # Firestore patch recovers: ONLY status update is retried, NO duplicate Telegram call!
    state["firestore_patch_up"] = True
    sync.process_pending_once()

    e_done = db.get_event(ev["id"])
    assert e_done is not None
    assert e_done["firestoreStatusSynced"] is True
    assert state["firestore_docs"][ev["id"]]["notification_status"] == "sent"
    assert state["n8n_calls"] == [ev["id"]]

    # Double-check metadata helper strips all biometric fields
    meta = build_privacy_safe_metadata(e_done)
    assert "embeddings" not in meta
    assert "file_path" not in meta
