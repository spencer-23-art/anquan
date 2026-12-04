import io
import json
import uuid
from datetime import datetime, timedelta
import openpyxl
from fastapi import APIRouter, Depends, HTTPException, Request, UploadFile, File
from pydantic import BaseModel, Field
from sqlalchemy import select, or_, case, delete, update
from sqlalchemy.orm import Session
from .api_auth import get_invitation
from .config import FILES
from .db import get_db, now
from .domain import (
    person_dict,
    new_person,
    transfer_person_to_area,
    migrate_enrollment_progress,
    sync_person_assets_area,
    validate_asset,
    validate_organizations,
    valid_id,
    iso,
    person_context,
    current_enrollment,
)
from .models import (
    Account,
    Archive,
    Asset,
    Attempt,
    Attendance,
    Audit,
    AuthSession,
    Certificate,
    Course,
    Education,
    Enrollment,
    Invitation,
    Job,
    LegacyExam,
    LegacyRecord,
    Organization,
    Person,
    Signature,
    Study,
    VideoEnd,
)
from .schemas import PersonInput
from .security import (
    current_user,
    non_worker,
    manager,
    admin,
    require_person,
    require_enrollment,
    visible_enrollments,
    get_allowed_area_ids,
    host_area_catalog,
    resolve_write_area_id,
    audit,
    encrypt,
    decrypt,
    identity_hash,
    rate_limit,
)

router = APIRouter(prefix='/api/edu', tags=['edu'])


@router.get('/people-options')
def people_options(
    active_only: bool = False,
    area_id: int | None = None,
    user: Account = Depends(non_worker),
    db: Session = Depends(get_db),
):
    entries = db.scalars(
        visible_enrollments(db, user, area_id).order_by(
            case((Enrollment.status == 'active', 0), else_=1),
            Enrollment.entered_at.desc(),
            Enrollment.id.desc(),
        )
    ).all()
    latest = {}
    for entry in entries:
        latest.setdefault(entry.person_id, entry)
    people = {p.id: p for p in db.scalars(select(Person).where(Person.id.in_(latest.keys())))} if latest else {}
    orgs = {o.id: o.name for o in db.scalars(select(Organization))}
    areas = host_area_catalog()
    return {
        'items': [
            {
                'id': p.id,
                'name': p.name,
                'review_status': p.review_status,
                'enrollment_id': entry.id,
                'job': entry.job,
                'company': orgs.get(entry.company_id, '未分配单位'),
                'team': orgs.get(entry.team_id, '未分配班组'),
                'area_id': entry.area_id,
                'area_name': areas[entry.area_id]['full_name'] if entry.area_id in areas else '未分配区域',
                'status': entry.status,
            }
            for identifier, entry in latest.items()
            if (not active_only or entry.status == 'active') and (p := people.get(identifier))
        ]
    }


@router.get('/organizations')
def organizations(user: Account = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(Organization).order_by(Organization.kind, Organization.id)).all()
    if user.role == 'foreman':
        team = db.get(Organization, user.team_id) if user.team_id else None
        rows = [r for r in rows if team and r.id in (team.id, team.parent_id)]
    return [{'id': r.id, 'name': r.name, 'kind': r.kind, 'parent_id': r.parent_id} for r in rows]


