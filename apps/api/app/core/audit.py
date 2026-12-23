from typing import Any
from uuid import UUID

from fastapi import Request\nimport jwt\n\nfrom app.core.security import decode_token\nfrom app.core.settings import get_settings
from sqlalchemy.orm import Session

from app.models.audit_log import AuditLog


def record_audit(
    db: Session,
    *,
    action: str,
    actor_id: UUID | None = None,
    subject_user_id: UUID | None = None,
    details: dict[str, Any] | None = None,
    request: Request | None = None,
) -> None:
    if request is not None:
        authorization = request.headers.get("authorization", "")
        if authorization.lower().startswith("bearer "):
            try:
                claims = decode_token(
                    authorization[7:].strip(), get_settings().jwt_secret, "access"
                )
                if "act" in claims:
                    subject_user_id = UUID(claims["sub"])
                    actor_id = UUID(claims["act"])
            except (jwt.PyJWTError, KeyError, ValueError, TypeError):
                pass
    db.add(
        AuditLog(
            actor_id=actor_id,
            subject_user_id=subject_user_id,
            action=action,
            details=details or {},
            ip=request.client.host if request and request.client else None,
            user_agent=request.headers.get("user-agent") if request else None,
        )
    )
