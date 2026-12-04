from datetime import datetime
from typing import List, Optional
import unicodedata

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.auth import _find_user_by_username
from app.api.deps import get_db, require_admin, require_super_admin, require_task_dispatcher
from app.core.security import hash_password
from app.models.area import Area
from app.models.fine_ticket import FineTicket
from app.models.task import Task, TaskStatus
from app.models.user import User, UserRole, UserStatus
from app.models.work_permit import WorkPermit
from app.schemas.user import UserCreateByAdmin, UserOut, UserPasswordReset, UserPermissionUpdate
from app.services.area_scope import ensure_area_access

router = APIRouter(prefix="/api/users", tags=["users"])


def _validate_area_for_role(
    db: Session,
    current_user: User,
    role: UserRole,
    managed_area_id: Optional[int],
) -> Optional[int]:
    if managed_area_id:
        area = db.query(Area).filter(Area.id == managed_area_id).first()
        if not area:
            raise HTTPException(status_code=400, detail="Managed area not found")
        if not area.is_active:
            raise HTTPException(status_code=400, detail="Archived areas cannot be assigned to users")
        ensure_area_access(db, current_user, managed_area_id)
    if role in (UserRole.EXTERNAL, UserRole.CONSTRUCTOR) and not managed_area_id:
        raise HTTPException(status_code=400, detail="请为该岗位选择负责区域")
    return managed_area_id


@router.get("", response_model=List[UserOut])
def list_users(
    status_filter: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_task_dispatcher),
):
    # Dispatchers may query the approved directory for log generation / task tracking;
    # all other user statuses remain super-admin only.
    if status_filter != "approved":
        require_super_admin(current_user)
    query = db.query(User)
    if status_filter:
        query = query.filter(User.status == status_filter)
    return query.order_by(User.created_at.desc()).all()


@router.post("", response_model=UserOut, status_code=201)
def create_user_by_admin(
    data: UserCreateByAdmin,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    require_super_admin(current_user)
    username = unicodedata.normalize("NFKC", data.username).strip()
    real_name = " ".join(str(data.real_name or "").split())
    if not username:
        raise HTTPException(status_code=400, detail="用户名不能为空")
    if not real_name:
        raise HTTPException(status_code=400, detail="姓名不能为空")
    if _find_user_by_username(db, username):
        raise HTTPException(status_code=400, detail="Username already exists")

    area_id = _validate_area_for_role(db, current_user, data.role, data.managed_area_id)
    user = User(
        username=username,
        password_hash=hash_password(data.password),
        real_name=real_name,
        phone=(data.phone or "").strip() or None,
        role=data.role,
        managed_area_id=area_id,
        status=data.status,
        created_at=datetime.utcnow(),
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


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

    _validate_area_for_role(db, current_user, data.role, data.managed_area_id)
    if data.role != user.role and db.query(Task.id).filter(
        Task.assignee_id == user.id, Task.status != TaskStatus.COMPLETED,
    ).first():
        raise HTTPException(409, "该人员还有未完成的任务，完成后再变更岗位")

    user.role = data.role
    user.managed_area_id = data.managed_area_id
    if data.status:
        user.status = data.status
    if data.real_name is not None:
        cleaned_name = " ".join(data.real_name.split())
        if not cleaned_name:
            raise HTTPException(status_code=400, detail="姓名不能为空")
        user.real_name = cleaned_name
    if data.phone is not None:
        user.phone = data.phone.strip() or None

    db.commit()
    db.refresh(user)
    return user


@router.put("/{user_id}/reset-password")
def reset_user_password(
    user_id: int,
    data: UserPasswordReset,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    require_super_admin(current_user)
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    user.password_hash = hash_password(data.new_password)
    db.commit()
    return {"message": "Password reset successfully"}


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
