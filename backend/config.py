from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent


def _load_env_file(path: Path) -> None:
    """Lightweight .env loader (works even before python-dotenv is installed)."""
    if not path.exists():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, val = line.partition("=")
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = val


try:
    from dotenv import load_dotenv

    load_dotenv(BACKEND_DIR / ".env.local", override=False)
    load_dotenv(BACKEND_DIR / ".env", override=False)
except ImportError:
    _load_env_file(BACKEND_DIR / ".env.local")
    _load_env_file(BACKEND_DIR / ".env")


@dataclass
class AppConfig:
    host: str
    port: int
    cors_origins: list[str]
    data_dir: Path
    db_path: Path
    faces_dir: Path
    evidence_dir: Path
    admin_username: str
    admin_password: str
    camera_index: int
    ai_model: str
    ai_threshold: float
    firebase_project_id: str
    firebase_auth_domain: str
    firebase_database_url: str
    firebase_storage_bucket: str
    firebase_api_key: str
    firebase_service_account_path: str
    n8n_webhook_url: str
    n8n_api_key: str
    telegram_bot_token: str
    telegram_chat_id: str
    telegram_direct_fallback: bool


def load_config(data_dir_override: Path | None = None) -> AppConfig:
    raw_data_dir = os.environ.get("SENTINEL_DATA_DIR", str(BACKEND_DIR / "data"))
    data_dir = data_dir_override if data_dir_override is not None else Path(raw_data_dir).resolve()
    faces_dir = data_dir / "faces"
    evidence_dir = data_dir / "evidence"
    for folder in (data_dir, faces_dir, evidence_dir):
        folder.mkdir(parents=True, exist_ok=True)

    cors_raw = os.environ.get(
        "SENTINEL_CORS_ORIGINS",
        "http://localhost:3000,http://localhost:5173,http://127.0.0.1:3000,http://127.0.0.1:5173,https://sentinelcore-security.netlify.app",
    )
    cors_origins = [origin.strip() for origin in cors_raw.split(",") if origin.strip()]

    return AppConfig(
        host=os.environ.get("FLASK_HOST", "127.0.0.1"),
        port=int(os.environ.get("FLASK_PORT", "5000")),
        cors_origins=cors_origins,
        data_dir=data_dir,
        db_path=data_dir / "sentinelcore.db",
        faces_dir=faces_dir,
        evidence_dir=evidence_dir,
        admin_username=os.environ.get("SENTINEL_ADMIN_USERNAME", "admin"),
        admin_password=os.environ.get("SENTINEL_ADMIN_PASSWORD", ""),
        camera_index=int(os.environ.get("SENTINEL_CAMERA_INDEX", "0")),
        ai_model=os.environ.get("SENTINEL_AI_MODEL", "Facenet512"),
        ai_threshold=float(os.environ.get("SENTINEL_AI_THRESHOLD", "0.72")),
        firebase_project_id=os.environ.get("FIREBASE_PROJECT_ID", "smart-security-33950"),
        firebase_auth_domain=os.environ.get(
            "FIREBASE_AUTH_DOMAIN", "smart-security-33950.firebaseapp.com"
        ),
        firebase_database_url=os.environ.get(
            "FIREBASE_DATABASE_URL",
            "https://smart-security-33950-default-rtdb.firebaseio.com",
        ).rstrip("/"),
        firebase_storage_bucket=os.environ.get(
            "FIREBASE_STORAGE_BUCKET", "smart-security-33950.firebasestorage.app"
        ),
        firebase_api_key=os.environ.get("FIREBASE_API_KEY", ""),
        firebase_service_account_path=os.environ.get("FIREBASE_SERVICE_ACCOUNT_PATH", ""),
        n8n_webhook_url=os.environ.get(
            "N8N_WEBHOOK_URL", "http://localhost:5678/webhook/smarthomeguardian-alert"
        ),
        n8n_api_key=os.environ.get(
            "N8N_API_KEY", os.environ.get("N8N_WEBHOOK_SECRET", "")
        ),
        telegram_bot_token=os.environ.get("TELEGRAM_BOT_TOKEN", ""),
        telegram_chat_id=os.environ.get("TELEGRAM_CHAT_ID", ""),
        telegram_direct_fallback=os.environ.get("TELEGRAM_DIRECT_FALLBACK", "false").lower()
        in ("1", "true", "yes"),
    )
