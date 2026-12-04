import secrets
from datetime import timedelta
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select, func, delete
from sqlalchemy.orm import Session
from .config import COOKIE
from .db import get_db, now
from .domain import current_enrollment
from .models import Account, AuthSession, Project, Invitation, Person, Organization, Attempt, Enrollment
from .public_urls import invitation_url
from .schemas import LoginInput, SetupInput
from .security import (
    clear_media_cookie,
    current_user,
    admin,
    manager,
    hash_password,
    check_password,
    create_session,
    token_hash,
    rate_limit,
    require_person,
    require_event,
    audit,
    renew_remembered_session,
    host_area_catalog,
    get_allowed_area_ids,
    get_managed_area_id,
    is_edu_editor,
    resolve_write_area_id,
)

router = APIRouter(prefix='/api/edu', tags=['edu'])


@router.delete('/auth/media-session', status_code=204)
def logout_media(response: Response):
    clear_media_cookie(response)


def project_payload(db):
    project = db.get(Project, 1)
    return {
        k: getattr(project, k)
        for k in ('id', 'name', 'company', 'address', 'safety_contact', 'passing_score', 'exam_minutes', 'question_count')
    }


@router.get('/health')
def edu_health():
    return {'status': 'ok', 'service': 'zhuan-edu', 'version': '1.0.0'}


@router.get('/setup')
def setup_status(db: Session = Depends(get_db)):
    return {
        'required': not bool(
            db.scalar(select(func.count()).select_from(Account).where(Account.role == 'admin', Account.active == True))
        )
    }


@router.post('/setup')
def setup(payload: SetupInput, request: Request, response: Response, db: Session = Depends(get_db)):
    client_host = request.client.host if request.client else ''
    rate_limit('setup:' + client_host, 5)
    if client_host not in ('127.0.0.1', '::1', 'localhost', 'testclient'):
        raise HTTPException(403, '请先在服务器本机完成首次管理员设置')
    if db.scalar(select(Account).where(Account.role == 'admin', Account.active == True)):
        raise HTTPException(409, '系统已完成初始化')
    if len(payload.password) < 10:
        raise HTTPException(422, '请设置至少 10 位的管理员密码')
    account = Account(
        username=payload.username.strip(),
        name=payload.name,
        password_hash=hash_password(payload.password),
        role='admin',
    )
    db.add(account)
    project = db.get(Project, 1)
    project.name = payload.project_name
    db.flush()
    audit(db, account, 'setup', 'project:1', '完成工作台初始化')
    return {**create_session(db, account, response), 'project': project_payload(db)}


@router.post('/auth/login')
def login(payload: LoginInput, request: Request, response: Response, db: Session = Depends(get_db)):
    client_host = request.client.host if request.client else ''
    rate_limit('login:' + client_host)
    account = db.scalar(select(Account).where(Account.username == payload.username.strip()))
    if not account or not account.active or not check_password(payload.password, account.password_hash):
        raise HTTPException(401, '账号或密码不正确')
    audit(db, account, 'login', 'account:' + str(account.id), '账号登录')
    return {**create_session(db, account, response, remember_me=payload.remember_me), 'project': project_payload(db)}


@router.get('/auth/me')
def me(
    request: Request,
    response: Response,
    user: Account = Depends(current_user),
    db: Session = Depends(get_db),
):
    renew_remembered_session(request, response, db)
    session = getattr(request.state, 'auth_session', None)
    managed_id = get_managed_area_id(user)
    areas = host_area_catalog() if managed_id is not None else {}
    return {
        'id': user.id,
        'name': user.name,
        'username': user.username,
        'role': user.role,
        'host_role': getattr(user, '_host_role', None),
        'can_edit': is_edu_editor(user),
        'is_super_admin': bool(getattr(user, '_is_super_admin', user.role == 'admin')),
        'managed_area_id': managed_id,
        'managed_area_name': areas[managed_id]['full_name'] if managed_id in areas else '',
        'allowed_area_ids': get_allowed_area_ids(user),
        'person_id': user.person_id,
        'team_id': user.team_id,
        'csrf': session.csrf if session else '',
        'project': project_payload(db),
    }


