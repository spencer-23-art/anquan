import hashlib
import hmac
import os
import secrets
import time
from collections import defaultdict
from datetime import timedelta
from threading import Lock
from cryptography.fernet import Fernet
from fastapi import Depends, HTTPException, Request, Response
import jwt
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session
from app.core.security import decode_access_claims
from app.config import settings
from app.database import SessionLocal as HostSessionLocal
from app.models.area import Area as HostArea
from app.models.user import User as HostUser, UserRole as HostUserRole, UserStatus as HostUserStatus
from app.services.area_scope import collect_descendant_area_ids
from . import config
from .config import DATA, COOKIE, SECURE_COOKIE
from .db import get_db, now
from .models import Account, AuthSession, Enrollment, Person, Audit, TrainingEvent

key_file = DATA / 'encryption.key'
if not key_file.exists():
    try:
        with key_file.open('xb') as stream:
            stream.write(Fernet.generate_key())
    except FileExistsError:
        pass
KEY = key_file.read_bytes().strip()
fernet = Fernet(KEY)


def encrypt(value: str) -> str:
    return fernet.encrypt(str(value).encode()).decode() if value else ''


def decrypt(value: str) -> str:
    return fernet.decrypt(value.encode()).decode() if value else ''


def identity_hash(value: str) -> str:
    return hmac.new(KEY, value.strip().upper().encode(), hashlib.sha256).hexdigest()


