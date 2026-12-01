import json
import os
from datetime import datetime, timedelta
from typing import List, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy.orm import Session, joinedload

from app.api.deps import get_current_user, get_db, require_admin
from app.config import settings
from app.core.uploads import read_image_upload
from app.models.task import CheckItemStatus, ChecklistItem, Task, TaskKind, TaskStatus
from app.models.user import User, UserRole
from app.models.work_permit import PERMIT_DURATION_HOURS, PermitStatus, PermitType, WorkPermit
from app.schemas.task import TaskCreate, TaskFromAI, TaskOut
from app.services.area_scope import ensure_active_area, ensure_area_access, managed_area_ids
from app.services.task_assignment import assignable_people, require_assignable, require_task_operator
from app.services.task_context import clean_task_context_text, resolve_project_name
from app.services.task_push import queue_task_push

router = APIRouter(prefix="/api/tasks", tags=["tasks"])


def task_query(db: Session):
    return db.query(Task).options(
        joinedload(Task.checklist_items),
        joinedload(Task.area),
        joinedload(Task.assignee),
        joinedload(Task.associated_permits),
    )


def local_now() -> datetime:
    return datetime.now()


def get_workday_start(now: datetime | None = None) -> datetime:
    current = now or local_now()
    return current.replace(hour=8, minute=0, second=0, microsecond=0)


def get_permit_start_time(permit_type: PermitType, now: datetime | None = None) -> datetime:
    current = now or local_now()
    workday_start = get_workday_start(current)
    planned_end = workday_start + timedelta(hours=PERMIT_DURATION_HOURS.get(permit_type, 168))
    if current >= planned_end:
        return current.replace(microsecond=0)
    return workday_start


def load_required_permits(task: Task) -> list[dict]:
    if not task.required_permits:
        return []
    try:
        return json.loads(task.required_permits)
    except json.JSONDecodeError:
        return []


def save_required_permits(task: Task, permits: list[dict]) -> None:
    task.required_permits = json.dumps(permits, ensure_ascii=False)


def required_permits_ready(task: Task) -> bool:
    return all(
        permit.get("permit_id") and permit.get("photo_url")
        for permit in load_required_permits(task)
    )


def refresh_task_status(db: Session, task: Task) -> None:
    db.flush()
    total = db.query(ChecklistItem).filter(ChecklistItem.task_id == task.id).count()
    checked = (
        db.query(ChecklistItem)
        .filter(
            ChecklistItem.task_id == task.id,
            ChecklistItem.status == CheckItemStatus.CHECKED,
        )
        .count()
    )
    can_complete = total > 0 and checked == total and required_permits_ready(task)

    if can_complete:
        if task.status != TaskStatus.COMPLETED:
            task.status = TaskStatus.COMPLETED
            task.completed_at = datetime.utcnow()
        return

    task.completed_at = None
    task.status = TaskStatus.IN_PROGRESS if checked > 0 else TaskStatus.PENDING


