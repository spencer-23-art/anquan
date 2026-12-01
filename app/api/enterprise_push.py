import hashlib
import re
from typing import Literal
from urllib.parse import unquote, urlsplit

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db, require_admin
from app.models.push_enrollment import PushEnrollment, PushRecipient
from app.models.user import User, UserStatus
from app.services.push_provider import HOME, ORIGIN, app_key, push_call
from app.services.task_push import PUSH_ROLES

router = APIRouter(prefix="/api/enterprise-push", tags=["enterprise-push"])
NO_STORE = {"Cache-Control": "no-store", "Pragma": "no-cache"}


class IssueRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["web", "android"]


class PublishRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    recipient_id: int = Field(gt=0)
    title: str = Field(min_length=1, max_length=160)
    message: str = Field(min_length=1, max_length=1400)
    click: str = Field(default=HOME, max_length=320)


@router.post("/devices", status_code=201)
def issue_device(
    body: IssueRequest,
    current: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if current.role not in PUSH_ROLES:
        raise HTTPException(403, "只有安全员和施工员可以绑定任务通知")
    recipient = db.get(PushRecipient, current.id)
    if not recipient:
        raise HTTPException(409, "通知账号正在同步，请稍后重试")

    key = app_key()
    data = push_call("devices", {"user": recipient.audience, "kind": body.kind, "ttlSeconds": 604800}, key)
    device_id, device_key, expires = (data.get(field) for field in ("deviceId", "deviceKey", "expires"))
    valid_id = isinstance(device_id, str) and re.fullmatch(r"[0-9a-f]{32}", device_id)
    if not (
        valid_id and isinstance(device_key, str) and re.fullmatch(r"[A-Za-z0-9_-]{43}", device_key)
        and type(expires) is int and expires > 0 and data.get("origin") == ORIGIN
    ):
        raise HTTPException(502, "Invalid device enrollment response")

    try:
        db.add(PushEnrollment(
            device_id=device_id, user_id=current.id, kind=body.kind, expires=expires,
            key_digest=hashlib.sha256(device_key.encode("ascii")).hexdigest(),
        ))
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        try:
            push_call("revoke", {"deviceId": device_id}, key)
        except HTTPException:
            pass
        raise HTTPException(503, "Device enrollment could not be saved") from None

    return JSONResponse(
        {"deviceId": device_id, "deviceKey": device_key, "expires": expires, "origin": ORIGIN, "kind": body.kind},
        status_code=201, headers=NO_STORE,
    )


@router.post("/publish")
def publish(
    body: PublishRequest,
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    try:
        click = urlsplit(body.click)
        decoded = unquote(body.click)
        valid_path = (
            body.click.startswith(HOME) and click.path == HOME and not click.netloc and not click.scheme
            and re.fullmatch(r"[\x21-\x7e]{1,320}", body.click)
            and not any(ord(char) < 32 or char == "\\" for char in decoded)
        )
        valid_text = len(body.title.encode("utf-8")) <= 160 and len(body.message.encode("utf-8")) <= 1400
    except ValueError:
        valid_path = valid_text = False
    if not valid_path or not valid_text:
        raise HTTPException(400, "Invalid notification text or destination")
    user = db.get(User, body.recipient_id)
    recipient = db.get(PushRecipient, body.recipient_id)
    if not user or user.status != UserStatus.APPROVED or user.role not in PUSH_ROLES or not recipient:
        raise HTTPException(404, "该人员未启用任务通知")
    result = push_call(
        "publish", {"user": recipient.audience, **body.model_dump(exclude={"recipient_id"})}, app_key(),
    )
    if not (
        isinstance(result.get("id"), str) and re.fullmatch(r"[A-Za-z0-9]{12}", result["id"])
        and type(result.get("time")) is int and type(result.get("expires")) is int
    ):
        raise HTTPException(502, "Invalid notification result")
    return JSONResponse({field: result[field] for field in ("id", "time", "expires")}, headers=NO_STORE)
