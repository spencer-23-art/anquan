import logging
import time

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models.push_enrollment import PushRecipient, TaskPushDelivery
from app.models.task import Task, TaskKind, TaskStatus
from app.models.user import User, UserRole, UserStatus
from app.services.push_provider import HOME, app_key, push_call
from app.services.task_assignment import ROLE_FOR_KIND

PUSH_ROLES = (UserRole.INSPECTOR, UserRole.CONSTRUCTOR)
logger = logging.getLogger(__name__)


def queue_task_push(db: Session, task: Task) -> None:
    now = int(time.time())
    db.add(TaskPushDelivery(task_id=task.id, assignee_id=task.assignee_id,
                            next_attempt=now, expires_at=now + 86400))


def deliver_task_pushes() -> None:
    try:
        key = app_key()
    except HTTPException:
        return

    now = int(time.time())
    with SessionLocal() as db:
        db.query(TaskPushDelivery).filter(TaskPushDelivery.expires_at <= now).delete()
        task_ids = [row.task_id for row in db.query(TaskPushDelivery.task_id).filter(
            TaskPushDelivery.next_attempt <= now,
        ).order_by(TaskPushDelivery.next_attempt, TaskPushDelivery.task_id).limit(12)]
        db.commit()

        for task_id in task_ids:
            # Claim before the HTTP call so another worker cannot publish the same row concurrently.
            claimed = db.query(TaskPushDelivery).filter(
                TaskPushDelivery.task_id == task_id,
                TaskPushDelivery.next_attempt <= now,
            ).update({"next_attempt": int(time.time()) + 90})
            db.commit()
            if not claimed:
                continue
            delivery = db.get(TaskPushDelivery, task_id)
            if not delivery:
                continue
            task = db.get(Task, task_id)
            assignee = db.get(User, delivery.assignee_id)
            role = ROLE_FOR_KIND.get(task.kind) if task else None
            if (not task or task.assignee_id != delivery.assignee_id or task.status == TaskStatus.COMPLETED
                    or not assignee or assignee.status != UserStatus.APPROVED or assignee.role != role):
                db.delete(delivery)
                db.commit()
                continue
            recipient = db.get(PushRecipient, assignee.id)
            if not recipient:
                continue
            payload = {
                "user": recipient.audience,
                "title": "新的安全巡查任务" if task.kind == TaskKind.SAFETY else "新的质量检查任务",
                "message": "你收到一项新的任务，请打开应用查看。",
                "click": f"{HOME}?task={task_id}",
            }
            db.rollback()
            try:
                push_call("publish", payload, key)
            except HTTPException:
                logger.warning("Task notification pending retry: task_id=%d", task_id)
                continue
            db.query(TaskPushDelivery).filter_by(task_id=task_id).delete()
            db.commit()
