import re
from datetime import date, datetime, timezone, timedelta
from sqlalchemy import select, case, update, or_
from fastapi import HTTPException
from .models import Person, Enrollment, Organization, Education, Attempt, Signature, Asset, Certificate, LevelVideo, Study, Course, VideoEnd
from .security import encrypt, decrypt, identity_hash, host_area_catalog, get_allowed_area_ids, visible_enrollments, audit
from .db import now

LEVELS = {1: '公司级教育', 2: '项目级教育', 3: '班组级教育'}


def valid_id(value):
    value = str(value or '').strip().upper()
    if not re.fullmatch(r'[1-9]\d{16}[\dX]', value):
        return False
    try:
        born = datetime.strptime(value[6:14], '%Y%m%d').date()
        if born > date.today() or born.year < 1900:
            return False
    except ValueError:
        return False
    return (
        value[-1]
        == '10X98765432'[
            sum(int(value[i]) * w for i, w in enumerate((7, 9, 10, 5, 8, 4, 2, 1, 6, 3, 7, 9, 10, 5, 8, 4, 2))) % 11
        ]
    )


def iso(value):
    return value.isoformat() + 'Z' if isinstance(value, datetime) else value


def naive_utc(value):
    if value.tzinfo is None:
        return value - timedelta(hours=8)
    return value.astimezone(timezone.utc).replace(tzinfo=None)


def education_progress_many(db, enrollment_ids):
    ids = set(enrollment_ids)
    if not ids:
        return {}
    education, attempts, signatures = {}, {}, {}
    for row in db.scalars(select(Education).where(Education.enrollment_id.in_(ids))):
        education.setdefault(row.enrollment_id, []).append(row)
    for row in db.scalars(
        select(Attempt).where(Attempt.enrollment_id.in_(ids), Attempt.status == 'submitted').order_by(Attempt.submitted_at.desc())
    ):
        attempts.setdefault(row.enrollment_id, []).append(row)
    for row in db.scalars(select(Signature).where(Signature.enrollment_id.in_(ids))):
        signatures.setdefault(row.enrollment_id, []).append(row)
    levels = {r.level: r for r in db.scalars(select(LevelVideo))}
    completed = {}
    if levels:
        rows = db.execute(
            select(Study.enrollment_id, Course.level)
            .join(VideoEnd, VideoEnd.study_id == Study.id)
            .join(Course, Course.id == Study.course_id)
            .where(Study.enrollment_id.in_(ids), Study.revision == Course.revision)
        )
        for entry_id, level in rows:
            completed.setdefault(entry_id, set()).add(level)
    return {
        identifier: _education_progress(
            education.get(identifier, []),
            attempts.get(identifier, []),
            signatures.get(identifier, []),
            levels,
            completed.get(identifier, set()),
        )
        for identifier in ids
    }


def education_progress(db, enrollment_id):
    return education_progress_many(db, [enrollment_id])[enrollment_id]


def _education_progress(education, attempts, signatures, video_levels, completed_levels):
    video_mode = bool(video_levels)
    previous = True
    output = []
    for level, label in LEVELS.items():
        studies = [e for e in education if e.level == level]
        passing = next((a for a in attempts if a.level == level and a.passed), None)
        latest = next((a for a in attempts if a.level == level), None)
        signature = next((s for s in signatures if s.level == level), None)
        configured = video_levels.get(level)
        previously_trained = level in completed_levels or any(e.source_type == 'course' for e in studies) or bool(passing)
        video_completed = bool(configured and previously_trained)
        educated = video_completed if video_mode else bool(studies)
        complete = bool(passing and signature)
        output.append({
            'level': level,
            'label': label,
            'educated': educated,
            'video_course_id': configured.course_id if configured else None,
            'video_completed': video_completed,
            'video_required': video_mode,
            'minutes': sum(e.minutes for e in studies),
            'passed': bool(passing),
            'score': passing.score if passing else latest.score if latest else None,
            'signed': bool(signature),
            'confirmed': bool(signature and signature.confirmed_by),
            'unlocked': previous,
            'can_exam': previous and educated and not passing,
            'signature_id': signature.id if signature else None,
            'signature_asset': signature.asset_id if signature else None,
        })
        output[-1]['completed'] = complete
        previous = previous and complete
    return output


