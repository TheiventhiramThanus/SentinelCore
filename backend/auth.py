from __future__ import annotations

import secrets
import time
from typing import Any

from werkzeug.security import check_password_hash, generate_password_hash

from .database import SentinelDatabase, now_local_str

SESSION_TTL_SECONDS = 7 * 24 * 3600  # 7 days offline session validity


class AuthManager:
    """Offline local SQLite admin authentication manager."""

    def __init__(self, db: SentinelDatabase, bootstrap_user: str = "", bootstrap_pass: str = "") -> None:
        self.db = db
        if bootstrap_user and bootstrap_pass:
            self._ensure_bootstrap_admin(bootstrap_user, bootstrap_pass)

    def _ensure_bootstrap_admin(self, username: str, password: str) -> None:
        if not self.needs_setup():
            return
        self.setup_initial_admin(username, password)

    def needs_setup(self) -> bool:
        with self.db.connect() as conn:
            row = conn.execute("SELECT COUNT(*) AS c FROM admins").fetchone()
            return int(row["c"]) == 0 if row else True

    def setup_initial_admin(self, username: str, password: str) -> dict[str, Any]:
        clean_user = username.strip()
        if len(clean_user) < 2:
            raise ValueError("Username must be at least 2 characters")
        if len(password) < 6:
            raise ValueError("Password must be at least 6 characters")
        if not self.needs_setup():
            raise ValueError("Admin account is already configured on this device")

        pwd_hash = generate_password_hash(password)
        with self.db.connect() as conn:
            cur = conn.execute(
                "INSERT INTO admins (username, password_hash, role, created_at) VALUES (?, ?, 'admin', ?)",
                (clean_user, pwd_hash, now_local_str()),
            )
            admin_id = int(cur.lastrowid or 1)
        return self._issue_session(admin_id, clean_user, "admin")

    def login(self, username: str, password: str) -> dict[str, Any] | None:
        clean_user = username.strip()
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT id, username, password_hash, role FROM admins WHERE LOWER(username) = LOWER(?)",
                (clean_user,),
            ).fetchone()
        if not row:
            return None
        if not check_password_hash(row["password_hash"], password):
            return None
        return self._issue_session(int(row["id"]), str(row["username"]), str(row["role"]))

    def _issue_session(self, admin_id: int, username: str, role: str) -> dict[str, Any]:
        token = secrets.token_urlsafe(32)
        expires = time.time() + SESSION_TTL_SECONDS
        with self.db.connect() as conn:
            conn.execute("DELETE FROM sessions WHERE expires_epoch < ?", (time.time(),))
            conn.execute(
                """
                INSERT INTO sessions (token, admin_id, username, role, created_at, expires_epoch)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (token, admin_id, username, role, now_local_str(), expires),
            )
        return {
            "token": token,
            "user": {
                "authenticated": True,
                "username": username,
                "role": role,
            },
        }

    def verify_token(self, token: str | None) -> dict[str, Any] | None:
        if not token:
            return None
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT admin_id, username, role, expires_epoch FROM sessions WHERE token = ?",
                (token,),
            ).fetchone()
            if not row:
                return None
            if float(row["expires_epoch"]) < time.time():
                conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
                return None
        return {
            "authenticated": True,
            "adminId": int(row["admin_id"]),
            "username": str(row["username"]),
            "role": str(row["role"]),
        }

    def logout(self, token: str | None) -> None:
        if not token:
            return
        with self.db.connect() as conn:
            conn.execute("DELETE FROM sessions WHERE token = ?", (token,))

    def change_password(self, username: str, current_password: str, new_password: str) -> bool:
        if len(new_password) < 6:
            raise ValueError("New password must be at least 6 characters")
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT id, password_hash FROM admins WHERE LOWER(username) = LOWER(?)",
                (username.strip(),),
            ).fetchone()
            if not row or not check_password_hash(row["password_hash"], current_password):
                return False
            conn.execute(
                "UPDATE admins SET password_hash = ? WHERE id = ?",
                (generate_password_hash(new_password), int(row["id"])),
            )
        return True
