import io
import json
import sqlite3
import uuid
import zipfile
from datetime import timedelta
from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select, func, case
from sqlalchemy.orm import Session
from .api_files import save_asset
from .config import DATA, FILES, TEMP, DATABASE_URL
from .db import get_db, now, engine
from .domain import person_dict, iso, person_context, current_enrollment
from .models import Account, Archive, Asset, Attempt, Audit, Certificate, Enrollment, LegacyExam, Person, Project, TrainingEvent
from .reports import roster_xlsx, person_snapshot, person_pdf, attempt_pdf, event_docx
from .schemas import ProjectInput
from .security import (
    current_user,
    non_worker,
    admin,
    manager,
    require_person,
    require_enrollment,
    require_event,
    visible_enrollments,
    host_area_catalog,
    get_allowed_area_ids,
    get_managed_area_id,
    is_edu_editor,
    apply_area_filter,
    resolve_write_area_id,
    audit,
    encrypt,
)

router = APIRouter(prefix='/api/edu', tags=['edu'])


@router.get('/areas')
def list_edu_areas(user: Account = Depends(non_worker), db: Session = Depends(get_db)):
    catalog = host_area_catalog()
    allowed = get_allowed_area_ids(user)
    managed_id = get_managed_area_id(user)
    is_unrestricted = allowed is None
    if is_unrestricted:
        visible_rows = [info for info in catalog.values() if info['is_active']]
    else:
        visible_rows = [catalog[aid] for aid in allowed if aid in catalog and catalog[aid]['is_active']]
    visible_rows.sort(key=lambda r: (r['parent_id'] is not None, r['full_name']))

    unassigned_counts = None
    if user.role == 'admin':
        people_rows = db.execute(
            select(Enrollment.area_id, func.count(Enrollment.id))
            .where(Enrollment.status == 'active')
            .group_by(Enrollment.area_id)
        ).all()
        event_rows = db.execute(
            select(TrainingEvent.area_id, func.count(TrainingEvent.id)).group_by(TrainingEvent.area_id)
        ).all()
        archive_rows = db.execute(
            select(Archive.area_id, func.count(Archive.id)).group_by(Archive.area_id)
        ).all()
        people_by_area = {aid: cnt for aid, cnt in people_rows}
        event_by_area = {aid: cnt for aid, cnt in event_rows}
        archive_by_area = {aid: cnt for aid, cnt in archive_rows}
        for row in visible_rows:
            row['people_count'] = people_by_area.get(row['id'], 0)
            row['event_count'] = event_by_area.get(row['id'], 0)
            row['archive_count'] = archive_by_area.get(row['id'], 0)
        unassigned_enrollments = db.scalar(
            select(func.count(Enrollment.id)).where(Enrollment.area_id.is_(None))
        ) or 0
        unassigned_counts = {
            'enrollments': unassigned_enrollments,
            'events': event_by_area.get(None, 0),
            'archives': archive_by_area.get(None, 0),
        }

    return {
        'items': visible_rows,
        'managed_area_id': managed_id,
        'managed_area_name': catalog[managed_id]['full_name'] if managed_id in catalog else '',
        'is_unrestricted': is_unrestricted,
        'can_edit': is_edu_editor(user),
        'unassigned_counts': unassigned_counts,
    }


class AssignUnassignedInput(BaseModel):
    area_id: int


@router.post('/areas/assign-unassigned')
def assign_unassigned_area(payload: AssignUnassignedInput, user: Account = Depends(admin), db: Session = Depends(get_db)):
    from .models import Invitation
    from sqlalchemy import update

    target_area_id = resolve_write_area_id(user, payload.area_id)
    if target_area_id is None:
        raise HTTPException(422, '请选择目标区域')

    updated_enrollments = db.execute(
        update(Enrollment).where(Enrollment.area_id.is_(None)).values(area_id=target_area_id)
    ).rowcount
    updated_events = db.execute(
        update(TrainingEvent).where(TrainingEvent.area_id.is_(None)).values(area_id=target_area_id)
    ).rowcount
    updated_archives = db.execute(
        update(Archive).where(Archive.area_id.is_(None)).values(area_id=target_area_id)
    ).rowcount
    updated_invitations = db.execute(
        update(Invitation).where(Invitation.area_id.is_(None)).values(area_id=target_area_id)
    ).rowcount
    updated_assets = db.execute(
        update(Asset)
        .where(Asset.area_id.is_(None), Asset.kind.notin_(['video', 'backup']))
        .values(area_id=target_area_id)
    ).rowcount

    catalog = host_area_catalog()
    area_name = catalog[target_area_id]['full_name'] if target_area_id in catalog else str(target_area_id)
    audit(db, user, 'area.assign_unassigned', f'area:{target_area_id}', f'将历史未分配区域数据归属至：{area_name}')
    db.commit()
    return {
        'area_id': target_area_id,
        'area_name': area_name,
        'enrollments': updated_enrollments,
        'events': updated_events,
        'archives': updated_archives,
        'invitations': updated_invitations,
        'assets': updated_assets,
    }


