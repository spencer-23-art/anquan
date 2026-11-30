from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db, require_admin
from app.config import settings
from app.models.area import Area
from app.models.fine_ticket import FineTicket
from app.models.task import Task, TaskStatus
from app.models.user import User, UserRole, UserStatus
from app.models.work_permit import WorkPermit
from app.schemas.user import UserOut, UserPermissionUpdate
from app.services.area_scope import ensure_area_access, is_super_admin

router = APIRouter(prefix="/api/users", tags=["users"])


def require_super_admin(current_user: User) -> None:
    if not is_super_admin(current_user):
        raise HTTPException(status_code=403, detail="Only super admin can manage users")


@router.get("", response_model=List[UserOut])
def list_users(
    status_filter: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    # Only administrators need the approved-user directory for task assignment.
    if status_filter != "approved":
        require_super_admin(current_user)
    query = db.query(User)
    if status_filter:
        query = query.filter(User.status == status_filter)
    return query.order_by(User.created_at.desc()).all()


@router.get("/pending", response_model=List[UserOut])
def list_pending_users(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    require_super_admin(current_user)
    return (
        db.query(User)
        .filter(User.status == UserStatus.PENDING)
        .order_by(User.created_at.desc())
        .all()
    )


@router.put("/{user_id}/approve", response_model=UserOut)
@router.post("/{user_id}/approve", response_model=UserOut)
def approve_user(
    user_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    require_super_admin(current_user)
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    user.status = UserStatus.APPROVED
    db.commit()
    db.refresh(user)
    return user


@router.put("/{user_id}/reject", response_model=UserOut)
@router.post("/{user_id}/reject", response_model=UserOut)
def reject_user(
    user_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    require_super_admin(current_user)
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    if user.id == current_user.id:
        raise HTTPException(status_code=400, detail="You cannot reject your own account")
    user.status = UserStatus.REJECTED
    db.commit()
    db.refresh(user)
    return user


@router.put("/{user_id}/permissions", response_model=UserOut)
def update_user_permissions(
    user_id: int,
    data: UserPermissionUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    require_super_admin(current_user)
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    if user.id == current_user.id:
        raise HTTPException(status_code=400, detail="You cannot change your own administrator permissions")

    if data.managed_area_id:
        area = db.query(Area).filter(Area.id == data.managed_area_id).first()
        if not area:
            raise HTTPException(status_code=400, detail="Managed area not found")
        if not area.is_active:
            raise HTTPException(status_code=400, detail="Archived areas cannot be assigned to users")
        ensure_area_access(db, current_user, data.managed_area_id)
    if data.role == UserRole.ADMIN and user.username != settings.ADMIN_USERNAME and not data.managed_area_id:
        raise HTTPException(status_code=400, detail="Admin users must have a managed area")
    if data.role in (UserRole.EXTERNAL, UserRole.CONSTRUCTOR) and not data.managed_area_id:
        raise HTTPException(status_code=400, detail="请为该岗位选择负责区域")
    if data.role != user.role and db.query(Task.id).filter(
        Task.assignee_id == user.id, Task.status != TaskStatus.COMPLETED,
    ).first():
        raise HTTPException(409, "该人员还有未完成的任务，完成后再变更岗位")

    user.role = data.role
    user.managed_area_id = data.managed_area_id
    if data.status:
        user.status = data.status

    db.commit()
    db.refresh(user)
    return user


@router.delete("/{user_id}")
def delete_user(
    user_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    require_super_admin(current_user)
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    if user.id == current_user.id:
        raise HTTPException(status_code=400, detail="You cannot delete your own account")
    if user.status == UserStatus.APPROVED:
        raise HTTPException(status_code=409, detail="Approved accounts must be suspended instead of deleted")

    has_business_history = any(
        [
            db.query(Task.id)
            .filter((Task.assignee_id == user.id) | (Task.creator_id == user.id))
            .first(),
            db.query(WorkPermit.id).filter(WorkPermit.applicant_id == user.id).first(),
            db.query(FineTicket.id).filter(FineTicket.creator_id == user.id).first(),
        ]
    )
    if has_business_history:
        raise HTTPException(
            status_code=409,
            detail="Accounts with business records must be suspended to preserve audit history",
        )
    db.delete(user)
    db.commit()
    return {"message": "User deleted"}
