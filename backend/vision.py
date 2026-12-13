from __future__ import annotations

import base64
import math
import threading
import time
from pathlib import Path
from typing import Any, Callable

import cv2
import numpy as np

from .database import SentinelDatabase, generate_evidence_id, now_local_str

try:
    from deepface import DeepFace  # type: ignore[import-not-found]

    HAS_DEEPFACE = True
except Exception:
    DeepFace = None
    HAS_DEEPFACE = False


def decode_image_bytes(raw: bytes) -> np.ndarray | None:
    arr = np.frombuffer(raw, dtype=np.uint8)
    if arr.size == 0:
        return None
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    return img


def decode_data_url(data_url: str) -> np.ndarray | None:
    payload = data_url.split(",", 1)[1] if "," in data_url else data_url
    try:
        raw = base64.b64decode(payload)
    except Exception:
        return None
    return decode_image_bytes(raw)


def l2_normalize(vec: list[float]) -> list[float]:
    norm = math.sqrt(sum(v * v for v in vec))
    if norm <= 1e-12:
        return vec
    return [round(v / norm, 6) for v in vec]


def cosine_similarity(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na <= 1e-12 or nb <= 1e-12:
        return 0.0
    return max(0.0, min(1.0, dot / (na * nb)))


class VisionEngine:
    """Local OpenCV face detection + DeepFace (or OpenCV fallback) facial embedding engine."""

    def __init__(self, faces_dir: Path, evidence_dir: Path) -> None:
        self.faces_dir = faces_dir
        self.evidence_dir = evidence_dir
        self._lock = threading.Lock()
        self.avg_latency_ms: float = 0.0
        self._cascade: Any = None
        self._yunet: Any = None

        yunet_model = self.faces_dir.parent / "models" / "face_detection_yunet_2023mar.onnx"
        if yunet_model.exists() and hasattr(cv2, "FaceDetectorYN_create"):
            try:
                self._yunet = cv2.FaceDetectorYN_create(str(yunet_model), "", (320, 320), 0.75, 0.3, 5000)
            except Exception:
                self._yunet = None

        if hasattr(cv2, "CascadeClassifier") and hasattr(cv2, "data"):
            cascade_path = cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
            if Path(cascade_path).exists():
                self._cascade = cv2.CascadeClassifier(cascade_path)

    @property
    def engine_label(self) -> str:
        return "OpenCV + DeepFace" if HAS_DEEPFACE else "OpenCV Local Engine (DeepFace ready)"

    def detect_faces(self, bgr: np.ndarray) -> list[tuple[int, int, int, int]]:
        ih, iw = bgr.shape[:2]
        if ih < 32 or iw < 32:
            return []

        # 1. DeepFace neural detector when installed
        if HAS_DEEPFACE and DeepFace is not None:
            try:
                extracted = DeepFace.extract_faces(
                    img_path=bgr,
                    enforce_detection=True,
                )
                boxes: list[tuple[int, int, int, int]] = []
                for item in extracted:
                    area = item.get("facial_area", {})
                    w, h = int(area.get("w", 0)), int(area.get("h", 0))
                    if w >= 36 and h >= 36:
                        boxes.append((int(area.get("x", 0)), int(area.get("y", 0)), w, h))
                if boxes:
                    boxes.sort(key=lambda r: r[2] * r[3], reverse=True)
                    return boxes
            except Exception:
                pass

        # 2. OpenCV 5 YuNet ONNX detector when local ONNX weights are present
        if self._yunet is not None:
            with self._lock:
                self._yunet.setInputSize((iw, ih))
                _, faces = self._yunet.detect(bgr)
            if faces is not None and len(faces) > 0:
                yboxes = [
                    (max(0, int(f[0])), max(0, int(f[1])), int(f[2]), int(f[3]))
                    for f in faces
                    if int(f[2]) >= 36 and int(f[3]) >= 36
                ]
                yboxes.sort(key=lambda r: r[2] * r[3], reverse=True)
                return yboxes

        # 3. OpenCV 4 Haar Cascade detector when available
        if self._cascade is not None:
            gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
            gray = cv2.equalizeHist(gray)
            with self._lock:
                rects = self._cascade.detectMultiScale(
                    gray,
                    scaleFactor=1.12,
                    minNeighbors=5,
                    minSize=(48, 48),
                )
            if rects is not None and len(rects) > 0:
                cboxes = [(int(x), int(y), int(w), int(h)) for (x, y, w, h) in rects]
                cboxes.sort(key=lambda r: r[2] * r[3], reverse=True)
                return cboxes

        # 4. Zero-dependency OpenCV 5 YCrCb skin + aspect-ratio face region detector
        ycrcb = cv2.cvtColor(bgr, cv2.COLOR_BGR2YCrCb)
        mask = cv2.inRange(ycrcb, np.array([40, 133, 77], dtype=np.uint8), np.array([255, 173, 127], dtype=np.uint8))
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7))
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel)
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        min_area = max(2304, int(iw * ih * 0.02))
        max_area = int(iw * ih * 0.65)
        sboxes: list[tuple[int, int, int, int]] = []
        for cnt in contours:
            x, y, w, h = cv2.boundingRect(cnt)
            area = w * h
            aspect = h / float(max(1, w))
            if min_area <= area <= max_area and 0.85 <= aspect <= 1.95:
                sboxes.append((int(x), int(y), int(w), int(h)))
        sboxes.sort(key=lambda r: r[2] * r[3], reverse=True)
        return sboxes[:3]

    def compute_embedding(self, face_bgr: np.ndarray, model_name: str = "Facenet512") -> list[float]:
        if HAS_DEEPFACE and DeepFace is not None:
            try:
                reps = DeepFace.represent(
                    img_path=face_bgr,
                    model_name=model_name,
                    enforce_detection=False,
                    detector_backend="skip",
                )
                if reps and isinstance(reps, list) and "embedding" in reps[0]:
                    return l2_normalize([float(x) for x in reps[0]["embedding"]])
            except Exception:
                pass

        # Deterministic local OpenCV 128-D normalized spatial + gradient face descriptor
        gray = cv2.cvtColor(face_bgr, cv2.COLOR_BGR2GRAY)
        clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(4, 4))
        eq = clahe.apply(cv2.resize(gray, (64, 64), interpolation=cv2.INTER_AREA))
        small = cv2.resize(eq, (8, 8), interpolation=cv2.INTER_AREA).astype(np.float32).flatten()
        gx = cv2.Sobel(eq, cv2.CV_32F, 1, 0, ksize=3)
        gy = cv2.Sobel(eq, cv2.CV_32F, 0, 1, ksize=3)
        mag = cv2.magnitude(gx, gy)
        mag_grid = cv2.resize(mag, (8, 8), interpolation=cv2.INTER_AREA).flatten()
        vec = np.concatenate([small / 255.0, mag_grid / (float(np.max(mag_grid)) + 1e-5)])
        return l2_normalize([float(v) for v in vec.tolist()])

    def extract_enrollment_sample(
        self,
        bgr: np.ndarray,
        member_id: str,
        sample_idx: int,
        model_name: str = "Facenet512",
    ) -> list[float]:
        boxes = self.detect_faces(bgr)
        if boxes:
            x, y, w, h = boxes[0]
            crop = bgr[max(0, y) : y + h, max(0, x) : x + w]
        else:
            # Center crop when pre-cropped sample or simulated frame is submitted
            ih, iw = bgr.shape[:2]
            cx, cy = iw // 4, ih // 6
            crop = bgr[cy : ih - cy, cx : iw - cx]
            if crop.size == 0:
                crop = bgr

        member_folder = self.faces_dir / member_id
        member_folder.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(member_folder / f"sample_{sample_idx:02d}.jpg"), crop)
        return self.compute_embedding(crop, model_name=model_name)

    def save_evidence_snapshot(
        self,
        bgr: np.ndarray,
        boxes_meta: list[dict[str, Any]],
        camera_name: str,
        detection_type: str,
        confidence: int,
    ) -> dict[str, Any]:
        annotated = bgr.copy()
        ih, iw = annotated.shape[:2]
        for b in boxes_meta:
            px = int((float(b["x"]) / 100.0) * iw)
            py = int((float(b["y"]) / 100.0) * ih)
            pw = int((float(b["w"]) / 100.0) * iw)
            ph = int((float(b["h"]) / 100.0) * ih)
            color = (
                (34, 197, 94)
                if b["state"] == "known"
                else (68, 68, 239)
                if b["state"] == "unknown"
                else (11, 158, 245)
            )
            cv2.rectangle(annotated, (px, py), (px + pw, py + ph), color, 2)
            cv2.putText(
                annotated,
                str(b["label"]),
                (px, max(20, py - 8)),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.55,
                color,
                2,
                cv2.LINE_AA,
            )

        stamp = now_local_str()
        cv2.putText(
            annotated,
            f"{camera_name} | {stamp}",
            (12, ih - 14),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.5,
            (240, 240, 240),
            1,
            cv2.LINE_AA,
        )

        evid_id = generate_evidence_id()
        out_path = self.evidence_dir / f"{evid_id}.jpg"
        cv2.imwrite(str(out_path), annotated, [int(cv2.IMWRITE_JPEG_QUALITY), 88])
        size_kb = max(1, int(out_path.stat().st_size // 1024)) if out_path.exists() else 1
        return {
            "id": evid_id,
            "file_path": str(out_path),
            "file_size_kb": size_kb,
            "resolution": f"{iw}×{ih}",
            "type": detection_type,
            "confidence": confidence,
        }


class SecurityMonitor:
    """
    Coordinates live facial recognition, intrusion confirmation windows,
    local siren alarm state, evidence capture, and SQLite event logging.
    """

    def __init__(
        self,
        db: SentinelDatabase,
        vision: VisionEngine,
        camera_index: int = 0,
        is_online_fn: Callable[[], bool] | None = None,
        on_new_event_fn: Callable[[dict[str, Any]], None] | None = None,
    ) -> None:
        self.db = db
        self.vision = vision
        self.camera_index = camera_index
        self.is_online_fn = is_online_fn or (lambda: False)
        self.on_new_event_fn = on_new_event_fn

        cfg = self.db.get_settings()
        self.armed: bool = bool(cfg["security"].get("armedByDefault", True))
        self.monitoring: bool = False
        self.alarm_muted: bool = False
        self.alarm_active: bool = False

        self._unknown_since: float | None = None
        self._last_intrusion_alert_ep: float = 0.0
        self._last_known_log_by_member: dict[str, float] = {}
        self._last_uncertain_log_ep: float = 0.0

        self._latest_frame_jpeg: bytes | None = None
        self._latest_result: dict[str, Any] = {
            "timestamp": now_local_str(),
            "state": "none",
            "memberId": None,
            "memberName": None,
            "confidence": None,
            "alarmActive": False,
            "boxes": [],
        }

        self._cap_thread: threading.Thread | None = None
        self._cap_stop = threading.Event()
        self.opencv_camera_open: bool = False

    def status(self) -> dict[str, Any]:
        cfg = self.db.get_settings()
        return {
            "cameraName": cfg["general"].get("cameraName", "CAM-01 · Front Door"),
            "connected": self.monitoring or self.opencv_camera_open,
            "opencvHardwareActive": self.opencv_camera_open,
            "monitoring": self.monitoring,
            "armed": self.armed,
            "alarmMuted": self.alarm_muted,
            "alarmActive": self.alarm_active,
            "fps": 10 if self.monitoring else 0,
            "resolution": "640×480",
        }

    def set_armed(self, armed: bool) -> bool:
        self.armed = bool(armed)
        if not self.armed:
            self.alarm_active = False
            self._unknown_since = None
        return self.armed

    def set_alarm_mute(self, muted: bool) -> bool:
        self.alarm_muted = bool(muted)
        return self.alarm_muted

    def silence_alarm(self) -> None:
        self.alarm_active = False
        self._unknown_since = None

    def set_monitoring(self, active: bool, use_server_webcam: bool = False) -> bool:
        self.monitoring = bool(active)
        if not self.monitoring:
            self._unknown_since = None
            self.stop_server_webcam()
        elif use_server_webcam:
            self.start_server_webcam()
        return self.monitoring

    def start_server_webcam(self) -> None:
        if self._cap_thread and self._cap_thread.is_alive():
            return
        self._cap_stop.clear()
        self._cap_thread = threading.Thread(target=self._server_webcam_loop, daemon=True)
        self._cap_thread.start()

    def stop_server_webcam(self) -> None:
        self._cap_stop.set()
        self.opencv_camera_open = False

    def _server_webcam_loop(self) -> None:
        cap = cv2.VideoCapture(self.camera_index)
        if not cap.isOpened():
            self.opencv_camera_open = False
            return
        self.opencv_camera_open = True
        try:
            while not self._cap_stop.is_set() and self.monitoring:
                ok, frame = cap.read()
                if not ok or frame is None:
                    time.sleep(0.1)
                    continue
                self.analyze_bgr_frame(frame)
                time.sleep(0.25)
        finally:
            cap.release()
            self.opencv_camera_open = False

    def latest_jpeg(self) -> bytes | None:
        return self._latest_frame_jpeg

    def latest_detection(self) -> dict[str, Any]:
        return dict(self._latest_result)

    def _trigger_local_beep(self) -> None:
        if self.alarm_muted:
            return
        try:
            import winsound

            threading.Thread(target=lambda: winsound.Beep(1800, 350), daemon=True).start()
        except Exception:
            pass

    def analyze_bgr_frame(self, bgr: np.ndarray) -> dict[str, Any]:
        t0 = time.perf_counter()
        self.monitoring = True
        cfg = self.db.get_settings()
        model_name = str(cfg["ai"].get("model", "Facenet512"))
        threshold = float(cfg["ai"].get("threshold", 0.72))
        uncertain_floor = max(0.45, threshold - 0.18)
        confirm_sec = float(cfg["ai"].get("confirmationSeconds", 3))
        cooldown_sec = float(cfg["ai"].get("cooldownSeconds", 30))
        camera_name = str(cfg["general"].get("cameraName", "CAM-01 · Front Door"))
        auto_evidence = bool(cfg["security"].get("autoEvidenceCapture", True))

        ih, iw = bgr.shape[:2]
        rects = self.vision.detect_faces(bgr)
        enrolled_members = self.db.list_members(include_embeddings=True)

        boxes_out: list[dict[str, Any]] = []
        primary_state = "none"
        primary_member_id: str | None = None
        primary_member_name: str | None = None
        primary_conf: int | None = None

        for (x, y, w, h) in rects[:4]:
            crop = bgr[max(0, y) : y + h, max(0, x) : x + w]
            emb = self.vision.compute_embedding(crop, model_name=model_name)

            best_score = 0.0
            best_member: dict[str, Any] | None = None
            for m in enrolled_members:
                for sample_emb in m.get("embeddings", []):
                    score = cosine_similarity(emb, sample_emb)
                    if score > best_score:
                        best_score = score
                        best_member = m

            conf_pct = int(round(best_score * 100))
            if best_member is not None and best_score >= threshold:
                state = "known"
                label = f"{best_member['name']} · {conf_pct}%"
                m_id = str(best_member["id"])
                m_name = str(best_member["name"])
            elif best_member is not None and best_score >= uncertain_floor:
                state = "uncertain"
                label = f"Uncertain ({best_member['name']}?) · {conf_pct}%"
                m_id = None
                m_name = None
            else:
                state = "unknown"
                conf_pct = conf_pct if enrolled_members else 35
                label = f"Unknown · {conf_pct}%"
                m_id = None
                m_name = None

            boxes_out.append(
                {
                    "x": round((x / iw) * 100, 2),
                    "y": round((y / ih) * 100, 2),
                    "w": round((w / iw) * 100, 2),
                    "h": round((h / ih) * 100, 2),
                    "label": label,
                    "state": state,
                    "confidence": conf_pct,
                    "memberId": m_id,
                    "memberName": m_name,
                }
            )

        # Prioritise alert severity if multiple faces appear: unknown > uncertain > known > none
        severity = {"unknown": 3, "uncertain": 2, "known": 1, "none": 0}
        for b in boxes_out:
            if severity[b["state"]] > severity[primary_state]:
                primary_state = b["state"]
                primary_conf = b["confidence"]
                primary_member_id = b["memberId"]
                primary_member_name = b["memberName"]

        now_ep = time.time()
        logged_event: dict[str, Any] | None = None

        if primary_state == "unknown" and self.armed:
            if self._unknown_since is None:
                self._unknown_since = now_ep
            elapsed_unknown = now_ep - self._unknown_since
            # Trigger once confirmation window is met (or immediately if confirm_sec <= 0.5)
            if elapsed_unknown >= max(0.0, confirm_sec) and (
                now_ep - self._last_intrusion_alert_ep >= cooldown_sec
            ):
                self._last_intrusion_alert_ep = now_ep
                self.alarm_active = True
                self._trigger_local_beep()
                evid_rec = (
                    self.vision.save_evidence_snapshot(
                        bgr, boxes_out, camera_name, "unknown", int(primary_conf or 35)
                    )
                    if auto_evidence
                    else None
                )
                online_now = self.is_online_fn()
                logged_event = self.db.record_security_event(
                    detection_type="unknown",
                    camera=camera_name,
                    summary="Confirmed unfamiliar individual detected. Local alarm activated and local snapshot saved.",
                    confirmed=True,
                    system_armed=self.armed,
                    confidence=primary_conf,
                    alarm_triggered=True,
                    evidence_record=evid_rec,
                    is_online=online_now,
                )
        else:
            self._unknown_since = None

        if primary_state == "uncertain" and self.armed:
            if now_ep - self._last_uncertain_log_ep >= cooldown_sec:
                self._last_uncertain_log_ep = now_ep
                evid_rec = (
                    self.vision.save_evidence_snapshot(
                        bgr, boxes_out, camera_name, "uncertain", int(primary_conf or 60)
                    )
                    if auto_evidence
                    else None
                )
                logged_event = self.db.record_security_event(
                    detection_type="uncertain",
                    camera=camera_name,
                    summary="Low-confidence facial match below household threshold. Saved for review.",
                    confirmed=False,
                    system_armed=self.armed,
                    confidence=primary_conf,
                    alarm_triggered=False,
                    evidence_record=evid_rec,
                    is_online=self.is_online_fn(),
                )

        if primary_state == "known" and primary_member_id and primary_member_name:
            last_m = self._last_known_log_by_member.get(primary_member_id, 0.0)
            if now_ep - last_m >= max(20.0, cooldown_sec):
                self._last_known_log_by_member[primary_member_id] = now_ep
                logged_event = self.db.record_security_event(
                    detection_type="known",
                    camera=camera_name,
                    summary=f"{primary_member_name} verified locally by {self.vision.engine_label}.",
                    confirmed=True,
                    system_armed=self.armed,
                    member_id=primary_member_id,
                    member_name=primary_member_name,
                    confidence=primary_conf,
                    alarm_triggered=False,
                    evidence_record=None,
                    is_online=self.is_online_fn(),
                )

        if logged_event and self.on_new_event_fn:
            self.on_new_event_fn(logged_event)

        ok_jpg, buf = cv2.imencode(".jpg", bgr, [int(cv2.IMWRITE_JPEG_QUALITY), 80])
        if ok_jpg:
            self._latest_frame_jpeg = buf.tobytes()

        latency_ms = (time.perf_counter() - t0) * 1000.0
        self.vision.avg_latency_ms = round(
            0.7 * self.vision.avg_latency_ms + 0.3 * latency_ms
            if self.vision.avg_latency_ms > 0
            else latency_ms,
            1,
        )

        self._latest_result = {
            "timestamp": now_local_str(),
            "state": primary_state,
            "memberId": primary_member_id,
            "memberName": primary_member_name,
            "confidence": primary_conf,
            "alarmActive": self.alarm_active,
            "latencyMs": self.vision.avg_latency_ms,
            "loggedEventId": logged_event["id"] if logged_event else None,
            "boxes": boxes_out,
        }
        return dict(self._latest_result)