def person_context(db, enrollments):
    entries = list(enrollments)
    org_ids = {identifier for e in entries for identifier in (e.company_id, e.team_id) if identifier}
    person_ids = {e.person_id for e in entries if e.person_id}
    med_assets = (
        {
            a.id: a
            for a in db.scalars(
                select(Asset).where(Asset.person_id.in_(person_ids), Asset.kind == 'medical_report')
            )
        }
        if person_ids
        else {}
    )
    return {
        'progress': education_progress_many(db, [e.id for e in entries]),
        'organizations': {o.id: o for o in db.scalars(select(Organization).where(Organization.id.in_(org_ids)))},
        'areas': host_area_catalog(),
        'medical_assets': med_assets,
    }


def current_enrollment(db, person_id):
    return db.scalar(
        select(Enrollment)
        .where(Enrollment.person_id == person_id)
        .order_by(case((Enrollment.status == 'active', 0), else_=1), Enrollment.entered_at.desc(), Enrollment.id.desc())
    )


def person_dict(db, person, enrollment=None, private=False, context=None):
    enrollment = enrollment or current_enrollment(db, person.id)
    orgs = context['organizations'] if context is not None else None
    areas = context['areas'] if (context is not None and 'areas' in context) else host_area_catalog()
    company = (orgs.get(enrollment.company_id) if orgs is not None else db.get(Organization, enrollment.company_id)) if enrollment and enrollment.company_id else None
    team = (orgs.get(enrollment.team_id) if orgs is not None else db.get(Organization, enrollment.team_id)) if enrollment and enrollment.team_id else None
    area_id = enrollment.area_id if enrollment else None
    area_info = areas.get(area_id) if area_id else None
    progress = (context['progress'][enrollment.id] if context is not None else education_progress(db, enrollment.id)) if enrollment else []
    birth = person.birth_date
    age = None
    if birth:
        try:
            born = date.fromisoformat(birth)
            today = (now() + timedelta(hours=8)).date()
            age = today.year - born.year - ((today.month, today.day) < (born.month, born.day))
        except ValueError:
            pass
    med_asset = None
    if person.medical_asset_id:
        if context is not None and 'medical_assets' in context:
            med_asset = context['medical_assets'].get(person.medical_asset_id)
        if med_asset is None:
            med_asset = db.get(Asset, person.medical_asset_id)
    result = {
        'id': person.id,
        'code': f'ZA-{person.id:05d}',
        'name': person.name,
        'id_masked': '**************' + person.id_suffix[-4:],
        'nation': person.nation,
        'gender': person.gender,
        'age': age,
        'birth_date': birth,
        'education': person.education,
        'region': person.region,
        'remark': person.remark,
        'review_status': person.review_status,
        'photo_id': person.photo_id,
        'id_asset_id': person.id_asset_id,
        'medical_asset_id': person.medical_asset_id,
        'medical_asset_mime': med_asset.mime if med_asset else None,
        'medical_asset_name': med_asset.name if med_asset else None,
        'company': company.name if company else '未分配单位',
        'company_id': company.id if company else None,
        'team': team.name if team else '未分配班组',
        'team_id': team.id if team else None,
        'area_id': area_id,
        'area_name': area_info['full_name'] if area_info else '未分配区域',
        'job': enrollment.job if enrollment else '',
        'enrollment_id': enrollment.id if enrollment else None,
        'status': enrollment.status if enrollment else 'inactive',
        'entered_at': iso(enrollment.entered_at) if enrollment else None,
        'created_at': iso(person.created_at),
        'progress': progress,
        'complete': bool(progress) and all(p['completed'] for p in progress),
        'passed_levels': sum(p['passed'] for p in progress),
        'source': enrollment.source if enrollment else '',
    }
    phone = decrypt(person.phone_encrypted)
    result['phone'] = phone if private else phone[:3] + '****' + phone[-4:] if len(phone) >= 7 else phone
    if private:
        result.update(
            id_card=decrypt(person.id_encrypted),
            address=decrypt(person.address_encrypted),
            emergency_contact=person.emergency_contact,
            emergency_phone=decrypt(person.emergency_phone_encrypted),
        )
    return result


