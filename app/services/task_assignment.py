from fastapi import HTTPException
from sqlalchemy import and_, or_
from sqlalchemy.orm import Session

from app.models.area import Area
from app.models.task import Task, TaskKind
from app.models.user import User, UserRole, UserStatus


ROLES_FOR_KIND: dict[TaskKind, tuple[UserRole, ...]] = {
    TaskKind.SAFETY: (UserRole.INSPECTOR, UserRole.PRODUCTION_MANAGER),
    TaskKind.QUALITY: (UserRole.CONSTRUCTOR, UserRole.PRODUCTION_MANAGER),
}


def active_area_ancestors(db: Session, area_id: int) -> set[int]:
    ancestors = set()
    while area_id is not None:
        if area_id in ancestors:
            return set()
        area = db.get(Area, area_id)
        if not area or not area.is_active:
            return set()
        ancestors.add(area_id)
        area_id = area.parent_id
    return ancestors


def assignable_people(db: Session, area_id: int, kind: TaskKind):
    ancestors = active_area_ancestors(db, area_id)
    if not ancestors:
        return db.query(User).filter(False)
    return db.query(User).filter(
        User.role.in_(ROLES_FOR_KIND[kind]),
        User.status == UserStatus.APPROVED,
        or_(
            User.managed_area_id.in_(ancestors),
            and_(
                User.role == UserRole.PRODUCTION_MANAGER,
                User.managed_area_id.is_(None),
            ),
        ),
    )


def require_assignable(db: Session, user_id: int, area_id: int, kind: TaskKind) -> User:
    person = assignable_people(db, area_id, kind).filter(User.id == user_id).first()
    if not person:
        raise HTTPException(
            422,
            "请选择该区域内已启用的"
            + ("施工员或生产经理" if kind == TaskKind.QUALITY else "安全员或生产经理"),
        )
    return person


def require_task_operator(task: Task | None, user: User, *, permit: bool = False) -> None:
    if not task or task.assignee_id != user.id:
        raise HTTPException(403, "只能执行分配给自己的任务")
    if task.kind != TaskKind.LEGACY:
        allowed_roles = ROLES_FOR_KIND.get(TaskKind(task.kind), ())
        if user.role not in allowed_roles:
            raise HTTPException(403, "当前岗位与任务类别不符")
    if permit and (task.kind == TaskKind.QUALITY or user.role == UserRole.CONSTRUCTOR):
        raise HTTPException(403, "质量任务不办理安全作业票")
