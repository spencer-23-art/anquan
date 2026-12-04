from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.api.deps import TASK_DISPATCHER_ROLES, get_current_user, get_db
from app.api.permits import scoped_permit_query
from app.config import settings
from app.models.fine_ticket import FineTicket
from app.models.safety_log_export import SafetyLogExport
from app.models.task import ChecklistItem, Task
from app.models.user import User, UserRole
from app.models.work_permit import WorkPermit, WorkPermitRenewal
from app.services.area_scope import is_area_scoped_user, managed_area_ids

router = APIRouter(prefix="/api/files", tags=["files"])


def can_access_upload(db: Session, user: User, upload_url: str) -> bool:
    if user.role == UserRole.ADMIN:
        return True

    allowed_area_ids = managed_area_ids(db, user)
    task_query = (
        db.query(Task)
        .join(ChecklistItem, ChecklistItem.task_id == Task.id)
        .filter(
            or_(
                ChecklistItem.photo_url == upload_url,
                ChecklistItem.photo_url.startswith(upload_url + ",", autoescape=True),
                ChecklistItem.photo_url.endswith("," + upload_url, autoescape=True),
                ChecklistItem.photo_url.contains("," + upload_url + ",", autoescape=True),
            )
        )
    )

    task_access = Task.assignee_id == user.id
    if user.role == UserRole.INSPECTOR:
        task_access = task_access & Task.area_id.in_(allowed_area_ids or [])
    if user.role in TASK_DISPATCHER_ROLES:
        if allowed_area_ids is None:
            task_access = Task.id.isnot(None)
        else:
            task_access = or_(task_access, Task.area_id.in_(allowed_area_ids))
    if task_query.filter(task_access).first():
        return True
    if user.role == UserRole.CONSTRUCTOR:
        return False

    permit = scoped_permit_query(db, user).filter(or_(
        WorkPermit.photo_url == upload_url,
        WorkPermit.id.in_(db.query(WorkPermitRenewal.permit_id).filter(or_(
            WorkPermitRenewal.old_photo_url == upload_url,
            WorkPermitRenewal.new_photo_url == upload_url,
        ))),
    ))
    if permit.first():
        return True

    if is_area_scoped_user(user):
        relative = upload_url.removeprefix("/uploads/")
        windows_suffix = "\\" + relative.replace("/", "\\")
        fines = db.query(FineTicket).filter(or_(
            FineTicket.document_path == relative,
            FineTicket.document_path.endswith("/" + relative, autoescape=True),
            FineTicket.document_path.endswith(windows_suffix, autoescape=True),
        ))
        exports = db.query(SafetyLogExport).filter(SafetyLogExport.file_path == upload_url)
        if allowed_area_ids is not None:
            fines = fines.filter(FineTicket.area_id.in_(allowed_area_ids))
            exports = exports.filter(SafetyLogExport.area_id.in_(allowed_area_ids))
        return fines.first() is not None or exports.first() is not None
    return False


@router.get("/{file_path:path}")
def get_protected_file(
    file_path: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    uploads_root = Path(settings.UPLOAD_DIR).resolve()
    target = (uploads_root / file_path).resolve()

    if uploads_root not in target.parents and target != uploads_root:
        raise HTTPException(status_code=400, detail="Invalid file path")
    if not target.exists() or not target.is_file():
        raise HTTPException(status_code=404, detail="File not found")

    upload_url = f"/uploads/{target.relative_to(uploads_root).as_posix()}"
    if not can_access_upload(db, user, upload_url):
        raise HTTPException(status_code=403, detail="No permission to access this file")

    return FileResponse(
        target,
        headers={
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
        },
    )