@router.get('/project')
def project(user: Account = Depends(current_user), db: Session = Depends(get_db)):
    p = db.get(Project, 1)
    return {k: getattr(p, k) for k in ('id', 'name', 'company', 'address', 'safety_contact', 'passing_score', 'exam_minutes', 'question_count')}


@router.put('/project')
def update_project(payload: ProjectInput, user: Account = Depends(admin), db: Session = Depends(get_db)):
    row = db.get(Project, 1)
    for k, v in payload.model_dump().items():
        setattr(row, k, v)
    audit(db, user, 'project.update', 'project:1', '更新项目资料及后续考试规则，既有试卷保持原规则')
    db.commit()
    return {'ok': True}


@router.get('/dashboard')
def dashboard(area_id: int | None = None, user: Account = Depends(current_user), db: Session = Depends(get_db)):
    entries = db.scalars(
        visible_enrollments(db, user, area_id).order_by(
            case((Enrollment.status == 'active', 0), else_=1),
            Enrollment.entered_at.desc(),
            Enrollment.id.desc(),
        )
    ).all()
    latest = {}
    for e in entries:
        latest.setdefault(e.person_id, e)
    context = person_context(db, latest.values())
    persons = {p.id: p for p in db.scalars(select(Person).where(Person.id.in_(latest.keys())))} if latest else {}
    people = [person_dict(db, persons[identifier], e, context=context) for identifier, e in latest.items()]
    active = [p for p in people if p['status'] == 'active']
    today = (now() + timedelta(hours=8)).date()
    pending = sum(p['review_status'] == 'pending' for p in active)
    awaiting_training = sum(not all(s['educated'] for s in p['progress']) for p in active)
    awaiting_exam = sum(p['passed_levels'] < 3 for p in active)
    awaiting_signature = sum(any(level['passed'] and not level['signed'] for level in p['progress']) for p in active)
    complete = sum(p['complete'] for p in active)
    certs = db.scalars(select(Certificate).where(Certificate.person_id.in_(latest.keys()), Certificate.expires_on != '')).all() if latest else []
    expiring = [c for c in certs if c.expires_on <= (today + timedelta(days=30)).isoformat()]
    companies = {}
    for p in active:
        row = companies.setdefault(p['company'], {'name': p['company'], 'count': 0, 'complete': 0})
        row['count'] += 1
        row['complete'] += int(p['complete'])
    trend = []
    for offset in range(13, -1, -1):
        d = today - timedelta(days=offset)
        count = sum((e.entered_at + timedelta(hours=8)).date() == d for e in entries)
        trend.append({'date': d.isoformat(), 'count': count})
    counts = [
        {
            'level': level,
            'educated': sum(p['progress'][level - 1]['educated'] for p in active),
            'passed': sum(p['progress'][level - 1]['passed'] for p in active),
            'confirmed': sum(p['progress'][level - 1]['confirmed'] for p in active),
        }
        for level in (1, 2, 3)
    ]
    for count in counts:
        count['completed'] = sum(p['progress'][count['level'] - 1]['completed'] for p in active)
    allowed = get_allowed_area_ids(user)
    managed_id = get_managed_area_id(user)
    catalog = context['areas']
    if user.role == 'admin':
        logs = db.scalars(select(Audit).order_by(Audit.id.desc()).limit(8)).all()
    elif is_edu_editor(user):
        logs = db.scalars(select(Audit).where(Audit.actor_id == user.id).order_by(Audit.id.desc()).limit(8)).all()
    else:
        logs = []
    if allowed is None and not (area_id and area_id != 0):
        legacy_count = db.scalar(select(func.count()).select_from(LegacyExam))
    elif latest:
        legacy_count = db.scalar(select(func.count()).select_from(LegacyExam).where(LegacyExam.person_id.in_(latest.keys())))
    else:
        legacy_count = 0
    return {
        'active': len(active),
        'total': len(people),
        'today_added': sum((e.entered_at + timedelta(hours=8)).date() == today for e in entries),
        'pending': pending,
        'awaiting_training': awaiting_training,
        'awaiting_exam': awaiting_exam,
        'awaiting_signature': awaiting_signature,
        'complete': complete,
        'expiring': len(expiring),
        'trend': trend,
        'levels': counts,
        'companies': sorted(companies.values(), key=lambda c: -c['count']),
        'recent_people': people[:5],
        'logs': [{'id': r.id, 'message': r.message, 'action': r.action, 'created_at': iso(r.created_at)} for r in logs],
        'legacy_exams': legacy_count,
        'area_scope': {
            'managed_area_id': managed_id,
            'managed_area_name': catalog[managed_id]['full_name'] if managed_id in catalog else '',
            'is_unrestricted': allowed is None,
            'can_edit': is_edu_editor(user),
            'selected_area_id': area_id,
        },
        'updated_at': iso(now()),
    }