@router.post('/auth/logout')
def logout(
    request: Request,
    response: Response,
    user: Account = Depends(current_user),
    db: Session = Depends(get_db),
):
    session = getattr(request.state, 'auth_session', None)
    if session is not None:
        db.execute(delete(AuthSession).where(AuthSession.token_hash == session.token_hash))
        db.commit()
    response.delete_cookie(COOKIE, path='/')
    return {'ok': True}


class PasswordInput(BaseModel):
    current_password: str = Field(max_length=200)
    new_password: str = Field(min_length=10, max_length=200)


@router.post('/auth/password')
def password(payload: PasswordInput, user: Account = Depends(current_user), db: Session = Depends(get_db)):
    account = db.get(Account, user.id)
    if not account or not account.password_hash or not check_password(payload.current_password, account.password_hash):
        raise HTTPException(400, '当前密码不正确')
    account.password_hash = hash_password(payload.new_password)
    db.execute(delete(AuthSession).where(AuthSession.account_id == user.id))
    audit(db, user, 'password', 'account:' + str(user.id), '修改登录密码并撤销旧会话')
    db.commit()
    return {'ok': True}


class AccountInput(BaseModel):
    username: str = Field(min_length=3, max_length=80)
    name: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=10, max_length=200)
    role: str = 'safety'
    team_id: int | None = None


@router.get('/accounts')
def accounts(user: Account = Depends(admin), db: Session = Depends(get_db)):
    return [
        {'id': a.id, 'username': a.username, 'name': a.name, 'role': a.role, 'team_id': a.team_id, 'active': a.active}
        for a in db.scalars(select(Account).where(Account.role != 'worker').order_by(Account.id))
    ]


@router.post('/accounts')
def add_account(payload: AccountInput, user: Account = Depends(admin), db: Session = Depends(get_db)):
    if payload.role not in ('admin', 'safety', 'foreman'):
        raise HTTPException(422, '无效的角色')
    if payload.role == 'foreman':
        team = db.get(Organization, payload.team_id) if payload.team_id else None
        if not team or team.kind != 'team':
            raise HTTPException(422, '班组负责人必须绑定班组')
    if db.scalar(select(Account).where(Account.username == payload.username)):
        raise HTTPException(409, '账号已存在')
    account = Account(
        username=payload.username,
        name=payload.name,
        password_hash=hash_password(payload.password),
        role=payload.role,
        team_id=payload.team_id,
    )
    db.add(account)
    audit(db, user, 'account.create', 'accounts', '创建管理账号')
    db.commit()
    return {'id': account.id}


@router.post('/accounts/{account_id}/toggle')
def toggle_account(account_id: int, user: Account = Depends(admin), db: Session = Depends(get_db)):
    account = db.get(Account, account_id)
    if not account or account.id == user.id:
        raise HTTPException(400, '无法停用当前账号')
    account.active = not account.active
    db.execute(delete(AuthSession).where(AuthSession.account_id == account.id))
    audit(db, user, 'account.toggle', f'account:{account_id}', '变更账号启用状态')
    db.commit()
    return {'active': account.active}


class AccountTeamInput(BaseModel):
    team_id: int | None = None


@router.put('/accounts/{account_id}/team')
def update_account_team(account_id: int, payload: AccountTeamInput, user: Account = Depends(admin), db: Session = Depends(get_db)):
    account = db.get(Account, account_id)
    if not account or account.role == 'worker':
        raise HTTPException(404, '账号不存在')
    if payload.team_id is not None:
        team = db.get(Organization, payload.team_id)
        if not team or team.kind != 'team':
            raise HTTPException(422, '班组不存在')
    account.team_id = payload.team_id
    audit(db, user, 'account.team', f'account:{account_id}', '调整账号关联班组')
    db.commit()
    return {'id': account.id, 'team_id': account.team_id}


class InvitationInput(BaseModel):
    kind: str = 'register'
    team_id: int | None = None
    person_id: int | None = None
    event_id: int | None = None
    area_id: int | None = None