def validate_organizations(db, company_id, team_id):
    company = db.get(Organization, company_id) if company_id else None
    team = db.get(Organization, team_id) if team_id else None
    if company_id and (not company or company.kind != 'company'):
        raise HTTPException(422, '请选择有效的所属单位')
    if team_id and (not team or team.kind != 'team'):
        raise HTTPException(422, '请选择有效的班组')
    if team and team.parent_id and team.parent_id != company_id:
        raise HTTPException(422, '班组不属于所选单位')


def validate_asset(db, asset_id, user, person_id=None):
    if not asset_id:
        return None
    asset = db.get(Asset, asset_id)
    if not asset or (asset.owner_id != user.id and not (person_id is not None and asset.person_id == person_id)):
        raise HTTPException(403, '无法使用此附件，请重新上传')
    if asset.person_id is not None:
        from .security import require_person
        require_person(db, user, asset.person_id)
        if person_id is not None and asset.person_id != person_id:
            raise HTTPException(403, '已绑定的人员附件不能转移到另一名人员')
    return asset


def migrate_enrollment_progress(db, from_enrollment_id: int, to_enrollment_id: int) -> None:
    if not from_enrollment_id or from_enrollment_id == to_enrollment_id:
        return
    for model in (Education, Attempt, Signature, Study):
        db.execute(
            update(model)
            .where(model.enrollment_id == from_enrollment_id)
            .values(enrollment_id=to_enrollment_id)
        )


def sync_person_assets_area(db, person_id: int, area_id: int | None) -> None:
    sig_asset_ids = list(
        db.scalars(
            select(Signature.asset_id)
            .join(Enrollment, Signature.enrollment_id == Enrollment.id)
            .where(Enrollment.person_id == person_id, Signature.asset_id.isnot(None))
        )
    )
    cert_asset_ids = list(
        db.scalars(
            select(Certificate.asset_id)
            .where(Certificate.person_id == person_id, Certificate.asset_id.isnot(None))
        )
    )
    person = db.get(Person, person_id)
    person_asset_ids = [
        aid
        for aid in (
            getattr(person, 'photo_id', None),
            getattr(person, 'id_asset_id', None),
            getattr(person, 'medical_asset_id', None),
            *sig_asset_ids,
            *cert_asset_ids,
        )
        if aid
    ]
    condition = Asset.person_id == person_id
    if person_asset_ids:
        condition = or_(condition, Asset.id.in_(person_asset_ids))
    db.execute(update(Asset).where(condition).values(area_id=area_id))


def transfer_person_to_area(
    db,
    person: Person,
    target_area_id: int | None,
    user=None,
    *,
    company_id: int | None = None,
    team_id: int | None = None,
    job: str | None = None,
    source: str = 'transfer',
    keep_progress: bool = True,
) -> Enrollment:
    ts = now()
    prev = current_enrollment(db, person.id)
    active_entries = list(
        db.scalars(
            select(Enrollment)
            .where(Enrollment.person_id == person.id, Enrollment.status == 'active')
            .order_by(Enrollment.id.asc())
        )
    )
    for entry in active_entries:
        entry.status = 'transferred'
        entry.exited_at = entry.exited_at or ts

    new_entry = Enrollment(
        person_id=person.id,
        company_id=company_id if company_id is not None else (prev.company_id if prev else None),
        team_id=team_id if team_id is not None else (prev.team_id if prev else None),
        area_id=target_area_id,
        job=job if job is not None else (prev.job if prev else ''),
        source=source,
        status='active',
        entered_at=ts,
    )
    db.add(new_entry)
    db.flush()
    if keep_progress and prev and prev.id != new_entry.id:
        migrate_enrollment_progress(db, prev.id, new_entry.id)
    sync_person_assets_area(db, person.id, target_area_id)
    person.review_status = 'approved'
    person.updated_at = ts
    audit(db, user, 'person.transfer', f'person:{person.id}', f'人员跨区域转移至区域:{target_area_id}')
    return new_entry


