import hashlib
import os
import re
from pathlib import Path
from typing import Literal
from urllib.parse import unquote, urlsplit

import httpx
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db, require_admin
from app.models.push_enrollment import PushEnrollment
from app.models.user import User, UserStatus

router = APIRouter(prefix="/api/enterprise-push", tags=["enterprise-push"])
ORIGIN = "https://alphaazure.top"
APP_ID = "demo"
RECIPIENT = "alice"
HOME = "/enterprise-push/"
NO_STORE = {"Cache-Control": "no-store", "Pragma": "no-cache"}


class IssueRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["web", "android"]


class PublishRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=160)
    message: str = Field(min_length=1, max_length=1400)
    click: str = Field(default=HOME, max_length=320)


def push_call(action: str, payload: dict, key: str) -> dict:
    try:
        with httpx.Client(timeout=8, follow_redirects=False, trust_env=False) as client:
            response = client.post(
                f"{ORIGIN}/push/v1/{action}",
                headers={"X-App-Id": APP_ID, "Authorization": f"Bearer {key}"},
                json=payload,
            )
        if response.status_code == 409 and action == "devices":
            raise HTTPException(409, "Device enrollment limit reached")
        response.raise_for_status()
        data = response.json()
        if isinstance(data, dict):
            return data
    except (ValueError, httpx.HTTPError):
        pass
    raise HTTPException(502, "Push service unavailable")


def app_key() -> str:
    try:
        value = Path(os.environ.get("PUSH_APP_KEY_FILE", "/run/secrets/enterprise_push_app_key")).read_text(
            encoding="utf-8",
        ).strip()
        if value and value.isascii() and value.isprintable() and not any(c.isspace() for c in value):
            return value
    except (OSError, ValueError):
        pass
    raise HTTPException(503, "Push credentials are not configured")


@router.post("/devices", status_code=201)
def issue_device(
    body: IssueRequest,
    current: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if current.username != RECIPIENT:
        raise HTTPException(403, "Push account is not assigned to this user")

    key = app_key()
    data = push_call("devices", {"user": current.username, "kind": body.kind, "ttlSeconds": 604800}, key)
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
    if not db.query(User.id).filter_by(username=RECIPIENT, status=UserStatus.APPROVED).first():
        raise HTTPException(404, "Push recipient is not active")
    result = push_call("publish", {"user": RECIPIENT, **body.model_dump()}, app_key())
    if not (
        isinstance(result.get("id"), str) and re.fullmatch(r"[A-Za-z0-9]{12}", result["id"])
        and type(result.get("time")) is int and type(result.get("expires")) is int
    ):
        raise HTTPException(502, "Invalid notification result")
    return JSONResponse({field: result[field] for field in ("id", "time", "expires")}, headers=NO_STORE)
