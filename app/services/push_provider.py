import os
from pathlib import Path

import httpx
from fastapi import HTTPException

ORIGIN = "https://alphaazure.top"
APP_ID = "demo"
HOME = "/enterprise-push/"


def push_call(action: str, payload: dict, key: str) -> dict:
    try:
        with httpx.Client(timeout=8, follow_redirects=False, trust_env=False) as client:
            response = client.post(
                f"{ORIGIN}/push/v1/{action}",
                headers={"X-App-Id": APP_ID, "Authorization": f"Bearer {key}"},
                json=payload,
            )
        if response.status_code == 409 and action == "devices":
            raise HTTPException(409, "通知设备已达上限")
        if response.status_code == 400 and action == "devices":
            raise HTTPException(409, "通知账号正在同步，请稍后重试")
        response.raise_for_status()
        data = response.json()
        if isinstance(data, dict):
            return data
    except (ValueError, httpx.HTTPError):
        pass
    raise HTTPException(502, "推送服务暂不可用")


def app_key() -> str:
    try:
        value = Path(os.environ.get("PUSH_APP_KEY_FILE", "/run/secrets/enterprise_push_app_key")).read_text(
            encoding="utf-8",
        ).strip()
        if value and value.isascii() and value.isprintable() and not any(c.isspace() for c in value):
            return value
    except (OSError, ValueError):
        pass
    raise HTTPException(503, "推送服务尚未配置")