class OrganizationInput(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    kind: str
    parent_id: int | None = None


@router.post('/organizations')
def add_organization(payload: OrganizationInput, user: Account = Depends(admin), db: Session = Depends(get_db)):
    if payload.kind not in ('company', 'team'):
        raise HTTPException(422, '无效的组织类型')
    if payload.parent_id:
        parent = db.get(Organization, payload.parent_id)
        if not parent or parent.kind != 'company' or payload.kind != 'team':
            raise HTTPException(422, '班组的上级应为所属单位')
    existing = db.scalar(select(Organization).where(Organization.name == payload.name.strip(), Organization.kind == payload.kind))
    if existing:
        raise HTTPException(409, '此单位或班组已存在')
    row = Organization(name=payload.name.strip(), kind=payload.kind, parent_id=payload.parent_id)
    db.add(row)
    audit(db, user, 'organization.create', 'organizations', '新增单位或班组')
    db.commit()
    return {'id': row.id}


def _filtered_people_items(
    db: Session,
    user: Account,
    q: str = '',
    status: str = '',
    company_id: int = 0,
    team_id: int = 0,
    stage: str = '',
    area_id: int | None = None,
):
    enrollments = db.scalars(
        visible_enrollments(db, user, area_id).order_by(
            case((Enrollment.status == 'active', 0), else_=1),
            Enrollment.entered_at.desc(),
            Enrollment.id.desc(),
        )
    ).all()
    latest = {}
    for entry in enrollments:
        latest.setdefault(entry.person_id, entry)
    people = db.scalars(select(Person).where(Person.id.in_(latest.keys())).order_by(Person.id.desc())).all() if latest else []
    context = person_context(db, latest.values())
    items = []
    expiring_ids = (
        set(
            db.scalars(
                select(Certificate.person_id).where(
                    Certificate.expires_on != '',
                    Certificate.expires_on <= (now() + timedelta(hours=8, days=30)).date().isoformat(),
                )
            )
        )
        if stage == 'expiring'
        else set()
    )
    special_ids = (
        set(db.scalars(select(Certificate.person_id).join(Asset, Certificate.asset_id == Asset.id).where(Asset.kind == 'certificate')))
        if stage == 'special'
        else set()
    )
    for p in people:
        e = latest[p.id]
        if status and e.status != status:
            continue
        if company_id and e.company_id != company_id:
            continue
        if team_id and e.team_id != team_id:
            continue
        if q and q.casefold() not in (p.name + p.id_suffix + e.job + f'ZA-{p.id:05d}').casefold():
            continue
        item = person_dict(db, p, e, context=context)
        if stage == 'passed' and item['passed_levels'] != 3:
            continue
        if stage == 'expiring' and p.id not in expiring_ids:
            continue
        if stage == 'special' and p.id not in special_ids:
            continue
        if stage == 'pending' and p.review_status != 'pending':
            continue
        if stage == 'training' and all(r['educated'] for r in item['progress']):
            continue
        if stage == 'exam' and item['passed_levels'] == 3:
            continue
        if stage == 'signature' and not any(level['passed'] and not level['signed'] for level in item['progress']):
            continue
        if stage == 'complete' and not item['complete']:
            continue
        items.append(item)
    return items, people


@router.get('/people-ids')
def people_ids(
    q: str = '',
    status: str = '',
    company_id: int = 0,
    team_id: int = 0,
    stage: str = '',
    area_id: int | None = None,
    user: Account = Depends(current_user),
    db: Session = Depends(get_db),
):
    items, _ = _filtered_people_items(db, user, q=q, status=status, company_id=company_id, team_id=team_id, stage=stage, area_id=area_id)
    ids = [item['id'] for item in items]
    return {'ids': ids, 'total': len(ids)}


@router.get('/people')
def list_people(
    q: str = '',
    status: str = '',
    company_id: int = 0,
    team_id: int = 0,
    stage: str = '',
    area_id: int | None = None,
    page: int = 1,
    limit: int = 20,
    user: Account = Depends(current_user),
    db: Session = Depends(get_db),
):
    if page < 1 or limit < 1 or limit > 100:
        raise HTTPException(422, '分页参数无效')
    items, people = _filtered_people_items(db, user, q=q, status=status, company_id=company_id, team_id=team_id, stage=stage, area_id=area_id)
    page_items = items[(page - 1) * limit:page * limit]
    people_by_id = {person.id: person for person in people}
    for item in page_items:
        item['id_card'] = decrypt(people_by_id[item['id']].id_encrypted)
    return {'items': page_items, 'total': len(items), 'page': page, 'limit': limit}


class CertificateInput(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    number: str = Field(default='', max_length=100)
    expires_on: str = ''
    asset_id: str | None = None


class PersonSaveInput(PersonInput):
    certificates: list[CertificateInput] = Field(default_factory=list, max_length=20)


def attach_certificates(db, person_id, certificates, user, area_id=None):
    used = set()
    for item in certificates:
        if item.expires_on:
            try:
                datetime.strptime(item.expires_on, '%Y-%m-%d')
            except ValueError:
                raise HTTPException(422, '请输入有效的证件到期日期')
        if item.asset_id:
            if item.asset_id in used:
                raise HTTPException(422, '同一附件不能重复添加')
            used.add(item.asset_id)
            asset = validate_asset(db, item.asset_id, user, person_id)
            if asset.kind != 'certificate':
                raise HTTPException(422, '请上传资质证件附件')
            asset.person_id = person_id
            asset.area_id = area_id
        db.add(Certificate(person_id=person_id, **item.model_dump()))


@router.post('/people')
def create_person(payload: PersonSaveInput, user: Account = Depends(manager), db: Session = Depends(get_db)):
    if user.role == 'foreman':
        if not user.team_id:
            raise HTTPException(403, '账号未绑定班组')
        team = db.get(Organization, user.team_id)
        payload.team_id, payload.company_id = team.id, team.parent_id
    target_area_id = resolve_write_area_id(user, payload.area_id)
    person, entry = new_person(db, payload, user, area_id_override=target_area_id)
    attach_certificates(db, person.id, payload.certificates, user, area_id=target_area_id)
    audit(db, user, 'person.create', f'person:{person.id}', '建立人员档案及本次进场记录')
    db.commit()
    return person_dict(db, person, entry, True)


@router.get('/people/{person_id}')
def get_person(person_id: int, user: Account = Depends(current_user), db: Session = Depends(get_db)):
    person = require_person(db, user, person_id)
    result = person_dict(db, person, private=True)
    areas = host_area_catalog()
    result['enrollments'] = [
        {
            'id': e.id,
            'status': e.status,
            'job': e.job,
            'area_id': e.area_id,
            'area_name': areas[e.area_id]['full_name'] if e.area_id in areas else '',
            'entered_at': iso(e.entered_at),
            'exited_at': iso(e.exited_at),
            'source': e.source,
        }
        for e in db.scalars(
            select(Enrollment)
            .where(Enrollment.person_id == person.id)
            .order_by(Enrollment.entered_at.asc(), Enrollment.id.asc())
        )
    ]
    files = db.scalars(select(Asset).where(Asset.person_id == person.id)).all()
    file_mimes = {a.id: a.mime for a in files}
    medical_asset = next((a for a in files if a.id == person.medical_asset_id), None)
    if medical_asset is None and person.medical_asset_id:
        medical_asset = db.get(Asset, person.medical_asset_id)
    result['medical_report'] = (
        {'id': medical_asset.id, 'name': medical_asset.name, 'mime': medical_asset.mime, 'size': medical_asset.size}
        if medical_asset
        else None
    )
    result['certificates'] = [
        {
            'id': c.id,
            'name': c.name,
            'number': c.number,
            'expires_on': c.expires_on,
            'asset_id': c.asset_id,
            'asset_mime': file_mimes.get(c.asset_id, '') if c.asset_id else '',
        }
        for c in db.scalars(select(Certificate).where(Certificate.person_id == person.id))
    ]
    enrollment_ids = [e['id'] for e in result['enrollments']]
    result['education_history'] = (
        [
            {
                'id': e.id,
                'enrollment_id': e.enrollment_id,
                'title': e.title,
                'level': e.level,
                'minutes': e.minutes,
                'method': e.method,
                'completed_at': iso(e.completed_at),
            }
            for e in db.scalars(select(Education).where(Education.enrollment_id.in_(enrollment_ids)).order_by(Education.id.desc()))
        ]
        if enrollment_ids
        else []
    )
    result['exams'] = (
        [
            {
                'id': a.id,
                'enrollment_id': a.enrollment_id,
                'level': a.level,
                'score': a.score,
                'passed': a.passed,
                'status': a.status,
                'submitted_at': iso(a.submitted_at),
            }
            for a in db.scalars(
                select(Attempt).where(Attempt.enrollment_id.in_(enrollment_ids)).order_by(Attempt.started_at.desc(), Attempt.id.desc())
            )
        ]
        if enrollment_ids
        else []
    )
    result['legacy_exams'] = [
        {'id': a.id, 'level': a.level, 'score': a.score, 'occurred_at': a.occurred_at, 'company': a.company, 'legacy': True}
        for a in db.scalars(select(LegacyExam).where(LegacyExam.person_id == person.id))
    ]
    result['files'] = [{'id': a.id, 'name': a.name, 'kind': a.kind, 'mime': a.mime, 'size': a.size} for a in files]
    return result


@router.put('/people/{person_id}')
def update_person(person_id: int, payload: PersonSaveInput, user: Account = Depends(manager), db: Session = Depends(get_db)):
    person = require_person(db, user, person_id)
    if not valid_id(payload.id_card):
        raise HTTPException(422, '身份证校验未通过')
    if db.scalar(select(Person).where(Person.id_hash == identity_hash(payload.id_card), Person.id != person.id)):
        raise HTTPException(409, '此身份证已对应其他档案')
    if user.role == 'foreman' and payload.id_card.upper() != decrypt(person.id_encrypted):
        raise HTTPException(403, '身份信息变更需由安全员核对')
    validate_organizations(db, payload.company_id, payload.team_id)
    current = current_enrollment(db, person.id)
    target_area_id = current.area_id if current else None
    if current and current.status == 'active' and ('area_id' in payload.model_fields_set or payload.area_id is not None):
        target_area_id = resolve_write_area_id(user, payload.area_id, fallback_area_id=current.area_id)
    for name in ('name', 'nation', 'education', 'region', 'remark', 'emergency_contact'):
        setattr(person, name, getattr(payload, name))
    person.id_encrypted = encrypt(payload.id_card.upper())
    person.id_hash = identity_hash(payload.id_card)
    person.id_suffix = payload.id_card[-6:].upper()
    person.birth_date = f'{payload.id_card[6:10]}-{payload.id_card[10:12]}-{payload.id_card[12:14]}'
    person.gender = '男' if int(payload.id_card[16]) % 2 else '女'
    for name in ('phone', 'address', 'emergency_phone'):
        setattr(person, name + '_encrypted', encrypt(getattr(payload, name)))
    expected_kinds = {'photo_id': 'photo', 'id_asset_id': 'idcard', 'medical_asset_id': 'medical_report'}
    for field, expected_kind in expected_kinds.items():
        identifier = getattr(payload, field)
        if identifier and identifier != getattr(person, field):
            asset = validate_asset(db, identifier, user, person.id)
            if asset.kind != expected_kind:
                raise HTTPException(422, '附件用途不匹配')
            asset.person_id = person.id
            asset.area_id = target_area_id
            setattr(person, field, identifier)
    if current and current.status == 'active' and (current.company_id, current.team_id, current.job, current.area_id) != (
        payload.company_id,
        payload.team_id,
        payload.job,
        target_area_id,
    ):
        if user.role == 'foreman':
            raise HTTPException(403, '调动人员需由安全员办理')
        if target_area_id != current.area_id:
            transfer_person_to_area(
                db,
                person,
                target_area_id,
                user,
                company_id=payload.company_id,
                team_id=payload.team_id,
                job=payload.job,
                source='transfer',
            )
        else:
            current.company_id = payload.company_id
            current.team_id = payload.team_id
            current.job = payload.job
    person.updated_at = now()
    person.review_status = 'approved'
    attach_certificates(db, person.id, payload.certificates, user, area_id=target_area_id)
    audit(db, user, 'person.update', f'person:{person.id}', '更新人员档案；保留已有教育及考试记录')
    db.commit()
    return person_dict(db, person, private=True)


class BatchDeletePeopleInput(BaseModel):
    person_ids: list[int] = Field(min_length=1, max_length=2000)


@router.post('/people/batch-delete')
def batch_delete_people(payload: BatchDeletePeopleInput, user: Account = Depends(manager), db: Session = Depends(get_db)):
    ids = list(dict.fromkeys(payload.person_ids))
    if not ids:
        raise HTTPException(422, '请先选择要删除的人员')
    people = [require_person(db, user, pid) for pid in ids]
    names = [p.name for p in people]

    enrollment_ids = db.scalars(select(Enrollment.id).where(Enrollment.person_id.in_(ids))).all()
    study_ids = db.scalars(select(Study.id).where(Study.enrollment_id.in_(enrollment_ids))).all() if enrollment_ids else []

    candidate_asset_ids: set[str] = set()
    for p in people:
        if p.photo_id:
            candidate_asset_ids.add(p.photo_id)
        if p.id_asset_id:
            candidate_asset_ids.add(p.id_asset_id)
        if p.medical_asset_id:
            candidate_asset_ids.add(p.medical_asset_id)
    for aid in db.scalars(select(Certificate.asset_id).where(Certificate.person_id.in_(ids), Certificate.asset_id.is_not(None))):
        candidate_asset_ids.add(aid)
    if enrollment_ids:
        for aid in db.scalars(select(Signature.asset_id).where(Signature.enrollment_id.in_(enrollment_ids))):
            candidate_asset_ids.add(aid)
    for aid in db.scalars(select(Asset.id).where(Asset.person_id.in_(ids))):
        candidate_asset_ids.add(aid)

    if study_ids:
        db.execute(delete(VideoEnd).where(VideoEnd.study_id.in_(study_ids)))
    if enrollment_ids:
        db.execute(delete(Study).where(Study.enrollment_id.in_(enrollment_ids)))
        db.execute(delete(Attendance).where(Attendance.enrollment_id.in_(enrollment_ids)))
        db.execute(delete(Education).where(Education.enrollment_id.in_(enrollment_ids)))
        db.execute(delete(Attempt).where(Attempt.enrollment_id.in_(enrollment_ids)))
        db.execute(delete(Signature).where(Signature.enrollment_id.in_(enrollment_ids)))
        db.execute(delete(LegacyRecord).where(or_(LegacyRecord.person_id.in_(ids), LegacyRecord.enrollment_id.in_(enrollment_ids))))
    else:
        db.execute(delete(LegacyRecord).where(LegacyRecord.person_id.in_(ids)))

    db.execute(delete(LegacyExam).where(LegacyExam.person_id.in_(ids)))
    db.execute(delete(Certificate).where(Certificate.person_id.in_(ids)))
    db.execute(delete(Invitation).where(Invitation.person_id.in_(ids)))
    db.execute(delete(Enrollment).where(Enrollment.person_id.in_(ids)))

    linked_accounts = db.scalars(select(Account).where(Account.person_id.in_(ids))).all()
    worker_account_ids = [acc.id for acc in linked_accounts if acc.role == 'worker' and acc.id != user.id]
    keep_account_ids = [acc.id for acc in linked_accounts if acc.id not in worker_account_ids]
    if keep_account_ids:
        db.execute(update(Account).where(Account.id.in_(keep_account_ids)).values(person_id=None))
    if worker_account_ids:
        db.execute(delete(AuthSession).where(AuthSession.account_id.in_(worker_account_ids)))
        db.execute(delete(Job).where(Job.owner_id.in_(worker_account_ids)))
        db.execute(update(Audit).where(Audit.actor_id.in_(worker_account_ids)).values(actor_id=None))
        db.execute(update(Asset).where(Asset.owner_id.in_(worker_account_ids)).values(owner_id=None))
        db.execute(update(Signature).where(Signature.confirmed_by.in_(worker_account_ids)).values(confirmed_by=None))
        db.execute(delete(Signature).where(Signature.signer_id.in_(worker_account_ids)))
        db.execute(delete(Account).where(Account.id.in_(worker_account_ids)))

    db.execute(update(Asset).where(Asset.person_id.in_(ids)).values(person_id=None))
    db.flush()
    db.execute(delete(Person).where(Person.id.in_(ids)))
    db.flush()

    files_to_unlink = []
    if candidate_asset_ids:
        used_ids: set[str] = set()
        used_ids.update(db.scalars(select(Course.video_id).where(Course.video_id.in_(candidate_asset_ids))))
        used_ids.update(db.scalars(select(Archive.asset_id).where(Archive.asset_id.in_(candidate_asset_ids))))
        used_ids.update(db.scalars(select(Certificate.asset_id).where(Certificate.asset_id.in_(candidate_asset_ids))))
        used_ids.update(db.scalars(select(Signature.asset_id).where(Signature.asset_id.in_(candidate_asset_ids))))
        used_ids.update(db.scalars(select(Person.photo_id).where(Person.photo_id.in_(candidate_asset_ids))))
        used_ids.update(db.scalars(select(Person.id_asset_id).where(Person.id_asset_id.in_(candidate_asset_ids))))
        used_ids.update(db.scalars(select(Person.medical_asset_id).where(Person.medical_asset_id.in_(candidate_asset_ids))))
        removable_ids = candidate_asset_ids - used_ids
        if removable_ids:
            for asset in db.scalars(select(Asset).where(Asset.id.in_(removable_ids))).all():
                files_to_unlink.append(asset.path)
                db.delete(asset)

    preview_names = '、'.join(names[:5]) + (f' 等 {len(names)} 人' if len(names) > 5 else '')
    audit(db, user, 'person.delete', f'people:{len(ids)}', f'批量删除人员（{len(ids)}人）：{preview_names}')
    db.commit()

    for rel_path in files_to_unlink:
        target = (FILES / rel_path).resolve()
        if target.is_relative_to(FILES):
            target.unlink(missing_ok=True)

    return {'deleted': len(ids), 'ids': ids}


class ReviewInput(BaseModel):
    status: str


@router.post('/people/{person_id}/review')
def review_person(person_id: int, payload: ReviewInput, user: Account = Depends(manager), db: Session = Depends(get_db)):
    person = require_person(db, user, person_id)
    if payload.status not in ('approved', 'pending', 'rejected'):
        raise HTTPException(422, '审核状态无效')
    person.review_status = payload.status
    audit(db, user, 'person.review', f'person:{person.id}', '变更人员审核状态')
    db.commit()
    return {'ok': True}


@router.post('/enrollments/{enrollment_id}/exit')
def exit_person(enrollment_id: int, user: Account = Depends(manager), db: Session = Depends(get_db)):
    entry = require_enrollment(db, user, enrollment_id)
    entry.status, entry.exited_at = 'exited', now()
    audit(db, user, 'person.exit', f'enrollment:{entry.id}', '办理退场，保留教育及考试记录')
    db.commit()
    return {'ok': True}


class EnrollmentInput(BaseModel):
    company_id: int | None = None
    team_id: int | None = None
    area_id: int | None = None
    job: str = Field(min_length=1, max_length=80)


@router.post('/people/{person_id}/enroll')
def reenter(person_id: int, payload: EnrollmentInput, user: Account = Depends(manager), db: Session = Depends(get_db)):
    person = require_person(db, user, person_id)
    if db.scalar(select(Enrollment).where(Enrollment.person_id == person_id, Enrollment.status == 'active')):
        raise HTTPException(409, '此人已有在场记录')
    validate_organizations(db, payload.company_id, payload.team_id)
    prev = current_enrollment(db, person_id)
    target_area_id = resolve_write_area_id(user, payload.area_id, fallback_area_id=prev.area_id if prev else None)
    transferred = bool(prev and prev.area_id != target_area_id)
    entry = Enrollment(
        person_id=person_id,
        **payload.model_dump(exclude={'area_id'}),
        area_id=target_area_id,
        source='transfer' if transferred else 'reentry',
    )
    db.add(entry)
    db.flush()
    if transferred and prev:
        migrate_enrollment_progress(db, prev.id, entry.id)
    sync_person_assets_area(db, person_id, target_area_id)
    person.review_status = 'approved'
    audit(db, user, 'person.reenter', f'person:{person_id}', '建立新的进场批次')
    db.commit()
    return {'id': entry.id}


@router.post('/people/{person_id}/certificates')
def add_certificate(person_id: int, payload: CertificateInput, user: Account = Depends(manager), db: Session = Depends(get_db)):
    require_person(db, user, person_id)
    cur = current_enrollment(db, person_id)
    attach_certificates(db, person_id, [payload], user, area_id=cur.area_id if cur else None)
    db.flush()
    row = db.scalar(select(Certificate).where(Certificate.person_id == person_id).order_by(Certificate.id.desc()))
    audit(db, user, 'certificate.create', f'person:{person_id}', '添加证件及有效期')
    db.commit()
    return {'id': row.id}


@router.delete('/people/{person_id}/certificates/{certificate_id}')
def delete_certificate(person_id: int, certificate_id: int, user: Account = Depends(manager), db: Session = Depends(get_db)):
    require_person(db, user, person_id)
    row = db.scalar(select(Certificate).where(Certificate.id == certificate_id, Certificate.person_id == person_id))
    if not row:
        raise HTTPException(404, '资质证书不存在')
    asset_id = row.asset_id
    cert_name = row.name
    db.delete(row)
    db.flush()
    if asset_id:
        still_used = db.scalar(select(Certificate.id).where(Certificate.asset_id == asset_id).limit(1))
        if not still_used:
            asset = db.get(Asset, asset_id)
            if asset and asset.kind == 'certificate' and asset.person_id == person_id:
                target = (FILES / asset.path).resolve()
                db.delete(asset)
                if target.is_relative_to(FILES):
                    target.unlink(missing_ok=True)
    audit(db, user, 'certificate.delete', f'person:{person_id}', f'删除资质证书：{cert_name}')
    db.commit()
    return {'deleted': True, 'id': certificate_id}


@router.post('/public/register/{token}')
def public_register(token: str, payload: PersonInput, request: Request, db: Session = Depends(get_db)):
    client_host = request.client.host if request.client else ''
    rate_limit('register:' + client_host, 10)
    invitation = get_invitation(db, token, 'register')
    if payload.photo_id or payload.id_asset_id:
        raise HTTPException(422, '自助登记请先提交基本资料，照片由安全员核对补充')
    payload.team_id = invitation.team_id
    team = db.get(Organization, invitation.team_id) if invitation.team_id else None
    payload.company_id = team.parent_id if team else None
    person, _ = new_person(db, payload, None, source='self-registration', area_id_override=invitation.area_id)
    audit(db, None, 'person.self_register', f'person:{person.id}', '工人自助登记完成')
    db.commit()
    return {'ok': True, 'message': '登记已完成，可直接进入学习考核'}


HEADERS = {
    '姓名': 'name',
    '身份证号': 'id_card',
    '身份证号码': 'id_card',
    '民族': 'nation',
    '手机号': 'phone',
    '联系电话': 'phone',
    '常住地址': 'address',
    '住址': 'address',
    '文化程度': 'education',
    '工种': 'job',
    '备注': 'remark',
}


@router.post('/people-import/preview')
async def import_preview(file: UploadFile = File(...), user: Account = Depends(manager), db: Session = Depends(get_db)):
    content = await file.read(8 * 1024 * 1024 + 1)
    if len(content) > 8 * 1024 * 1024:
        raise HTTPException(413, '导入文件不能超过 8MB')
    try:
        workbook = openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        sheet = workbook.active
        first = next(sheet.iter_rows(min_row=1, max_row=1, values_only=True))
        mapping = {i: HEADERS.get(str(v).strip(), str(v).strip()) for i, v in enumerate(first)}
        rows = []
        seen = set()
        for index, values in enumerate(sheet.iter_rows(min_row=2, values_only=True), start=2):
            if index > 5001:
                raise HTTPException(422, '单次最多导入 5000 行')
            if not any(v is not None for v in values):
                continue
            row = {
                mapping[i]: str(v).strip()
                for i, v in enumerate(values)
                if v is not None and i in mapping and mapping[i] in PersonInput.model_fields
            }
            error = ''
            value = row.get('id_card', '').upper()
            row['id_card'] = value
            if not valid_id(value):
                error = '身份证号无效（请在 Excel 中按文本存储完整号码）'
            elif not row.get('name') or len(row['name']) < 2:
                error = '姓名缺失'
            elif value in seen:
                error = '文件内身份证号重复'
            else:
                existing = db.scalar(select(Person).where(Person.id_hash == identity_hash(value)))
                allowed = get_allowed_area_ids(user)
                if existing and allowed is not None:
                    cur = current_enrollment(db, existing.id)
                    if cur and cur.area_id in allowed:
                        error = '人员已在本区域存在'
            seen.add(value)
            rows.append({'row': index, 'data': row, 'error': error})
        workbook.close()
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(422, '无法读取文件，请使用包含“姓名、身份证号”等表头的 .xlsx 文件')
    job = Job(
        id=str(uuid.uuid4()),
        owner_id=user.id,
        kind='people-import',
        status='preview',
        result_encrypted=encrypt(json.dumps(rows, ensure_ascii=False)),
    )
    db.add(job)
    db.commit()
    return {
        'id': job.id,
        'rows': [
            {
                'row': r['row'],
                'name': r['data'].get('name', ''),
                'id_masked': '**************' + r['data'].get('id_card', '')[-4:],
                'error': r['error'],
            }
            for r in rows
        ],
        'valid': sum(not r['error'] for r in rows),
        'total': len(rows),
    }


class ImportConfirm(BaseModel):
    job_id: str
    company_id: int | None = None
    team_id: int | None = None
    area_id: int | None = None


@router.post('/people-import/confirm')
def import_confirm(payload: ImportConfirm, user: Account = Depends(manager), db: Session = Depends(get_db)):
    job = db.get(Job, payload.job_id)
    if not job or job.owner_id != user.id or job.kind != 'people-import' or job.status != 'preview':
        raise HTTPException(409, '导入预览已失效或已处理')
    validate_organizations(db, payload.company_id, payload.team_id)
    target_area_id = resolve_write_area_id(user, payload.area_id)
    rows = json.loads(decrypt(job.result_encrypted))
    count = 0
    for r in rows:
        if r['error']:
            continue
        existing = db.scalar(select(Person).where(Person.id_hash == identity_hash(r['data']['id_card'])))
        if existing:
            cur = current_enrollment(db, existing.id)
            if cur is not None and cur.area_id == target_area_id:
                continue
        data = PersonInput(**r['data'], company_id=payload.company_id, team_id=payload.team_id, area_id=target_area_id)
        new_person(db, data, user, source='excel', area_id_override=target_area_id)
        count += 1
    job.status = 'complete'
    job.result_encrypted = encrypt(json.dumps({'imported': count}))
    audit(db, user, 'person.import', f'job:{job.id}', f'批量导入 {count} 人')
    db.commit()
    return {'imported': count, 'skipped': len(rows) - count}