@router.get('/audit')
def audit_log(user: Account = Depends(admin), db: Session = Depends(get_db)):
    return [
        {
            'id': r.id,
            'actor': db.get(Account, r.actor_id).name if r.actor_id and db.get(Account, r.actor_id) else '系统 / 迁移',
            'action': r.action,
            'entity': r.entity,
            'message': r.message,
            'created_at': iso(r.created_at),
        }
        for r in db.scalars(select(Audit).order_by(Audit.id.desc()).limit(200))
    ]


@router.get('/archives')
def archives(area_id: int | None = None, user: Account = Depends(non_worker), db: Session = Depends(get_db)):
    catalog = host_area_catalog()
    query = apply_area_filter(select(Archive), Archive.area_id, user, area_id).order_by(Archive.id.desc()).limit(100)
    return [
        {
            'id': r.id,
            'name': r.name,
            'asset_id': r.asset_id,
            'kind': r.kind,
            'area_id': r.area_id,
            'area_name': catalog[r.area_id]['full_name'] if r.area_id in catalog else '未分配区域',
            'created_at': iso(r.created_at),
        }
        for r in db.scalars(query)
    ]


class ExportInput(BaseModel):
    kind: str
    person_ids: list[int] = Field(default_factory=list, max_length=5000)
    attempt_id: str | None = None
    event_id: int | None = None
    area_id: int | None = None


