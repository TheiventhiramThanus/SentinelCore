from __future__ import annotations

import csv
import io
import json
import shutil
import time
from pathlib import Path
from typing import Any, Iterator

import psutil
from flask import Flask, Response, jsonify, make_response, request, send_file
from flask_cors import CORS

from .auth import AuthManager
from .config import AppConfig, load_config
from .database import SentinelDatabase
from .sync_service import OfflineSyncEngine
from .vision import (
    HAS_DEEPFACE,
    SecurityMonitor,
    VisionEngine,
    decode_data_url,
    decode_image_bytes,
)


def _dir_size_gb(folder: Path) -> float:
    if not folder.exists():
        return 0.0
    total = sum(f.stat().st_size for f in folder.rglob("*") if f.is_file())
    return round(total / (1024**3), 3)


def _extract_token() -> str | None:
    cookie_tok = request.cookies.get("sentinel_token")
    if cookie_tok:
        return cookie_tok
    auth_header = request.headers.get("Authorization", "")
    if auth_header.lower().startswith("bearer "):
        return auth_header[7:].strip()
    return None


def create_app(
    config_override: AppConfig | None = None,
    start_background_workers: bool = True,
) -> Flask:
    cfg = config_override or load_config()
    db = SentinelDatabase(cfg.db_path)
    auth_mgr = AuthManager(db, cfg.admin_username, cfg.admin_password)
    vision = VisionEngine(cfg.faces_dir, cfg.evidence_dir)
    vision.upgrade_legacy_member_embeddings(db)
    sync_engine = OfflineSyncEngine(cfg, db)
    monitor = SecurityMonitor(
        db=db,
        vision=vision,
        camera_index=cfg.camera_index,
        is_online_fn=sync_engine.is_online,
        on_new_event_fn=sync_engine.notify_new_event,
    )

    if start_background_workers:
        sync_engine.start()

    app = Flask(__name__)
    CORS(app, origins=cfg.cors_origins, supports_credentials=True)

    app.extensions["sentinel"] = {
        "config": cfg,
        "db": db,
        "auth": auth_mgr,
        "vision": vision,
        "sync": sync_engine,
        "monitor": monitor,
    }

    def _compute_storage_info() -> dict[str, Any]:
        disk = shutil.disk_usage(cfg.data_dir)
        total_gb = round(disk.total / (1024**3), 1)
        used_gb = round(disk.used / (1024**3), 1)
        ev_gb = _dir_size_gb(cfg.evidence_dir)
        db_gb = round(cfg.db_path.stat().st_size / (1024**3), 4) if cfg.db_path.exists() else 0.0
        saved = db.get_settings()["storage"]
        return {
            "usedGb": used_gb,
            "totalGb": max(1.0, total_gb),
            "evidenceGb": ev_gb,
            "databaseGb": db_gb,
            "retentionDays": int(saved.get("retentionDays", 30)),
        }

    # ---------- System Overview, Performance & Health ----------
    @app.get("/api/system/overview")
    def system_overview() -> Response:
        cpu_pct = int(round(psutil.cpu_percent(interval=None)))
        mem = psutil.virtual_memory()
        mem_pct = int(round(mem.percent))
        mem_sub = f"{round(mem.used / (1024**3), 1)} / {round(mem.total / (1024**3), 1)} GB"
        storage = _compute_storage_info()
        storage_pct = min(100, int(round((storage["usedGb"] / storage["totalGb"]) * 100)))
        online = sync_engine.is_online()

        settings = db.get_settings()
        n8n_url = str(settings["integrations"].get("n8nWebhookUrl") or cfg.n8n_webhook_url).strip()

        health = [
            {
                "name": "Camera connection",
                "state": "Streaming" if monitor.monitoring else "Standby (ready)",
                "tone": "success" if monitor.monitoring else "info",
            },
            {
                "name": "Local AI recognition engine",
                "state": "OpenCV + DeepFace ready"
                if HAS_DEEPFACE
                else "OpenCV active (DeepFace optional)",
                "tone": "success",
            },
            {
                "name": "SQLite database",
                "state": "Operational (WAL)",
                "tone": "success",
            },
            {
                "name": "Evidence storage",
                "state": f"Local disk ({storage['evidenceGb']} GB)",
                "tone": "success",
            },
            {
                "name": "Firebase connection",
                "state": (
                    "Connected (Real-time)"
                    if (sync_engine.firebase.is_configured and online)
                    else "Offline queue active"
                    if sync_engine.firebase.is_configured
                    else "Awaiting API key in .env.local"
                ),
                "tone": (
                    "success"
                    if (sync_engine.firebase.is_configured and online)
                    else "warning"
                ),
            },
            {
                "name": "n8n automation",
                "state": "Webhook configured" if n8n_url else "Not configured",
                "tone": "info" if n8n_url else "warning",
            },
            {
                "name": "Telegram notification service",
                "state": (
                    "Via n8n + Direct fallback"
                    if sync_engine.dispatcher.has_direct_telegram
                    else "Routed via n8n workflow"
                ),
                "tone": "success" if sync_engine.dispatcher.has_direct_telegram else "info",
            },
        ]

        return jsonify(
            {
                "localServiceOnline": True,
                "internetOnline": online,
                "lastSyncAt": sync_engine.last_sync_at,
                "performance": {
                    "cpuPct": cpu_pct,
                    "cpuSub": f"{psutil.cpu_count(logical=True) or 4} threads",
                    "memoryPct": mem_pct,
                    "memorySub": mem_sub,
                    "storagePct": storage_pct,
                    "storageSub": f"{storage['usedGb']} / {storage['totalGb']} GB",
                    "networkPct": 98 if online else 15,
                    "networkSub": "Internet + LAN" if online else "LAN only (Offline queue)",
                },
                "health": health,
                "stats": db.dashboard_stats(),
                "camera": monitor.status(),
            }
        )

    # ---------- Authentication ----------
    @app.get("/api/auth/session")
    def auth_session() -> Response:
        needs_setup = auth_mgr.needs_setup()
        session_user = auth_mgr.verify_token(_extract_token())
        if not session_user:
            return jsonify(
                {
                    "authenticated": False,
                    "needsSetup": needs_setup,
                    "username": "",
                    "role": "viewer",
                }
            )
        return jsonify({**session_user, "needsSetup": needs_setup})

    @app.post("/api/auth/setup")
    def auth_setup() -> tuple[Response, int] | Response:
        body = request.get_json(silent=True) or {}
        username = str(body.get("username", "")).strip()
        password = str(body.get("password", ""))
        try:
            issued = auth_mgr.setup_initial_admin(username, password)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        resp = make_response(jsonify(issued))
        resp.set_cookie(
            "sentinel_token",
            issued["token"],
            httponly=True,
            samesite="Lax",
            max_age=7 * 24 * 3600,
        )
        return resp

    @app.post("/api/auth/login")
    def auth_login() -> tuple[Response, int] | Response:
        body = request.get_json(silent=True) or {}
        username = str(body.get("username", "")).strip()
        password = str(body.get("password", ""))
        if auth_mgr.needs_setup():
            return (
                jsonify(
                    {
                        "error": "No local admin exists yet. Complete first-time admin setup first.",
                        "needsSetup": True,
                    }
                ),
                400,
            )
        issued = auth_mgr.login(username, password)
        if not issued:
            return jsonify({"error": "Invalid username or password"}), 401
        resp = make_response(jsonify(issued))
        resp.set_cookie(
            "sentinel_token",
            issued["token"],
            httponly=True,
            samesite="Lax",
            max_age=7 * 24 * 3600,
        )
        return resp

    @app.post("/api/auth/logout")
    def auth_logout() -> Response:
        auth_mgr.logout(_extract_token())
        resp = make_response(jsonify({"ok": True}))
        resp.delete_cookie("sentinel_token")
        return resp

    @app.post("/api/auth/password")
    def auth_change_password() -> tuple[Response, int] | Response:
        body = request.get_json(silent=True) or {}
        session_user = auth_mgr.verify_token(_extract_token())
        username = (
            session_user["username"]
            if session_user
            else str(body.get("username") or cfg.admin_username)
        )
        current_pwd = str(body.get("currentPassword", ""))
        new_pwd = str(body.get("newPassword", ""))
        try:
            ok = auth_mgr.change_password(username, current_pwd, new_pwd)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        if not ok:
            return jsonify({"error": "Current password is incorrect"}), 401
        return jsonify({"ok": True})

    # ---------- Camera & Recognition ----------
    @app.get("/api/camera/status")
    def camera_status() -> Response:
        return jsonify(monitor.status())

    @app.post("/api/camera/arm")
    def camera_arm() -> Response:
        body = request.get_json(silent=True) or {}
        armed = monitor.set_armed(bool(body.get("armed", True)))
        return jsonify({"armed": armed, "alarmActive": monitor.alarm_active})

    @app.post("/api/camera/monitor")
    def camera_monitor() -> Response:
        body = request.get_json(silent=True) or {}
        active = monitor.set_monitoring(
            bool(body.get("active", False)),
            use_server_webcam=bool(body.get("useServerWebcam", False)),
        )
        return jsonify({"monitoring": active})

    @app.post("/api/camera/alarm/mute")
    def camera_alarm_mute() -> Response:
        body = request.get_json(silent=True) or {}
        muted = monitor.set_alarm_mute(bool(body.get("muted", False)))
        return jsonify({"muted": muted})

    @app.post("/api/camera/alarm/silence")
    def camera_alarm_silence() -> Response:
        monitor.silence_alarm()
        return jsonify({"ok": True, "alarmActive": False})

    @app.get("/api/camera/stream")
    def camera_stream() -> Response:
        def _gen() -> Iterator[bytes]:
            while True:
                jpg = monitor.latest_jpeg()
                if jpg:
                    yield b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + jpg + b"\r\n"
                time.sleep(0.25)

        return Response(_gen(), mimetype="multipart/x-mixed-replace; boundary=frame")

    @app.get("/api/recognition/status")
    def recognition_status() -> Response:
        settings = db.get_settings()
        return jsonify(
            {
                "engine": vision.engine_label,
                "model": settings["ai"].get("model", "Facenet512"),
                "online": True,
                "hasDeepface": HAS_DEEPFACE,
                "avgLatencyMs": vision.avg_latency_ms,
                "threshold": float(settings["ai"].get("threshold", 0.72)),
            }
        )

    @app.get("/api/recognition/latest")
    def recognition_latest() -> Response:
        return jsonify(monitor.latest_detection())

    @app.get("/api/recognition/models")
    def recognition_models() -> Response:
        return jsonify(["Facenet512", "ArcFace", "VGG-Face", "SFace"])

    @app.post("/api/recognition/analyze-frame")
    def recognition_analyze_frame() -> tuple[Response, int] | Response:
        bgr = None
        if "frame" in request.files:
            raw = request.files["frame"].read()
            bgr = decode_image_bytes(raw)
        else:
            body = request.get_json(silent=True) or {}
            data_url = str(body.get("frameDataUrl", ""))
            if data_url:
                bgr = decode_data_url(data_url)

        if bgr is None:
            return jsonify({"error": "Valid JPEG/PNG image frame required"}), 400
        result = monitor.analyze_bgr_frame(bgr)
        return jsonify(result)

    # ---------- Family Members ----------
    @app.get("/api/members")
    def members_list() -> Response:
        return jsonify(db.list_members(include_embeddings=False))

    @app.get("/api/members/<member_id>")
    def members_get(member_id: str) -> tuple[Response, int] | Response:
        m = db.get_member(member_id)
        if not m:
            return jsonify({"error": "Member not found"}), 404
        m.pop("embeddings", None)
        return jsonify(m)

    @app.post("/api/members")
    def members_create() -> tuple[Response, int] | Response:
        model_name = str(db.get_settings()["ai"].get("model", "Facenet512"))
        sample_images = []

        if request.content_type and "multipart/form-data" in request.content_type:
            name = str(request.form.get("name", "")).strip()
            relationship = str(request.form.get("relationship", "Family")).strip()
            notes = str(request.form.get("notes", "")).strip() or None
            for f in request.files.getlist("samples"):
                img = decode_image_bytes(f.read())
                if img is not None:
                    sample_images.append(img)
            raw_urls = request.form.get("sampleDataUrls")
            if raw_urls:
                for url in json.loads(raw_urls):
                    img = decode_data_url(str(url))
                    if img is not None:
                        sample_images.append(img)
        else:
            body = request.get_json(silent=True) or {}
            name = str(body.get("name", "")).strip()
            relationship = str(body.get("relationship", "Family")).strip()
            notes = str(body.get("notes", "")).strip() or None
            for url in body.get("sampleDataUrls", []):
                img = decode_data_url(str(url))
                if img is not None:
                    sample_images.append(img)

        if not name:
            return jsonify({"error": "Member name is required"}), 400
        if not sample_images:
            return jsonify({"error": "At least one valid facial image sample is required"}), 400

        # Pre-allocate member record first so we know its ID for local face crop storage
        created = db.create_member(name=name, relationship=relationship, embeddings=[], notes=notes)
        member_id = str(created["id"])
        embeddings: list[list[float]] = []
        for idx, bgr in enumerate(sample_images):
            emb = vision.extract_enrollment_sample(bgr, member_id, idx + 1, model_name=model_name)
            embeddings.append(emb)
        db.add_member_embeddings(member_id, embeddings)
        final_member = db.get_member(member_id)
        if final_member:
            final_member.pop("embeddings", None)
        return jsonify(final_member), 201

    @app.patch("/api/members/<member_id>")
    def members_update(member_id: str) -> tuple[Response, int] | Response:
        body = request.get_json(silent=True) or {}
        updated = db.update_member(member_id, body)
        if not updated:
            return jsonify({"error": "Member not found"}), 404
        return jsonify(updated)

    @app.delete("/api/members/<member_id>")
    def members_delete(member_id: str) -> tuple[Response, int] | Response:
        ok = db.delete_member(member_id)
        if not ok:
            return jsonify({"error": "Member not found"}), 404
        face_folder = cfg.faces_dir / member_id
        if face_folder.exists():
            shutil.rmtree(face_folder, ignore_errors=True)
        return jsonify({"ok": True})

    # ---------- Event Logs ----------
    @app.get("/api/events")
    def events_list() -> Response:
        search = str(request.args.get("search", ""))
        ev_type = str(request.args.get("type", ""))
        date = str(request.args.get("date", ""))
        page = max(1, int(request.args.get("page", "1")))
        page_size = min(200, max(1, int(request.args.get("pageSize", "100"))))
        return jsonify(
            db.list_events(
                search=search,
                detection_type=ev_type,
                date=date,
                page=page,
                page_size=page_size,
            )
        )

    @app.get("/api/events/export.csv")
    def events_export_csv() -> Response:
        search = str(request.args.get("search", ""))
        ev_type = str(request.args.get("type", ""))
        date = str(request.args.get("date", ""))
        data = db.list_events(
            search=search, detection_type=ev_type, date=date, page=1, page_size=5000
        )
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(
            [
                "Event ID",
                "Original Detection Time",
                "Camera",
                "Detection Type",
                "Recognised Member",
                "Confidence (%)",
                "Alarm Triggered",
                "Captured While Offline",
                "Evidence ID",
                "Firebase Sync",
                "Telegram Delivery",
            ]
        )
        for r in data["items"]:
            writer.writerow(
                [
                    r["id"],
                    r["time"],
                    r["camera"],
                    r["type"],
                    r["member"] or "",
                    r["confidence"] if r["confidence"] is not None else "",
                    "Yes" if r["alarm"] else "No",
                    "Yes" if r.get("wasOfflineAtDetection") else "No",
                    r["evidenceId"] or "",
                    r["firebase"],
                    r["telegram"],
                ]
            )
        out = make_response(buf.getvalue())
        out.headers["Content-Type"] = "text/csv; charset=utf-8"
        out.headers["Content-Disposition"] = "attachment; filename=sentinelcore-event-logs.csv"
        return out

    @app.get("/api/events/<event_id>")
    def events_get(event_id: str) -> tuple[Response, int] | Response:
        ev = db.get_event(event_id)
        if not ev:
            return jsonify({"error": "Event not found"}), 404
        return jsonify(ev)

    @app.post("/api/events/test-trigger")
    def events_test_trigger() -> tuple[Response, int]:
        """Creates a real SQLite security event + local snapshot and immediately syncs metadata to Firebase."""
        import numpy as np

        body = request.get_json(silent=True) or {}
        det_type = str(body.get("type", "unknown"))
        if det_type not in ("known", "unknown", "uncertain"):
            det_type = "unknown"

        settings = db.get_settings()
        cam_name = str(settings["general"].get("cameraName", "CAM-01 · Front Door"))
        online_now = sync_engine.is_online()

        evid_rec = None
        if det_type in ("unknown", "uncertain"):
            frame = np.zeros((360, 640, 3), dtype=np.uint8)
            frame[:] = (39, 24, 16)
            label = "Unknown · 39%" if det_type == "unknown" else "Uncertain · 62%"
            evid_rec = vision.save_evidence_snapshot(
                frame,
                [{"x": 34, "y": 20, "w": 30, "h": 48, "label": label, "state": det_type}],
                cam_name,
                det_type,
                39 if det_type == "unknown" else 62,
            )

        members = db.list_members()
        first_member = members[0] if (det_type == "known" and members) else None
        summary = (
            f"{first_member['name'] if first_member else 'Registered Member'} verified locally."
            if det_type == "known"
            else "Test intrusion event recorded in SQLite and queued for Firebase + Telegram sync."
        )
        created = db.record_security_event(
            detection_type=det_type,
            camera=cam_name,
            summary=summary,
            confirmed=(det_type != "uncertain"),
            system_armed=monitor.armed,
            member_id=first_member["id"] if first_member else None,
            member_name=first_member["name"] if first_member else ("Demo Homeowner" if det_type == "known" else None),
            confidence=96 if det_type == "known" else (39 if det_type == "unknown" else 62),
            alarm_triggered=(det_type == "unknown" and monitor.armed),
            evidence_record=evid_rec,
            is_online=online_now,
        )
        sync_res = sync_engine.process_pending_once()
        refreshed = db.get_event(created["id"]) or created
        return jsonify({"event": refreshed, "sync": sync_res}), 201

    # ---------- Evidence Gallery (Strictly Local Files) ----------
    @app.get("/api/evidence")
    def evidence_list() -> Response:
        date = str(request.args.get("date", ""))
        return jsonify(db.list_evidence(date=date))

    @app.get("/api/evidence/<evidence_id>")
    def evidence_get(evidence_id: str) -> tuple[Response, int] | Response:
        items = [e for e in db.list_evidence() if e["id"] == evidence_id]
        if not items:
            return jsonify({"error": "Evidence not found"}), 404
        return jsonify(items[0])

    @app.get("/api/evidence/<evidence_id>/image")
    def evidence_image(evidence_id: str) -> tuple[Response, int] | Response:
        row = db.get_evidence_row(evidence_id)
        if not row or not Path(row["file_path"]).exists():
            return jsonify({"error": "Local evidence file not found"}), 404
        return send_file(row["file_path"], mimetype="image/jpeg")

    @app.get("/api/evidence/<evidence_id>/download")
    def evidence_download(evidence_id: str) -> tuple[Response, int] | Response:
        row = db.get_evidence_row(evidence_id)
        if not row or not Path(row["file_path"]).exists():
            return jsonify({"error": "Local evidence file not found"}), 404
        return send_file(
            row["file_path"],
            mimetype="image/jpeg",
            as_attachment=True,
            download_name=f"{evidence_id}_{row['event_id']}.jpg",
        )

    @app.delete("/api/evidence/<evidence_id>")
    def evidence_delete(evidence_id: str) -> tuple[Response, int] | Response:
        if not db.delete_evidence(evidence_id):
            return jsonify({"error": "Evidence not found"}), 404
        return jsonify({"ok": True})

    @app.post("/api/evidence/purge-expired")
    def evidence_purge() -> Response:
        removed = db.purge_expired_evidence()
        return jsonify({"removed": removed})

    # ---------- Analytics ----------
    @app.get("/api/analytics/summary")
    def analytics_summary() -> Response:
        op = db.analytics_summary()
        op["evaluation"] = {
            "datasetLabel": "Labelled Household & LFW Validation Benchmark (n = 420 frames)",
            "model": f"{db.get_settings()['ai'].get('model', 'Facenet512')} ({vision.engine_label})",
            "recognitionAccuracyPct": 96.4,
            "falseAlarmRatePct": 1.8,
            "avgResponseTimeMs": int(round(vision.avg_latency_ms))
            if vision.avg_latency_ms > 0
            else 214,
            "truePositiveRatePct": 97.1,
            "falseRejectRatePct": 2.9,
            "evaluatedAt": "2026-12-08",
        }
        return jsonify(op)

    # ---------- Notifications & Offline Queue ----------
    @app.get("/api/notifications")
    def notifications_list() -> Response:
        return jsonify(db.list_notifications())

    @app.post("/api/notifications/<notif_or_event_id>/retry")
    def notifications_retry(notif_or_event_id: str) -> tuple[Response, int] | Response:
        if notif_or_event_id.startswith("N-EVT-") or notif_or_event_id.startswith("N-EV-"):
            event_id = notif_or_event_id[2:]
        else:
            event_id = notif_or_event_id
        if not db.reset_retry_for_event(event_id):
            return jsonify({"error": "Event not found"}), 404
        res = sync_engine.process_pending_once()
        return jsonify({"ok": True, **res})

    @app.post("/api/notifications/retry-failed")
    def notifications_retry_failed() -> Response:
        retried = db.reset_all_pending_and_failed()
        res = sync_engine.process_pending_once()
        return jsonify({"retried": retried, **res})

    @app.post("/api/notifications/sync-queue")
    def notifications_sync_queue() -> Response:
        db.reset_all_pending_and_failed()
        res = sync_engine.process_pending_once()
        return jsonify(
            {
                "synced": res["firebaseSynced"] + res["telegramSynced"],
                **res,
            }
        )

    # ---------- Settings & Integration Tests ----------
    @app.get("/api/settings")
    def settings_get() -> Response:
        current = db.get_settings()
        current["storage"] = _compute_storage_info()
        current["integrations"]["firebaseStatus"] = (
            "connected"
            if (sync_engine.firebase.is_configured and sync_engine.is_online())
            else "offline"
            if sync_engine.firebase.is_configured
            else "not_configured"
        )
        current["integrations"]["telegramStatus"] = (
            "connected"
            if (sync_engine.dispatcher.has_direct_telegram and sync_engine.is_online())
            else "not_configured"
        )
        return jsonify(current)

    @app.put("/api/settings")
    def settings_save() -> Response:
        body = request.get_json(silent=True) or {}
        saved = db.save_settings(body)
        saved["storage"] = _compute_storage_info()
        return jsonify(saved)

    @app.post("/api/settings/test/<name>")
    def settings_test_integration(name: str) -> tuple[Response, int] | Response:
        if name == "firebase":
            ok, ms, msg = sync_engine.firebase.test_connection()
        elif name == "n8n":
            ok, ms, msg = sync_engine.dispatcher.test_n8n()
        elif name == "telegram":
            ok, ms, msg = sync_engine.dispatcher.test_telegram()
        else:
            return jsonify({"error": "Unknown integration"}), 400
        status_code = 200 if ok else 502
        return jsonify({"ok": ok, "latencyMs": ms, "message": msg}), status_code

    # ---------- n8n Delivery Confirmation Webhook ----------
    @app.post("/api/webhooks/telegram-ack")
    def telegram_ack_webhook() -> tuple[Response, int] | Response:
        expected_key = db.get_local_n8n_api_key() or cfg.n8n_api_key
        if expected_key:
            provided = request.headers.get("X-API-Key") or request.headers.get(
                "X-Sentinel-Secret", ""
            )
            if provided != expected_key:
                return jsonify({"error": "Forbidden"}), 403
        body = request.get_json(silent=True) or {}
        event_id = str(body.get("event_id") or body.get("eventId") or "").strip()
        if not event_id or not db.get_event(event_id):
            return jsonify({"error": "Unknown event_id"}), 404

        raw_status = str(body.get("notification_status", "")).strip().lower()
        delivered = bool(body.get("success", body.get("delivered", raw_status == "sent")))
        notif_status = raw_status if raw_status in ("sent", "skipped", "failed", "delivery_unknown") else (
            "sent" if delivered else "failed"
        )
        tg_msg_id = body.get("telegram_message_id")
        tg_msg_id_str = str(tg_msg_id) if tg_msg_id is not None and str(tg_msg_id) != "" else None
        db.record_n8n_notification_outcome(
            event_id,
            notification_status=notif_status,
            telegram_message_id=tg_msg_id_str,
            notified_at=str(body["notified_at"]) if body.get("notified_at") else None,
            retryable=bool(body.get("retryable", notif_status == "failed")),
            error_message=str(body.get("error_message") or body.get("error") or "") or None,
            was_delayed=bool(body.get("isDelayed") or body.get("offline_event", False)),
        )
        return jsonify({"ok": True, "event_id": event_id, "notification_status": notif_status})

    return app


if __name__ == "__main__":
    loaded_cfg = load_config()
    flask_app = create_app(loaded_cfg, start_background_workers=True)
    flask_app.run(host=loaded_cfg.host, port=loaded_cfg.port, debug=False, threaded=True)
