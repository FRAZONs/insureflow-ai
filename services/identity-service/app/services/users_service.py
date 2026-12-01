"""User administration use cases (FR-ID-07/08/12, FR-ADM-04) and admin stats/audit."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, or_, select

from insureflow_common.errors import Conflict, NotFound
from insureflow_common.models import record_audit
from insureflow_common.pagination import paginate

from ..extensions import db
from ..models import AuditLog, User
from . import auth_service


def get_user(user_id: uuid.UUID) -> User:
    user = db.session.get(User, user_id)
    if user is None:
        raise NotFound("User not found.", code="USER_NOT_FOUND")
    return user


def list_users(
    page: int, per_page: int, role: str | None = None, is_active: bool | None = None, q: str | None = None
) -> dict:
    stmt = select(User).order_by(User.created_at.desc())
    if role:
        stmt = stmt.where(User.role == role)
    if is_active is not None:
        stmt = stmt.where(User.is_active.is_(is_active))
    if q:
        pattern = f"%{q.lower()}%"
        stmt = stmt.where(or_(func.lower(User.email).like(pattern), func.lower(User.full_name).like(pattern)))
    return paginate(db.session, stmt, page, per_page)


def admin_create_user(data: dict[str, Any]) -> User:
    user = auth_service.create_user(data["email"], data["password"], data["full_name"], data.get("phone"), data["role"])
    record_audit(db.session, AuditLog, "USER_CREATED", "user", user.id, details={"role": user.role})
    db.session.commit()
    return user


def admin_update_user(actor_id: str, user_id: uuid.UUID, data: dict[str, Any]) -> User:
    user = get_user(user_id)
    changes: dict[str, Any] = {}
    if "is_active" in data and data["is_active"] != user.is_active:
        if str(user.id) == actor_id and data["is_active"] is False:
            raise Conflict("Administrators cannot deactivate their own account.", code="CANNOT_DEACTIVATE_SELF")
        user.is_active = data["is_active"]
        changes["is_active"] = user.is_active
        if not user.is_active:
            auth_service.revoke_all_for_user(user.id)
    if "full_name" in data:
        user.full_name = data["full_name"].strip()
        changes["full_name"] = True
    if "phone" in data:
        user.phone = data["phone"]
        changes["phone"] = True
    if "new_password" in data:
        auth_service.ensure_password_policy(data["new_password"], user.email)
        user.password_hash = auth_service.hash_password(data["new_password"])
        user.failed_login_count = 0
        user.locked_until = None
        auth_service.revoke_all_for_user(user.id)
        changes["password_reset"] = True
    action = "USER_DEACTIVATED" if changes.get("is_active") is False else "USER_UPDATED"
    record_audit(db.session, AuditLog, action, "user", user.id, details=changes)
    db.session.commit()
    return user


def stats() -> dict[str, Any]:
    now = datetime.now(UTC)
    by_role = dict(db.session.execute(select(User.role, func.count()).group_by(User.role)).all())
    total = sum(by_role.values())
    active = db.session.execute(select(func.count(User.id)).where(User.is_active.is_(True))).scalar_one()
    locked = db.session.execute(select(func.count(User.id)).where(User.locked_until > now)).scalar_one()
    recent = db.session.execute(
        select(func.count(User.id)).where(User.created_at >= now - timedelta(days=30))
    ).scalar_one()
    return {
        "users_total": total,
        "active": active,
        "inactive": total - active,
        "locked": locked,
        "by_role": {role: by_role.get(role, 0) for role in ("CLIENT", "AGENT", "ADMIN")},
        "registrations_last_30_days": recent,
    }


def audit_page(page: int, per_page: int, action: str | None = None, resource_id: str | None = None) -> dict:
    stmt = select(AuditLog).order_by(AuditLog.occurred_at.desc())
    if action:
        stmt = stmt.where(AuditLog.action == action)
    if resource_id:
        stmt = stmt.where(AuditLog.resource_id == resource_id)
    result = paginate(db.session, stmt, page, per_page)
    result["items"] = [row.to_dict() for row in result["items"]]
    return result