@router.post('/exports')
def export(payload: ExportInput, user: Account = Depends(manager), db: Session = Depends(get_db)):
    selected = list(dict.fromkeys(payload.person_ids))
    stamp = (now() + timedelta(hours=8)).strftime('%Y%m%d-%H%M%S')
    export_area_id: int | None = None
    req_area_id = payload.area_id if (payload.area_id and payload.area_id > 0) else None
    if payload.kind == 'roster':
        if not selected:
            entries = db.scalars(visible_enrollments(db, user, payload.area_id).order_by(Enrollment.person_id)).all()
            selected = list(dict.fromkeys(e.person_id for e in entries))
        rows = [person_dict(db, require_person(db, user, identifier), private=True) for identifier in selected]
        row_areas = {r.get('area_id') for r in rows if r.get('area_id') is not None}
        fallback = next(iter(row_areas)) if len(row_areas) == 1 else None
        if get_allowed_area_ids(user) is not None or req_area_id is not None or fallback is not None:
            export_area_id = resolve_write_area_id(user, req_area_id, fallback_area_id=fallback)
        content = roster_xlsx(rows)
        mime, name, snapshot = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', f'员工花名册-{stamp}.xlsx', rows
    elif payload.kind in ('training', 'person-pdf', 'person-zip'):
        if not selected:
            raise HTTPException(422, '请选择至少一名人员')
        selected_areas = set()
        for identifier in selected:
            require_person(db, user, identifier)
            cur = current_enrollment(db, identifier)
            if cur and cur.area_id is not None:
                selected_areas.add(cur.area_id)
        fallback = next(iter(selected_areas)) if len(selected_areas) == 1 else None
        if get_allowed_area_ids(user) is not None or req_area_id is not None or fallback is not None:
            export_area_id = resolve_write_area_id(user, req_area_id, fallback_area_id=fallback)
        snapshots = [person_snapshot(db, identifier) for identifier in selected]
        snapshot = snapshots
        if payload.kind != 'person-zip':
            label = snapshots[0]['name'] if len(snapshots) == 1 else str(len(snapshots)) + '人'
            content, mime, name = person_pdf(snapshots, db), 'application/pdf', f'{label}-三级安全教育档案-{stamp}.pdf'
        else:
            buffer = io.BytesIO()
            with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as archive:
                for s in snapshots:
                    folder = s['code']
                    archive.writestr(folder + '/三级安全教育档案.pdf', person_pdf(s, db))
                    archive.writestr(folder + '/档案快照.json', json.dumps(s, ensure_ascii=False, indent=2))
                    for asset in db.scalars(select(Asset).where(Asset.person_id == s['id'])):
                        path = (FILES / asset.path).resolve()
                        if path.is_relative_to(FILES) and path.is_file():
                            archive.write(path, folder + '/附件/' + asset.id[:8] + '-' + Path(asset.name).name)
            content, mime, name = buffer.getvalue(), 'application/zip', f'人员教育档案包-{stamp}.zip'
    elif payload.kind == 'exam':
        row = db.get(Attempt, payload.attempt_id)
        if not row or row.status != 'submitted':
            raise HTTPException(422, '请选择已交卷的本系统考试')
        entry = require_enrollment(db, user, row.enrollment_id)
        export_area_id = entry.area_id
        content, mime, name = attempt_pdf(row), 'application/pdf', f'考核试卷-{row.id[:8]}.pdf'
        snapshot = {'id': row.id, 'questions': row.questions, 'answers': row.answers, 'score': row.score, 'person': row.person_snapshot}
    elif payload.kind == 'event':
        event = require_event(db, user, payload.event_id)
        export_area_id = event.area_id
        content, mime, name = event_docx(db, event), 'application/vnd.openxmlformats-officedocument.wordprocessingml.document', f'培训签到记录-{event.id}-{stamp}.docx'
        snapshot = {'event': event.id, 'title': event.title, 'content': event.content, 'status': event.status, 'proof_ids': event.proof_ids}
    else:
        raise HTTPException(422, '不支持的导出类型')
    asset = save_asset(db, content, name, mime, 'archive', user.id, area_id=export_area_id)
    record = Archive(name=name, kind=payload.kind, asset_id=asset.id, area_id=export_area_id, snapshot_encrypted=encrypt(json.dumps(snapshot, ensure_ascii=False)))
    db.add(record)
    audit(db, user, 'archive.create', f'asset:{asset.id}', '生成并保存资料快照')
    db.commit()
    return {'id': record.id, 'asset_id': asset.id, 'name': name, 'url': f'/api/edu/files/{asset.id}?download=true'}


@router.post('/backup')
def backup(user: Account = Depends(admin), db: Session = Depends(get_db)):
    if not DATABASE_URL.startswith('sqlite'):
        raise HTTPException(422, 'PostgreSQL 请使用 pg_dump 备份命令，附件目录和加密密钥需同时备份')
    audit(db, user, 'backup', 'system', '创建数据库、附件及加密密钥的完整备份')
    db.commit()
    destination = TEMP / f'backup-{uuid.uuid4()}.db'
    raw = engine.raw_connection()
    try:
        out = sqlite3.connect(destination)
        try:
            raw.driver_connection.backup(out)
            out.execute("DELETE FROM assets WHERE kind='backup'")
            out.execute('DELETE FROM auth_sessions')
            out.commit()
        finally:
            out.close()
    finally:
        raw.close()
    buffer = io.BytesIO()
    try:
        with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as archive:
            archive.write(destination, 'edu.db')
            archive.write(DATA / 'encryption.key', 'encryption.key')
            archive.writestr(
                'backup-info.json',
                json.dumps(
                    {
                        'format': 1,
                        'created_at': iso(now()),
                        'database': 'sqlite',
                        'restore': '停止服务后恢复到 data/edu/，同时恢复 encryption.key 和 files/。',
                    },
                    ensure_ascii=False,
                ),
            )
            for asset in db.scalars(select(Asset).where(Asset.kind != 'backup')):
                path = (FILES / asset.path).resolve()
                if path.is_relative_to(FILES) and path.is_file():
                    archive.write(path, 'files/' + path.name)
        asset = save_asset(
            db,
            buffer.getvalue(),
            '筑安三级教育完整备份-' + (now() + timedelta(hours=8)).strftime('%Y%m%d-%H%M%S') + '.zip',
            'application/zip',
            'backup',
            user.id,
        )
        db.commit()
        return {'url': f'/api/edu/files/{asset.id}?download=true', 'name': asset.name}
    finally:
        destination.unlink(missing_ok=True)


@router.get('/migration-report')
def migration_report(user: Account = Depends(admin)):
    report = DATA / 'migration-report.json'
    return json.loads(report.read_text(encoding='utf-8')) if report.exists() else None