@router.post('/invitations')
def invite(payload: InvitationInput, request: Request, user: Account = Depends(manager), db: Session = Depends(get_db)):
    if payload.kind not in ('register', 'worker', 'checkin'):
        raise HTTPException(422, '无效邀请类型')
    team_id = user.team_id if user.role == 'foreman' else payload.team_id
    inv_area_id: int | None = None
    if payload.kind == 'worker':
        if not payload.person_id:
            raise HTTPException(422, '请选择人员')
        person = require_person(db, user, payload.person_id)
        cur = current_enrollment(db, person.id)
        inv_area_id = cur.area_id if cur else None
    elif payload.kind == 'checkin':
        if user.role == 'foreman':
            raise HTTPException(403, '签到码由安全员发布')
        if not payload.event_id:
            raise HTTPException(422, '请选择培训场次')
        ev = require_event(db, user, payload.event_id)
        inv_area_id = ev.area_id
    else:
        inv_area_id = resolve_write_area_id(user, payload.area_id)
    if team_id:
        team = db.get(Organization, team_id)
        if not team or team.kind != 'team':
            raise HTTPException(422, '班组不存在')
    token = secrets.token_urlsafe(32)
    url = invitation_url(request, token)
    lifetime = timedelta(minutes=30) if payload.kind == 'worker' else timedelta(hours=12)
    row = Invitation(
        token_hash=token_hash(token),
        kind=payload.kind,
        team_id=team_id,
        person_id=payload.person_id,
        event_id=payload.event_id,
        area_id=inv_area_id,
        expires_at=now() + lifetime,
    )
    db.add(row)
    audit(db, user, 'invitation', payload.kind, '生成限时邀请链接')
    db.commit()
    return {'token': token, 'kind': payload.kind, 'url': url, 'expires_at': row.expires_at.isoformat() + 'Z'}


def get_invitation(db, token, kind=None):
    row = db.scalar(select(Invitation).where(Invitation.token_hash == token_hash(token)))
    if not row or row.expires_at <= now() or (row.used and row.kind != 'worker') or (kind and row.kind != kind):
        raise HTTPException(410, '此链接已失效，请向安全员获取新链接')
    return row


@router.get('/public/invitation/{token}')
def invitation_context(token: str, request: Request, db: Session = Depends(get_db)):
    client_host = request.client.host if request.client else ''
    rate_limit('invite-read:' + client_host, 60)
    invitation = get_invitation(db, token)
    project = db.get(Project, 1)
    team = db.get(Organization, invitation.team_id) if invitation.team_id else None
    areas = host_area_catalog() if invitation.area_id else {}
    return {
        'kind': invitation.kind,
        'project': project.name,
        'team': team.name if team else '',
        'team_id': invitation.team_id,
        'company_id': team.parent_id if team else None,
        'area_id': invitation.area_id,
        'area_name': areas[invitation.area_id]['full_name'] if invitation.area_id in areas else '',
        'expires_at': invitation.expires_at.isoformat() + 'Z',
    }


class WorkerLogin(BaseModel):
    token: str = Field(max_length=200)


@router.post('/public/worker-login')
def worker_login(payload: WorkerLogin, request: Request, response: Response, db: Session = Depends(get_db)):
    client_host = request.client.host if request.client else ''
    rate_limit('worker:' + client_host)
    invitation = get_invitation(db, payload.token, 'worker')
    person = db.get(Person, invitation.person_id)
    if not person:
        raise HTTPException(404, '人员档案不存在')
    account = db.scalar(select(Account).where(Account.person_id == person.id, Account.role == 'worker'))
    if not account:
        account = Account(username=f'worker-{person.id}', name=person.name, role='worker', person_id=person.id)
        db.add(account)
        db.flush()
    if not account.active:
        raise HTTPException(403, '本人账号已停用，请联系安全员核对')
    account.name = person.name
    session = create_session(db, account, response)
    attempt = db.scalar(
        select(Attempt)
        .join(Enrollment, Attempt.enrollment_id == Enrollment.id)
        .where(Enrollment.person_id == person.id, Enrollment.status == 'active', Attempt.status == 'active')
        .order_by(Attempt.started_at.desc())
    )
    return {**session, 'resume_attempt_id': attempt.id if attempt else None}
