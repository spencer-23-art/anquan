from sqlalchemy.orm import Session

from app.config import settings
from app.models.area import Area
from app.models.user import User, UserRole


def is_super_admin(user: User) -> bool:
    return user.role == UserRole.ADMIN and user.username == settings.ADMIN_USERNAME


def collect_descendant_area_ids(db: Session, root_area_id: int | None) -> list[int]:
    if root_area_id is None:
        return []

    rows = db.query(Area.id, Area.parent_id).all()
    children_map: dict[int | None, list[int]] = {}
    for area_id, parent_id in rows:
        children_map.setdefault(parent_id, []).append(area_id)

    ids: list[int] = []
    seen: set[int] = set()
    pending = [root_area_id]
    while pending:
        current_id = pending.pop(0)
        if current_id in seen:
            continue
        seen.add(current_id)
        ids.append(current_id)
        pending.extend(children_map.get(current_id, ()))
    return ids


def managed_area_ids(db: Session, user: User) -> list[int] | None:
    if is_super_admin(user) or user.role == UserRole.ADMIN:
        return None
    if user.role in (UserRole.PROJECT_MANAGER, UserRole.PRODUCTION_MANAGER):
        if user.managed_area_id is None:
            return None
        return collect_descendant_area_ids(db, user.managed_area_id)
    if user.role not in (UserRole.INSPECTOR, UserRole.EXTERNAL):
        return []
    if user.managed_area_id is None:
        return []
    return collect_descendant_area_ids(db, user.managed_area_id)


def is_area_scoped_user(user: User) -> bool:
    return user.role in (
        UserRole.PROJECT_MANAGER,
        UserRole.PRODUCTION_MANAGER,
        UserRole.INSPECTOR,
        UserRole.EXTERNAL,
    )


def ensure_area_access(db: Session, user: User, area_id: int) -> None:
    if not db.query(Area.id).filter(Area.id == area_id).first():
        from fastapi import HTTPException

        raise HTTPException(status_code=404, detail="Area not found")

    allowed_ids = managed_area_ids(db, user)
    if allowed_ids is not None and area_id not in allowed_ids:
        from fastapi import HTTPException

        raise HTTPException(status_code=403, detail="No access to this area")


def ensure_active_area(db: Session, area_id: int) -> Area:
    area = db.query(Area).filter(Area.id == area_id).first()
    if not area:
        from fastapi import HTTPException

        raise HTTPException(status_code=404, detail="Area not found")
    if not area.is_active:
        from fastapi import HTTPException

        raise HTTPException(status_code=409, detail="Archived areas cannot receive new business records")
    return area