def new_person(db, payload, user, source='manual', allow_invalid=False, area_id_override=None):
    value = payload.id_card.strip().upper()
    if not allow_invalid and not valid_id(value):
        raise HTTPException(422, '身份证号校验未通过，请核对号码与出生日期')
    duplicate = db.scalar(select(Person).where(Person.id_hash == identity_hash(value)))
    enrollment_area_id = area_id_override if area_id_override is not None else getattr(payload, 'area_id', None)
    if duplicate:
        cur = current_enrollment(db, duplicate.id)
        if enrollment_area_id is not None and (cur is None or cur.area_id != enrollment_area_id):
            validate_organizations(db, payload.company_id, payload.team_id)
            if payload.name:
                duplicate.name = payload.name
            if payload.nation:
                duplicate.nation = payload.nation
            if payload.phone:
                duplicate.phone_encrypted = encrypt(payload.phone)
            if payload.address:
                duplicate.address_encrypted = encrypt(payload.address)
            if payload.education:
                duplicate.education = payload.education
            if payload.region:
                duplicate.region = payload.region
            if payload.remark:
                duplicate.remark = payload.remark
            if payload.emergency_contact:
                duplicate.emergency_contact = payload.emergency_contact
            if payload.emergency_phone:
                duplicate.emergency_phone_encrypted = encrypt(payload.emergency_phone)
            expected_kinds = {'photo_id': 'photo', 'id_asset_id': 'idcard', 'medical_asset_id': 'medical_report'}
            for field, expected_kind in expected_kinds.items():
                identifier = getattr(payload, field)
                if identifier and identifier != getattr(duplicate, field):
                    asset = validate_asset(db, identifier, user, duplicate.id)
                    if asset.kind != expected_kind:
                        raise HTTPException(422, '附件用途不匹配，请重新上传对应照片')
                    asset.person_id = duplicate.id
                    asset.area_id = enrollment_area_id
                    setattr(duplicate, field, identifier)
            transferred_entry = transfer_person_to_area(
                db,
                duplicate,
                enrollment_area_id,
                user,
                company_id=payload.company_id,
                team_id=payload.team_id,
                job=payload.job,
                source='transfer' if source == 'manual' else source,
            )
            return duplicate, transferred_entry
        if user is not None and get_allowed_area_ids(user) is not None:
            visible_dup = db.scalar(visible_enrollments(db, user).where(Enrollment.person_id == duplicate.id))
            if not visible_dup:
                raise HTTPException(409, {'message': '该身份证号已在其他区域建档，如需跨区域调动请联系超级管理员处理'})
        raise HTTPException(409, {'message': '此人已有档案，请打开已有档案或新增进场记录', 'person_id': duplicate.id})
    validate_organizations(db, payload.company_id, payload.team_id)
    person = Person(
        name=payload.name,
        id_encrypted=encrypt(value),
        id_hash=identity_hash(value),
        id_suffix=value[-6:],
        nation=payload.nation,
        gender='男' if len(value) == 18 and value[16].isdigit() and int(value[16]) % 2 else '女',
        birth_date=f'{value[6:10]}-{value[10:12]}-{value[12:14]}' if valid_id(value) else '',
        phone_encrypted=encrypt(payload.phone),
        address_encrypted=encrypt(payload.address),
        education=payload.education,
        region=payload.region,
        remark=payload.remark,
        emergency_contact=payload.emergency_contact,
        emergency_phone_encrypted=encrypt(payload.emergency_phone),
        review_status='approved',
    )
    db.add(person)
    db.flush()
    expected_kinds = {'photo_id': 'photo', 'id_asset_id': 'idcard', 'medical_asset_id': 'medical_report'}
    for field, expected_kind in expected_kinds.items():
        identifier = getattr(payload, field)
        if identifier:
            asset = validate_asset(db, identifier, user, person.id)
            if asset.kind != expected_kind:
                raise HTTPException(422, '附件用途不匹配，请重新上传对应照片')
            asset.person_id = person.id
            asset.area_id = enrollment_area_id
            setattr(person, field, identifier)
    enrollment = Enrollment(
        person_id=person.id,
        company_id=payload.company_id,
        team_id=payload.team_id,
        area_id=enrollment_area_id,
        job=payload.job,
        source=source,
    )
    db.add(enrollment)
    db.flush()
    return person, enrollment


def normalize_answer(answer, kind):
    value = str(answer).strip()
    if kind == 'judge':
        if value.lower() in ('对', '正确', '√', 'true', 't', '1'):
            return '对'
        if value.lower() in ('错', '错误', '×', 'false', 'f', '0'):
            return '错'
        return value
    if kind in ('single', 'multiple'):
        return ''.join(sorted(set(re.findall('[A-H]', value.upper()))))
    return re.sub(r'\s+', '', value)