@router.post("", response_model=TaskOut, status_code=201)
def create_task(
    data: TaskCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    ensure_active_area(db, data.area_id)
    ensure_area_access(db, current_user, data.area_id)
    kind = TaskKind(data.kind)
    require_assignable(db, data.assignee_id, data.area_id, kind)
    task = Task(
        kind=kind.value,
        title=data.title,
        description=data.description,
        area_id=data.area_id,
        project_name=resolve_project_name(db, data.area_id, data.project_name),
        work_point=clean_task_context_text(data.work_point),
        process_name=clean_task_context_text(data.process_name),
        assignee_id=data.assignee_id,
        creator_id=current_user.id,
        status=TaskStatus.PENDING,
    )
    db.add(task)
    db.flush()

    for item_data in data.checklist_items:
        db.add(
            ChecklistItem(
                task_id=task.id,
                risk_description=item_data.risk_description,
                inspection_points=item_data.inspection_points,
                photo_requirements=item_data.photo_requirements,
                measure=item_data.measure,
                severity=item_data.severity,
            )
        )

    queue_task_push(db, task)
    db.commit()
    return task_query(db).filter(Task.id == task.id).first()


@router.post("/from-ai", response_model=TaskOut, status_code=201)
def create_task_from_ai(
    data: TaskFromAI,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    ensure_active_area(db, data.area_id)
    ensure_area_access(db, current_user, data.area_id)
    require_assignable(db, data.assignee_id, data.area_id, TaskKind.SAFETY)
    task = Task(
        kind=TaskKind.SAFETY.value,
        title=data.title,
        description=data.description,
        area_id=data.area_id,
        project_name=resolve_project_name(db, data.area_id, data.project_name),
        work_point=clean_task_context_text(data.work_point),
        process_name=clean_task_context_text(data.process_name),
        assignee_id=data.assignee_id,
        creator_id=current_user.id,
        status=TaskStatus.PENDING,
        ai_session_id=data.session_id,
    )
    db.add(task)
    db.flush()

    for item_data in data.checklist_items:
        db.add(
            ChecklistItem(
                task_id=task.id,
                risk_description=item_data.risk_description,
                inspection_points=item_data.inspection_points,
                photo_requirements=item_data.photo_requirements,
                measure=item_data.measure,
                severity=item_data.severity,
            )
        )

    queue_task_push(db, task)
    db.commit()
    return task_query(db).filter(Task.id == task.id).first()


@router.get("", response_model=List[TaskOut])
def list_tasks(
    status_filter: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    query = task_query(db)
    if current_user.role != UserRole.ADMIN:
        query = query.filter(Task.assignee_id == current_user.id)
    else:
        allowed_ids = managed_area_ids(db, current_user)
        if allowed_ids is not None:
            query = query.filter(Task.area_id.in_(allowed_ids))
    if status_filter:
        query = query.filter(Task.status == status_filter)
    return query.order_by(Task.created_at.desc()).all()


@router.get("/assignees")
def list_task_assignees(
    area_id: int,
    kind: TaskKind,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    if kind == TaskKind.LEGACY:
        raise HTTPException(422, "请选择安全或质量任务")
    ensure_active_area(db, area_id)
    ensure_area_access(db, current_user, area_id)
    return [
        {"id": person.id, "real_name": person.real_name, "username": person.username}
        for person in assignable_people(db, area_id, kind).order_by(User.real_name, User.id).all()
    ]


@router.get("/{task_id}", response_model=TaskOut)
def get_task(
    task_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    task = task_query(db).filter(Task.id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    if current_user.role != UserRole.ADMIN and task.assignee_id != current_user.id:
        raise HTTPException(status_code=403, detail="No access to this task")
    if current_user.role == UserRole.ADMIN:
        ensure_area_access(db, current_user, task.area_id)
    return task


@router.post("/{task_id}/items/{item_id}/check")
async def check_item(
    task_id: int,
    item_id: int,
    note: str = Form(default=""),
    photo: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    item = (
        db.query(ChecklistItem)
        .filter(ChecklistItem.id == item_id, ChecklistItem.task_id == task_id)
        .first()
    )
    if not item:
        raise HTTPException(status_code=404, detail="Checklist item not found")

    task = db.query(Task).filter(Task.id == task_id).first()
    require_task_operator(task, current_user)
    if item.status == CheckItemStatus.CHECKED:
        return {"message": "Checklist item already checked", "photo_urls": (item.photo_url or "").split(",")}

    upload_dir = os.path.join(settings.UPLOAD_DIR, "checklist", str(task_id))
    os.makedirs(upload_dir, exist_ok=True)
    content, ext = await read_image_upload(photo)
    filename = f"{item_id}_{datetime.now().strftime('%Y%m%d%H%M%S%f')}.{ext}"
    filepath = os.path.join(upload_dir, filename)

    with open(filepath, "wb") as file_obj:
        file_obj.write(content)

    new_url = f"/uploads/checklist/{task_id}/{filename}"
    # Append to existing photos (comma-separated)
    existing = [u for u in (item.photo_url or "").split(",") if u.strip()]
    existing.append(new_url)
    item.photo_url = ",".join(existing)

    item.status = CheckItemStatus.CHECKED
    item.note = note
    item.checked_at = datetime.utcnow()

    refresh_task_status(db, task)
    db.commit()

    return {"message": "Checklist item checked", "photo_urls": existing}


@router.post("/{task_id}/items/{item_id}/add-photo")
async def add_photo_to_item(
    task_id: int,
    item_id: int,
    photo: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Add an additional photo to an already-checked checklist item."""
    item = (
        db.query(ChecklistItem)
        .filter(ChecklistItem.id == item_id, ChecklistItem.task_id == task_id)
        .first()
    )
    if not item:
        raise HTTPException(status_code=404, detail="Checklist item not found")

    task = db.query(Task).filter(Task.id == task_id).first()
    require_task_operator(task, current_user)

    upload_dir = os.path.join(settings.UPLOAD_DIR, "checklist", str(task_id))
    os.makedirs(upload_dir, exist_ok=True)
    content, ext = await read_image_upload(photo)
    filename = f"{item_id}_{datetime.now().strftime('%Y%m%d%H%M%S%f')}.{ext}"
    filepath = os.path.join(upload_dir, filename)

    with open(filepath, "wb") as file_obj:
        file_obj.write(content)

    new_url = f"/uploads/checklist/{task_id}/{filename}"
    existing = [u for u in (item.photo_url or "").split(",") if u.strip()]
    existing.append(new_url)
    item.photo_url = ",".join(existing)
    db.commit()

    return {"message": "Photo added", "photo_urls": existing}


@router.post("/{task_id}/permits/{permit_index}/photo", response_model=TaskOut)
async def upload_required_permit_photo(
    task_id: int,
    permit_index: int,
    photo: UploadFile = File(...),
    responsible_person: str = Form(default=""),
    description: str = Form(default=""),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    task = db.query(Task).filter(Task.id == task_id).first()
    require_task_operator(task, current_user, permit=True)

    required_permits = load_required_permits(task)
    if permit_index < 0 or permit_index >= len(required_permits):
        raise HTTPException(status_code=404, detail="Required permit not found")

    permit_data = required_permits[permit_index]
    try:
        permit_type = PermitType(permit_data.get("type"))
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail="Invalid required permit type") from exc
    upload_dir = os.path.join(settings.UPLOAD_DIR, "permits")
    os.makedirs(upload_dir, exist_ok=True)
    content, ext = await read_image_upload(photo)
    filename = f"task_{task_id}_permit_{permit_index}_{datetime.now().strftime('%Y%m%d%H%M%S%f')}.{ext}"
    filepath = os.path.join(upload_dir, filename)

    with open(filepath, "wb") as file_obj:
        file_obj.write(content)

    photo_url = f"/uploads/permits/{filename}"
    existing_permit_id = permit_data.get("permit_id")
    permit = db.query(WorkPermit).filter(WorkPermit.id == existing_permit_id).first() if existing_permit_id else None
    if permit and (permit.area_id != task.area_id or permit.task_id not in (None, task.id)):
        raise HTTPException(status_code=403, detail="Required permit is not available for this task")
    responsible_person = (
        responsible_person.strip()
        or str(permit_data.get("responsible_person") or "").strip()
        or current_user.real_name
        or current_user.username
    )
    permit_description = (
        description.strip()
        or str(permit_data.get("description") or "").strip()
        or str(permit_data.get("reason") or "").strip()
        or f"客户端任务 #{task.id} 拍照办理"
    )

    if permit:
        permit.photo_url = photo_url
        permit.responsible_person = responsible_person
        permit.description = permit_description
        permit.task_id = task.id
    else:
        start_time = get_permit_start_time(permit_type)
        permit = WorkPermit(
            type=permit_type,
            area_id=task.area_id,
            applicant_id=current_user.id,
            responsible_person=responsible_person,
            description=permit_description,
            photo_url=photo_url,
            start_time=start_time,
            end_time=start_time + timedelta(hours=PERMIT_DURATION_HOURS.get(permit_type, 168)),
            status=PermitStatus.ACTIVE,
            task_id=task.id,
        )
        db.add(permit)
        db.flush()

    permit_data.update(
        {
            "photo_url": photo_url,
            "permit_id": permit.id,
            "uploaded_at": datetime.now().isoformat(timespec="seconds"),
        }
    )
    required_permits[permit_index] = permit_data
    save_required_permits(task, required_permits)
    refresh_task_status(db, task)
    db.commit()
    return task_query(db).filter(Task.id == task.id).first()


@router.delete("/{task_id}")
def delete_task(
    task_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    task = db.query(Task).filter(Task.id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    ensure_area_access(db, current_user, task.area_id)

    db.delete(task)
    db.commit()
    return {"message": "Task deleted"}
