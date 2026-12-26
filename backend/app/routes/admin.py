from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, or_
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import RoleChangeAudit, User
from app.schemas import AdminRoleUpdateRequest
from app.security import require_admin, serialize_user
from app.serializers import iso
from app.config import settings

router = APIRouter(prefix="/api/admin", tags=["admin"])


@router.get("/users")
def list_users(
    search: Optional[str] = Query(default=None, max_length=200),
    query: Optional[str] = Query(default=None, max_length=200),
    q: Optional[str] = Query(default=None, max_length=200),
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    term = (search or query or q or "").strip().lower()
    query_obj = db.query(User)
    if term:
        pattern = f"%{term}%"
        query_obj = query_obj.filter(
            or_(
                func.lower(User.name).like(pattern),
                func.lower(User.email).like(pattern),
            )
        )
    users = query_obj.order_by(User.created_at.asc(), User.email.asc()).all()
    return {"users": [serialize_user(user) for user in users], "total": len(users)}


@router.post("/users/{user_id}/role")
@router.patch("/users/{user_id}/role")
def update_user_role(
    user_id: str,
    payload: AdminRoleUpdateRequest,
    db: Session = Depends(get_db),
    actor: User = Depends(require_admin),
):
    try:
        # Lock the admin set in a deterministic order so concurrent role
        # changes cannot both observe "two admins" and demote both.
        admin_rows = (
            db.query(User)
            .filter(User.role == "admin")
            .order_by(User.id.asc())
            .with_for_update()
            .execution_options(populate_existing=True)
            .all()
        )
        if not any(user.id == actor.id for user in admin_rows):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Admin privileges required",
            )

        target = (
            db.query(User)
            .filter(User.id == user_id)
            .with_for_update()
            .execution_options(populate_existing=True)
            .first()
        )
        if target is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="User not found",
            )

        # Permanent admin guard – nobody else can change the role of the Krikbuzz permanent admin
        if target.email == settings.PERMANENT_ADMIN_EMAIL and actor.id != target.id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="The Krikbuzz permanent admin cannot have its role changed",
            )

        previous_role = target.role
        new_role = payload.role
        if previous_role == new_role:
            return {
                "user": serialize_user(target),
                "role": target.role,
                "changed": False,
                "message": f"User already has role '{new_role}'.",
            }

        if previous_role == "admin" and new_role != "admin" and len(admin_rows) <= 1:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Cannot demote the last admin account",
            )
        if actor.id == target.id and new_role != "admin":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="You cannot demote your own admin account",
            )

        target.role = new_role
        audit = RoleChangeAudit(
            actor_id=actor.id,
            target_user_id=target.id,
            previous_role=previous_role,
            new_role=new_role,
        )
        db.add(audit)
        db.commit()
        db.refresh(target)
        db.refresh(audit)
    except HTTPException:
        db.rollback()
        raise
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Role update could not be completed; please retry.",
        )

    return {
        "user": serialize_user(target),
        "role": target.role,
        "changed": True,
        "message": f"User role updated from '{previous_role}' to '{new_role}'.",
        "audit": {
            "id": audit.id,
            "actorId": audit.actor_id,
            "targetUserId": audit.target_user_id,
            "previousRole": audit.previous_role,
            "newRole": audit.new_role,
            "timestamp": iso(audit.created_at),
        },
    }


@router.get("/audit-logs")
def list_audit_logs(
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    rows = (
        db.query(RoleChangeAudit)
        .order_by(RoleChangeAudit.created_at.desc())
        .limit(limit)
        .all()
    )
    return {
        "auditLogs": [
            {
                "id": row.id,
                "actorId": row.actor_id,
                "targetUserId": row.target_user_id,
                "previousRole": row.previous_role,
                "newRole": row.new_role,
                "timestamp": iso(row.created_at),
            }
            for row in rows
        ]
    }
