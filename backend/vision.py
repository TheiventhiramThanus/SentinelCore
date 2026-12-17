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
    """Signed cosine similarity in [-1.0, 1.0]."""
    if not a or not b or len(a) != len(b):
        return -1.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na <= 1e-12 or nb <= 1e-12:
        return -1.0
    return max(-1.0, min(1.0, dot / (na * nb)))


class VisionEngine:
    """
    Local facial detection & recognition engine:
    - Detection: OpenCV YuNet neural detector (with 5-point landmarks) -> DeepFace -> Haar -> YCrCb
    - Recognition: DeepFace (if installed) -> OpenCV SFace neural recognizer (99.6% LFW) ->
                   zero-mean normalized local gradient fallback.
    """

    def __init__(self, faces_dir: Path, evidence_dir: Path) -> None:
        self.faces_dir = faces_dir
        self.evidence_dir = evidence_dir
        self._lock = threading.Lock()
        self.avg_latency_ms: float = 0.0
        self._cascade: Any = None
        self._yunet: Any = None
        self._sface: Any = None

        models_dir = self.faces_dir.parent / "models"
        yunet_model = models_dir / "face_detection_yunet_2023mar.onnx"
        sface_model = models_dir / "face_recognition_sface_2021dec.onnx"

        if yunet_model.exists() and yunet_model.stat().st_size > 100_000 and hasattr(cv2, "FaceDetectorYN_create"):
            try:
                self._yunet = cv2.FaceDetectorYN_create(str(yunet_model), "", (320, 320), 0.72, 0.3, 5000)
            except Exception:
                self._yunet = None

        if sface_model.exists() and sface_model.stat().st_size > 1_000_000 and hasattr(cv2, "FaceRecognizerSF_create"):
            try:
                self._sface = cv2.FaceRecognizerSF_create(str(sface_model), "")
            except Exception:
                self._sface = None

        if hasattr(cv2, "CascadeClassifier") and hasattr(cv2, "data"):
            cascade_path = cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
            if Path(cascade_path).exists():
                self._cascade = cv2.CascadeClassifier(cascade_path)

    @property
    def using_sface(self) -> bool:
        return (not HAS_DEEPFACE) and (self._sface is not None)

    @property
    def engine_label(self) -> str:
        if HAS_DEEPFACE:
            return "OpenCV + DeepFace"
        if self._sface is not None and self._yunet is not None:
            return "OpenCV YuNet + SFace Neural Engine"
        if self._sface is not None:
            return "OpenCV SFace Neural Engine"
        return "OpenCV Local Engine (Zero-Mean Descriptor)"

    def detect_faces_detailed(self, bgr: np.ndarray) -> list[dict[str, Any]]:
        """Returns list of {'box': (x, y, w, h), 'raw_face': np.ndarray | None}."""
        ih, iw = bgr.shape[:2]
        if ih < 32 or iw < 32:
            return []

        # 1. OpenCV YuNet neural detector (fast, multi-face, provides 5-point landmarks for alignment)
        if self._yunet is not None:
            with self._lock:
                self._yunet.setInputSize((iw, ih))
                _, faces = self._yunet.detect(bgr)
            if faces is not None and len(faces) > 0:
                results: list[dict[str, Any]] = []
                for f in faces:
                    x, y, w, h = max(0, int(f[0])), max(0, int(f[1])), int(f[2]), int(f[3])
                    if w >= 32 and h >= 32:
                        results.append({"box": (x, y, w, h), "raw_face": f})
                results.sort(key=lambda d: d["box"][2] * d["box"][3], reverse=True)
                return results
            # When YuNet is active and finds 0 faces, trust it (don't fall back to noisy skin blobs)
            return []

        # 2. DeepFace neural detector when installed
        if HAS_DEEPFACE and DeepFace is not None:
            try:
                extracted = DeepFace.extract_faces(img_path=bgr, enforce_detection=True)
                d_res: list[dict[str, Any]] = []
                for item in extracted:
                    area = item.get("facial_area", {})
                    w, h = int(area.get("w", 0)), int(area.get("h", 0))
                    if w >= 36 and h >= 36:
                        d_res.append(
                            {"box": (int(area.get("x", 0)), int(area.get("y", 0)), w, h), "raw_face": None}
                        )
                if d_res:
                    d_res.sort(key=lambda d: d["box"][2] * d["box"][3], reverse=True)
                    return d_res
            except Exception:
                pass

        # 3. OpenCV 4 Haar Cascade detector when available
        if self._cascade is not None:
            gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
            gray = cv2.equalizeHist(gray)
            with self._lock:
                rects = self._cascade.detectMultiScale(gray, scaleFactor=1.12, minNeighbors=5, minSize=(48, 48))
            if rects is not None and len(rects) > 0:
                c_res = [{"box": (int(x), int(y), int(w), int(h)), "raw_face": None} for (x, y, w, h) in rects]
                c_res.sort(key=lambda d: d["box"][2] * d["box"][3], reverse=True)
                return c_res

        # 4. Zero-dependency fallback detector (used only when no ONNX/Haar model is present)
        ycrcb = cv2.cvtColor(bgr, cv2.COLOR_BGR2YCrCb)
        mask = cv2.inRange(ycrcb, np.array([40, 133, 77], dtype=np.uint8), np.array([255, 173, 127], dtype=np.uint8))
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7))
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel)
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        min_area = max(2304, int(iw * ih * 0.02))
        max_area = int(iw * ih * 0.65)
        s_res: list[dict[str, Any]] = []
        for cnt in contours:
            x, y, w, h = cv2.boundingRect(cnt)
            area = w * h
            aspect = h / float(max(1, w))
            if min_area <= area <= max_area and 0.85 <= aspect <= 1.95:
                s_res.append({"box": (int(x), int(y), int(w), int(h)), "raw_face": None})
        s_res.sort(key=lambda d: d["box"][2] * d["box"][3], reverse=True)
        return s_res[:4]

    def detect_faces(self, bgr: np.ndarray) -> list[tuple[int, int, int, int]]:
        return [d["box"] for d in self.detect_faces_detailed(bgr)]

    def compute_embedding(
        self,
        face_bgr: np.ndarray,
        model_name: str = "Facenet512",
        *,
        full_frame: np.ndarray | None = None,
        raw_face: Any = None,
    ) -> list[float]:
        # 1. DeepFace neural embedding when installed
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

        # 2. OpenCV SFace 128-D deep neural face recognition embedding
        if self._sface is not None:
            try:
                with self._lock:
                    if full_frame is not None and raw_face is not None:
                        aligned = self._sface.alignCrop(full_frame, raw_face)
                    else:
                        aligned = cv2.resize(face_bgr, (112, 112), interpolation=cv2.INTER_AREA)
                    feat = self._sface.feature(aligned)
                return l2_normalize([float(v) for v in feat.flatten().tolist()])
            except Exception:
                pass

        # 3. Zero-mean centered local descriptor fallback (prevents all-positive false matches!)
        gray = cv2.cvtColor(face_bgr, cv2.COLOR_BGR2GRAY)
        clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(4, 4))
        eq = clahe.apply(cv2.resize(gray, (64, 64), interpolation=cv2.INTER_AREA))
        small = cv2.resize(eq, (8, 8), interpolation=cv2.INTER_AREA).astype(np.float32).flatten()
        small = (small - float(np.mean(small))) / (float(np.std(small)) + 1e-5)
        gx = cv2.Sobel(eq, cv2.CV_32F, 1, 0, ksize=3)
        gy = cv2.Sobel(eq, cv2.CV_32F, 0, 1, ksize=3)
        gx_grid = cv2.resize(gx, (8, 8), interpolation=cv2.INTER_AREA).flatten()
        gy_grid = cv2.resize(gy, (8, 8), interpolation=cv2.INTER_AREA).flatten()
        gx_grid = (gx_grid - float(np.mean(gx_grid))) / (float(np.std(gx_grid)) + 1e-5)
        gy_grid = (gy_grid - float(np.mean(gy_grid))) / (float(np.std(gy_grid)) + 1e-5)
        vec = np.concatenate([small, gx_grid, gy_grid])
        return l2_normalize([float(v) for v in vec.tolist()])

    def extract_enrollment_sample(
        self,
        bgr: np.ndarray,
        member_id: str,
        sample_idx: int,
        model_name: str = "Facenet512",
    ) -> list[float]:
        detailed = self.detect_faces_detailed(bgr)
        raw_face = None
        if detailed:
            x, y, w, h = detailed[0]["box"]
            raw_face = detailed[0]["raw_face"]
            crop = bgr[max(0, y) : y + h, max(0, x) : x + w]
        else:
            ih, iw = bgr.shape[:2]
            cx, cy = iw // 4, ih // 6
            crop = bgr[cy : ih - cy, cx : iw - cx]
            if crop.size == 0:
                crop = bgr

        member_folder = self.faces_dir / member_id
        member_folder.mkdir(parents=True, exist_ok=True)
        # Save aligned 112x112 crop when SFace + YuNet landmarks are available so re-embedding stays accurate
        if self._sface is not None and raw_face is not None:
            try:
                with self._lock:
                    aligned = self._sface.alignCrop(bgr, raw_face)
                cv2.imwrite(str(member_folder / f"sample_{sample_idx:02d}.jpg"), aligned)
                return self.compute_embedding(aligned, model_name=model_name)
            except Exception:
                pass

        cv2.imwrite(str(member_folder / f"sample_{sample_idx:02d}.jpg"), crop)
        return self.compute_embedding(crop, model_name=model_name, full_frame=bgr, raw_face=raw_face)

    def upgrade_legacy_member_embeddings(self, db: SentinelDatabase) -> int:
        """
        Re-computes embeddings from saved local face crops (`backend/data/faces/<id>/*.jpg`)
        whenever a member's stored embeddings were generated by the legacy all-positive fallback
        (all values >= 0) or have a mismatched vector length.
        """
        members = db.list_members(include_embeddings=True)
        upgraded = 0
        model_name = str(db.get_settings()["ai"].get("model", "Facenet512"))
        target_len = 512 if HAS_DEEPFACE else (128 if self._sface is not None else 192)

        for m in members:
            embs: list[list[float]] = m.get("embeddings", [])
            needs_upgrade = False
            if not embs:
                needs_upgrade = True
            else:
                first = embs[0]
                all_non_negative = all(v >= 0.0 for v in first)
                if all_non_negative or len(first) != target_len:
                    needs_upgrade = True

            if not needs_upgrade:
                continue

            member_folder = self.faces_dir / str(m["id"])
            crop_files = sorted(member_folder.glob("*.jpg"))
            if not crop_files:
                continue

            new_embs: list[list[float]] = []
            for fpath in crop_files:
                img = cv2.imread(str(fpath))
                if img is None:
                    continue
                new_embs.append(self.compute_embedding(img, model_name=model_name))

            if new_embs:
                with db.connect() as conn:
                    import json

                    conn.execute(
                        "UPDATE members SET sample_count = ?, embeddings_json = ? WHERE id = ?",
                        (len(new_embs), json.dumps(new_embs), m["id"]),
                    )
                upgraded += 1
        return upgraded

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
    Coordinates live facial recognition, multi-face unique identity assignment,
    intrusion confirmation windows, local siren alarm state, evidence capture,
    and SQLite event logging.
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
            "cameraName": cfg["general"].get("cameraName", "CAM 01 · Main Entrance"),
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

    def _effective_thresholds(self, ui_threshold: float) -> tuple[float, float]:
        """Maps the UI slider (0.50..0.95) to calibrated cosine thresholds for the active engine."""
        if self.vision.using_sface:
            # OpenCV SFace official same-person cosine threshold is 0.363; default 0.72 -> ~0.40
            known_th = 0.30 + max(0.0, ui_threshold - 0.50) * 0.45
            uncertain_th = max(0.26, known_th - 0.08)
            return known_th, uncertain_th
        return ui_threshold, max(0.45, ui_threshold - 0.16)

    def _score_to_display_pct(self, raw_score: float) -> int:
        if self.vision.using_sface:
            # Map SFace cosine [-0.1..0.75] smoothly to [5..99]%
            pct = int(round((raw_score + 0.12) * 115.0))
            return max(5, min(99, pct))
        return max(0, min(99, int(round(max(0.0, raw_score) * 100))))

    def analyze_bgr_frame(self, bgr: np.ndarray) -> dict[str, Any]:
        t0 = time.perf_counter()
        self.monitoring = True
        cfg = self.db.get_settings()
        model_name = str(cfg["ai"].get("model", "Facenet512"))
        ui_threshold = float(cfg["ai"].get("threshold", 0.72))
        known_th, uncertain_floor = self._effective_thresholds(ui_threshold)
        confirm_sec = float(cfg["ai"].get("confirmationSeconds", 3))
        cooldown_sec = float(cfg["ai"].get("cooldownSeconds", 30))
        camera_name = str(cfg["general"].get("cameraName", "CAM 01 · Main Entrance"))
        auto_evidence = bool(cfg["security"].get("autoEvidenceCapture", True))

        ih, iw = bgr.shape[:2]
        detected = self.vision.detect_faces_detailed(bgr)[:6]
        enrolled_members = self.db.list_members(include_embeddings=True)

        # Compute embeddings and pairwise scores for EVERY detected face in this frame
        face_scores: list[dict[str, float]] = []
        member_by_id = {str(m["id"]): m for m in enrolled_members}
        for det in detected:
            x, y, w, h = det["box"]
            crop = bgr[max(0, y) : y + h, max(0, x) : x + w]
            emb = self.vision.compute_embedding(
                crop,
                model_name=model_name,
                full_frame=bgr,
                raw_face=det["raw_face"],
            )
            scores_for_face: dict[str, float] = {}
            for m in enrolled_members:
                mid = str(m["id"])
                best_m = -1.0
                for sample_emb in m.get("embeddings", []):
                    s = cosine_similarity(emb, sample_emb)
                    if s > best_m:
                        best_m = s
                scores_for_face[mid] = best_m
            face_scores.append(scores_for_face)

        # Greedy unique-member-per-frame assignment:
        # One enrolled person CANNOT simultaneously match two different faces in the same frame!
        candidate_pairs: list[tuple[float, int, str]] = []
        for f_idx, s_map in enumerate(face_scores):
            for mid, score in s_map.items():
                if score >= known_th:
                    candidate_pairs.append((score, f_idx, mid))
        candidate_pairs.sort(key=lambda t: t[0], reverse=True)

        assigned_face_to_member: dict[int, tuple[str, float]] = {}
        used_members: set[str] = set()
        for score, f_idx, mid in candidate_pairs:
            if f_idx in assigned_face_to_member or mid in used_members:
                continue
            assigned_face_to_member[f_idx] = (mid, score)
            used_members.add(mid)

        boxes_out: list[dict[str, Any]] = []
        primary_state = "none"
        primary_member_id: str | None = None
        primary_member_name: str | None = None
        primary_conf: int | None = None

        for f_idx, det in enumerate(detected):
            x, y, w, h = det["box"]
            if f_idx in assigned_face_to_member:
                mid, score = assigned_face_to_member[f_idx]
                member_obj = member_by_id[mid]
                conf_pct = self._score_to_display_pct(score)
                state = "known"
                label = f"{member_obj['name']} · {conf_pct}%"
                m_id: str | None = mid
                m_name: str | None = str(member_obj["name"])
            else:
                # Only compare against UNASSIGNED members so a bystander next to a known member
                # never inherits the known member's identity!
                best_unassigned_score = -1.0
                best_unassigned_name: str | None = None
                for mid, score in face_scores[f_idx].items():
                    if mid in used_members:
                        continue
                    if score > best_unassigned_score:
                        best_unassigned_score = score
                        best_unassigned_name = str(member_by_id[mid]["name"])

                if best_unassigned_name is not None and best_unassigned_score >= uncertain_floor:
                    conf_pct = self._score_to_display_pct(best_unassigned_score)
                    state = "uncertain"
                    label = f"Uncertain ({best_unassigned_name}?) · {conf_pct}%"
                    m_id = None
                    m_name = None
                else:
                    raw_for_pct = best_unassigned_score if best_unassigned_score > -0.9 else 0.1
                    conf_pct = self._score_to_display_pct(raw_for_pct) if enrolled_members else 35
                    state = "unknown"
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
