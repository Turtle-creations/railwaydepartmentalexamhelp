from __future__ import annotations

from db.database import database
from services.user_service_db import now_iso
from utils.logging_utils import get_logger


logger = get_logger(__name__)


class UserActivityLogService:
    def record(
        self,
        *,
        user_id: int,
        action: str,
        username: str | None = None,
        email: str | None = None,
        phone_number: str | None = None,
        ip_address: str | None = None,
        user_agent: str | None = None,
        details: str | None = None,
        created_at: str | None = None,
    ) -> None:
        with database.connection() as conn:
            conn.execute(
                """
                INSERT INTO user_activity_logs (
                    user_id,
                    action,
                    username,
                    email,
                    phone_number,
                    ip_address,
                    user_agent,
                    details,
                    created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    int(user_id),
                    (action or "").strip(),
                    (username or "").strip() or None,
                    (email or "").strip() or None,
                    (phone_number or "").strip() or None,
                    (ip_address or "").strip() or None,
                    (user_agent or "").strip() or None,
                    (details or "").strip() or None,
                    created_at or now_iso(),
                ),
            )

    def safe_record(self, **kwargs) -> None:
        try:
            self.record(**kwargs)
        except Exception:
            logger.exception(
                "User activity log write failed | action=%s user_id=%s",
                kwargs.get("action"),
                kwargs.get("user_id"),
            )


user_activity_log_service = UserActivityLogService()