def token_hash(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def hash_password(value: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.scrypt(value.encode(), salt=salt.encode(), n=16384, r=8, p=1).hex()
    return f'scrypt${salt}${digest}'


def check_password(value: str, stored: str) -> bool:
    try:
        _, salt, digest = stored.split('$')
        candidate = hashlib.scrypt(value.encode(), salt=salt.encode(), n=16384, r=8, p=1).hex()
        return hmac.compare_digest(candidate, digest)
    except (ValueError, TypeError):
        return False


REMEMBERED_SESSION_LIFETIME = timedelta(days=30)
REMEMBERED_TOKEN_PREFIX = 'r.'
MEDIA_COOKIE = 'edu_media'
MEDIA_AUDIENCE = 'edu-media'
MEDIA_MAX_AGE = 3600

_ROLE_MAP = {
    HostUserRole.ADMIN: 'safety',
    HostUserRole.PROJECT_MANAGER: 'safety',
    HostUserRole.INSPECTOR: 'safety',
    HostUserRole.PRODUCTION_MANAGER: 'viewer',
    HostUserRole.CONSTRUCTOR: 'viewer',
    HostUserRole.EXTERNAL: 'viewer',
}


_AREA_CATALOG_TTL_SECONDS = 30.0
_area_catalog_lock = Lock()
_area_catalog_cache: tuple[float, dict[int, dict]] | None = None


def invalidate_host_area_cache() -> None:
    global _area_catalog_cache
    with _area_catalog_lock:
        _area_catalog_cache = None


def host_area_catalog() -> dict[int, dict]:
    bypass_cache = bool(os.environ.get('PYTEST_CURRENT_TEST'))
    now_ts = time.monotonic()
    global _area_catalog_cache
    if not bypass_cache:
        with _area_catalog_lock:
            if _area_catalog_cache is not None and _area_catalog_cache[0] > now_ts:
                return {k: dict(v) for k, v in _area_catalog_cache[1].items()}

    with HostSessionLocal() as host_db:
        rows = host_db.query(HostArea).all()
    by_id = {row.id: row for row in rows}
    catalog: dict[int, dict] = {}
    for row in rows:
        parts = [row.name]
        seen = {row.id}
        parent_id = row.parent_id
        while parent_id and parent_id not in seen and parent_id in by_id:
            seen.add(parent_id)
            parent = by_id[parent_id]
            parts.insert(0, parent.name)
            parent_id = parent.parent_id
        catalog[row.id] = {
            'id': row.id,
            'name': row.name,
            'parent_id': row.parent_id,
            'full_name': ' / '.join(parts),
            'is_active': bool(row.is_active),
        }
    if not bypass_cache:
        with _area_catalog_lock:
            _area_catalog_cache = (time.monotonic() + _AREA_CATALOG_TTL_SECONDS, catalog)
    return {k: dict(v) for k, v in catalog.items()}


def get_allowed_area_ids(user: Account) -> list[int] | None:
    return getattr(user, '_allowed_area_ids', None)


def get_managed_area_id(user: Account) -> int | None:
    return getattr(user, '_managed_area_id', None)


def is_edu_editor(user: Account) -> bool:
    return user.role in ('admin', 'safety')


def _media_cookie_path() -> str:
    return config.BASE_PATH + '/api/edu/files'


def _set_media_cookie(request: Request, response: Response, expires_at, subject: str) -> None:
    if not isinstance(expires_at, (int, float)):
        return
    remaining = int(expires_at - time.time())
    lifetime = min(remaining, MEDIA_MAX_AGE)
    if lifetime <= 0:
        return
    token = jwt.encode(
        {'sub': subject, 'aud': MEDIA_AUDIENCE, 'exp': int(time.time()) + lifetime},
        settings.SECRET_KEY, algorithm=settings.ALGORITHM,
    )
    response.set_cookie(
        MEDIA_COOKIE, token, max_age=lifetime, path=_media_cookie_path(),
        secure=SECURE_COOKIE or request.url.scheme == 'https', httponly=True, samesite='strict',
    )


def clear_media_cookie(response: Response) -> None:
    response.delete_cookie(MEDIA_COOKIE, path=_media_cookie_path(), httponly=True, samesite='strict')


def _read_media_subject(request: Request) -> str | None:
    try:
        return jwt.decode(
            request.cookies.get(MEDIA_COOKIE, ''), settings.SECRET_KEY,
            algorithms=[settings.ALGORITHM], audience=MEDIA_AUDIENCE,
            options={'require': ['exp', 'aud', 'sub']},
        )['sub']
    except jwt.InvalidTokenError:
        return None


def _resolve_bearer_account(
    request: Request, response: Response, db: Session, *, allow_media: bool = False,
) -> Account | None:
    auth_header = request.headers.get('Authorization', '')
    claims = None
    if auth_header.lower().startswith('bearer '):
        claims = decode_access_claims(auth_header[7:].strip())
        sub = claims['sub'] if claims else None
    elif allow_media and request.query_params.get('staff') == '1':
        sub = _read_media_subject(request)
    else:
        return None
    if not sub:
        raise HTTPException(401, '登录已过期，请重新登录')
    try:
        host_uid = int(sub)
    except (TypeError, ValueError):
        raise HTTPException(401, '登录已过期，请重新登录')

    with HostSessionLocal() as host_db:
        host_user = host_db.get(HostUser, host_uid)
        if not host_user or host_user.status != HostUserStatus.APPROVED:
            raise HTTPException(401, '账号未激活或已停用，请重新登录')
        is_super = host_user.is_super_admin
        mapped_role = 'admin' if is_super else _ROLE_MAP.get(host_user.role, 'viewer')
        display_name = (host_user.real_name or host_user.username or f'用户{host_user.id}')[:80]
        host_user_id = host_user.id
        host_role_val = host_user.role.value
        managed_area_id = host_user.managed_area_id
        allowed_area_ids = (
            None
            if is_super
            else (
                collect_descendant_area_ids(host_db, managed_area_id)
                if managed_area_id is not None
                else []
            )
        )

    shadow_username = f'aq:{host_user_id}'
    account = db.scalar(select(Account).where(Account.username == shadow_username))
    if not account:
        account = Account(
            username=shadow_username,
            name=display_name,
            password_hash='',
            role=mapped_role,
            active=True,
        )
        db.add(account)
        db.commit()
        db.refresh(account)
    else:
        changed = False
        if account.name != display_name:
            account.name = display_name
            changed = True
        if account.role != mapped_role:
            account.role = mapped_role
            changed = True
        if changed:
            db.commit()
            db.refresh(account)

    if not account.active:
        raise HTTPException(403, '该账号在工人管理模块已停用')
    request.state.auth_session = None
    account._host_user_id = host_user_id
    account._host_role = host_role_val
    account._is_super_admin = is_super
    account._managed_area_id = managed_area_id
    account._allowed_area_ids = allowed_area_ids
    if claims and not allow_media:
        _set_media_cookie(request, response, claims['exp'], sub)
    return account


def set_session_cookie(response: Response, token: str, lifetime: timedelta):
    response.set_cookie(
        COOKIE,
        token,
        httponly=True,
        secure=SECURE_COOKIE,
        samesite='strict',
        max_age=int(lifetime.total_seconds()),
        path='/',
    )


def create_session(db: Session, account: Account, response: Response, *, remember_me: bool = False):
    token = secrets.token_urlsafe(40)
    lifetime = timedelta(hours=12)
    if remember_me:
        token = REMEMBERED_TOKEN_PREFIX + token
        lifetime = REMEMBERED_SESSION_LIFETIME
    csrf = secrets.token_hex(24)
    db.add(AuthSession(token_hash=token_hash(token), account_id=account.id, csrf=csrf, expires_at=now() + lifetime))
    db.commit()
    set_session_cookie(response, token, lifetime)
    return {
        'id': account.id,
        'name': account.name,
        'username': account.username,
        'role': account.role,
        'person_id': account.person_id,
        'team_id': account.team_id,
        'csrf': csrf,
    }


def renew_remembered_session(request: Request, response: Response, db: Session):
    session = getattr(request.state, 'auth_session', None)
    if session is None:
        return
    token = request.cookies.get(COOKIE, '')
    if not token.startswith(REMEMBERED_TOKEN_PREFIX):
        return
    current_time = now()
    expires_at = current_time + REMEMBERED_SESSION_LIFETIME
    if not current_time < session.expires_at <= expires_at - timedelta(days=1):
        return
    renewed = db.execute(
        update(AuthSession)
        .where(AuthSession.token_hash == session.token_hash, AuthSession.expires_at == session.expires_at)
        .values(expires_at=expires_at)
    ).rowcount
    db.commit()
    if renewed:
        set_session_cookie(response, token, REMEMBERED_SESSION_LIFETIME)


def current_user(request: Request, response: Response, db: Session = Depends(get_db)) -> Account:
    bearer_account = _resolve_bearer_account(request, response, db)
    if bearer_account is not None:
        return bearer_account

    token = request.cookies.get(COOKIE, '')
    session = db.get(AuthSession, token_hash(token)) if token else None
    account = db.get(Account, session.account_id) if session and session.expires_at > now() else None
    if not account or not account.active:
        raise HTTPException(401, '登录已过期，请重新登录')
    if request.method not in ('GET', 'HEAD', 'OPTIONS') and not hmac.compare_digest(
        request.headers.get('X-CSRF-Token', ''), session.csrf
    ):
        raise HTTPException(403, '安全校验失效，请刷新页面后重试')
    request.state.auth_session = session
    return account


def asset_user(request: Request, response: Response, db: Session = Depends(get_db)) -> Account:
    return _resolve_bearer_account(request, response, db, allow_media=True) or current_user(request, response, db)


def non_worker(user: Account = Depends(current_user)):
    if user.role == 'worker':
        raise HTTPException(403, '工人账号请使用工人端入口')
    return user


def staff(user: Account = Depends(current_user)):
    if user.role not in ('admin', 'safety', 'foreman'):
        raise HTTPException(403, '仅安全员、项目经理和管理员可执行此操作')
    return user


def manager(user: Account = Depends(current_user)):
    if user.role not in ('admin', 'safety'):
        raise HTTPException(403, '此操作需要安全员、项目经理或管理员权限')
    return user


def admin(user: Account = Depends(current_user)):
    if user.role != 'admin':
        raise HTTPException(403, '此操作需要管理员权限')
    return user


def resolve_read_area_filter(user: Account, area_id: int | None = None) -> tuple[bool, list[int] | None]:
    allowed = get_allowed_area_ids(user)
    if area_id == 0:
        area_id = None
    if allowed is None:
        if area_id == -1:
            return True, None
        if area_id and area_id > 0:
            with HostSessionLocal() as host_db:
                descendants = collect_descendant_area_ids(host_db, area_id)
            return False, (descendants or [area_id])
        return False, None

    if area_id == -1:
        raise HTTPException(403, '仅超级管理员可查看未分配区域数据')
    if area_id and area_id > 0:
        if area_id not in allowed:
            raise HTTPException(403, '无权查看其他区域的三级教育信息')
        with HostSessionLocal() as host_db:
            descendants = collect_descendant_area_ids(host_db, area_id)
        matched = [aid for aid in (descendants or [area_id]) if aid in allowed]
        return False, (matched or [area_id])
    return False, allowed


def resolve_write_area_id(
    user: Account,
    requested_area_id: int | None,
    *,
    fallback_area_id: int | None = None,
) -> int | None:
    if requested_area_id is not None and requested_area_id < 0:
        raise HTTPException(400, '所选区域无效')
    if requested_area_id == 0:
        requested_area_id = None
    catalog = host_area_catalog()
    allowed = get_allowed_area_ids(user)
    if allowed is None:
        target = requested_area_id if requested_area_id is not None else fallback_area_id
        if target is not None:
            area_info = catalog.get(target)
            if not area_info:
                raise HTTPException(400, '所选区域不存在')
            if not area_info['is_active']:
                raise HTTPException(409, '已归档区域不可写入三级教育记录')
        return target

    if not allowed:
        raise HTTPException(403, '当前账号尚未绑定负责区域，请联系管理员在「用户与授权」中分配区域')

    managed = get_managed_area_id(user)
    default_area = managed if (managed is not None and managed in allowed) else allowed[0]
    target = (
        requested_area_id
        if requested_area_id is not None
        else (fallback_area_id if (fallback_area_id is not None and fallback_area_id in allowed) else default_area)
    )
    if target not in allowed:
        raise HTTPException(403, '无权操作其他区域的三级教育数据')
    area_info = catalog.get(target)
    if not area_info:
        raise HTTPException(400, '所选区域不存在')
    if not area_info['is_active']:
        raise HTTPException(409, '已归档区域不可写入三级教育记录')
    return target


def apply_area_filter(query, column, user: Account, area_id: int | None = None):
    unassigned_only, area_ids = resolve_read_area_filter(user, area_id)
    if unassigned_only:
        return query.where(column.is_(None))
    if area_ids is None:
        return query
    if not area_ids:
        return query.where(column == -1)
    return query.where(column.in_(area_ids))


def latest_enrollment_subquery():
    return select(func.max(Enrollment.id)).group_by(Enrollment.person_id)


def visible_enrollments(db: Session, user: Account, area_id: int | None = None):
    query = select(Enrollment)
    if user.role == 'worker':
        return query.where(Enrollment.person_id == user.person_id)
    query = query.where(Enrollment.id.in_(latest_enrollment_subquery()))
    if user.role == 'foreman':
        return (
            query.where(Enrollment.team_id == user.team_id, Enrollment.status == 'active')
            if user.team_id
            else query.where(Enrollment.id == -1)
        )
    return apply_area_filter(query, Enrollment.area_id, user, area_id)


def require_person(db: Session, user: Account, person_id: int):
    person = db.get(Person, person_id)
    if not person:
        raise HTTPException(404, '人员不存在')
    if user.role == 'worker' and user.person_id != person.id:
        raise HTTPException(403, '只能访问本人的档案')
    if user.role == 'foreman' and not db.scalar(visible_enrollments(db, user).where(Enrollment.person_id == person.id)):
        raise HTTPException(403, '只能访问本班组的人员')
    if user.role != 'worker' and get_allowed_area_ids(user) is not None:
        if not db.scalar(visible_enrollments(db, user).where(Enrollment.person_id == person.id)):
            raise HTTPException(403, '无权访问其他区域的人员档案')
    return person


def require_enrollment(db: Session, user: Account, enrollment_id: int):
    row = db.get(Enrollment, enrollment_id)
    if not row:
        raise HTTPException(404, '未找到进场记录')
    if user.role == 'worker' and row.person_id != user.person_id:
        raise HTTPException(403, '只能访问本人的进场记录')
    if user.role == 'foreman' and not db.scalar(visible_enrollments(db, user).where(Enrollment.id == enrollment_id)):
        raise HTTPException(403, '只能访问本班组的进场记录')
    allowed = get_allowed_area_ids(user)
    if user.role not in ('worker', 'foreman') and allowed is not None:
        if row.area_id not in allowed or not db.scalar(
            visible_enrollments(db, user).where(Enrollment.id == enrollment_id)
        ):
            raise HTTPException(403, '无权访问其他区域或已转出的进场记录')
    return row


def require_event(db: Session, user: Account, event_id: int) -> TrainingEvent:
    event = db.get(TrainingEvent, event_id)
    if not event:
        raise HTTPException(404, '场次不存在')
    allowed = get_allowed_area_ids(user)
    if allowed is not None and event.area_id not in allowed:
        raise HTTPException(403, '无权操作或查看其他区域的培训场次')
    return event


def audit(db: Session, user: Account | None, action: str, entity: str, message: str):
    db.add(Audit(actor_id=user.id if user else None, action=action, entity=entity, message=message))


_attempts = defaultdict(list)
_rate_lock = Lock()


def rate_limit(key: str, limit=10, seconds=300):
    with _rate_lock:
        current = time.monotonic()
        _attempts[key] = [t for t in _attempts[key] if current - t < seconds]
        if len(_attempts[key]) >= limit:
            raise HTTPException(429, '操作过于频繁，请稍后再试')
        _attempts[key].append(current)
        if len(_attempts) > 5000:
            for k in list(_attempts):
                if not _attempts[k] or current - _attempts[k][-1] >= seconds:
                    _attempts.pop(k, None)
