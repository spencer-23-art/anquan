from datetime import datetime, timedelta
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from .api_auth import get_invitation
from .config import FILES
from .db import get_db, now
from .domain import education_progress, validate_asset, iso, naive_utc
from .models import (
    Account,
    Asset,
    Attendance,
    Course,
    Education,
    Enrollment,
    LevelVideo,
    Person,
    Signature,
    Study,
    TrainingEvent,
    VideoEnd,
)
from .schemas import CourseInput, EventInput
from .security import (
    current_user,
    manager,
    require_enrollment,
    require_event,
    visible_enrollments,
    host_area_catalog,
    apply_area_filter,
    resolve_write_area_id,
    get_allowed_area_ids,
    audit,
)

router = APIRouter(prefix='/api/edu', tags=['edu'])


def course_dict(c):
    return {
        'id': c.id,
        'title': c.title,
        'level': c.level,
        'content': c.content,
        'minutes': c.minutes,
        'video_id': c.video_id,
        'published': c.published,
        'revision': c.revision,
    }


@router.get('/level-videos')
def level_videos(user: Account = Depends(current_user), db: Session = Depends(get_db)):
    return [
        {'level': level, 'course': course_dict(db.get(Course, row.course_id)) if (row := db.get(LevelVideo, level)) else None}
        for level in (1, 2, 3)
    ]


class LevelVideoInput(BaseModel):
    video_id: str


@router.put('/level-videos/{level}')
def set_level_video(level: int, payload: LevelVideoInput, user: Account = Depends(manager), db: Session = Depends(get_db)):
    if level not in (1, 2, 3):
        raise HTTPException(422, '教育级别无效')
    resolve_write_area_id(user, None)
    asset = validate_asset(db, payload.video_id, user)
    if asset.kind != 'video' or asset.mime != 'video/mp4':
        raise HTTPException(422, '请上传 MP4 教育视频')
    row = db.get(LevelVideo, level)
    old_course = db.get(Course, row.course_id) if row else None
    if old_course and old_course.video_id == asset.id:
        return {'ok': True}
    old_video_id = old_course.video_id if old_course else None
    title = ['公司级教育', '项目级教育', '班组级教育'][level - 1] + '视频'
    course = Course(
        title=title,
        level=level,
        content='观看本级安全教育视频，允许拖动快进，播放到结尾后开始本级考试。',
        minutes=1,
        video_id=asset.id,
        published=True,
    )
    db.add(course)
    db.flush()
    if row:
        row.course_id = course.id
    else:
        db.add(LevelVideo(level=level, course_id=course.id))
    file_to_delete = None
    if old_course:
        old_course.published = False
        old_course.video_id = None
        db.flush()
    if old_video_id and not db.scalar(select(Course.id).where(Course.video_id == old_video_id)):
        old_asset = db.get(Asset, old_video_id)
        if old_asset and old_asset.kind == 'video':
            candidate = (FILES / old_asset.path).resolve()
            if candidate.is_relative_to(FILES):
                file_to_delete = candidate
            db.delete(old_asset)
    audit(db, user, 'level.video', f'level:{level}', '更换本级视频并清理旧视频；未完成本级培训人员需观看新视频，已培训或已考过人员无需重训')
    db.commit()
    if file_to_delete:
        file_to_delete.unlink(missing_ok=True)
    return {'ok': True}


@router.get('/courses')
def courses(user: Account = Depends(current_user), db: Session = Depends(get_db)):
    query = select(Course).order_by(Course.level, Course.id)
    if user.role not in ('admin', 'safety'):
        query = query.where(Course.published == True)
    return [course_dict(c) for c in db.scalars(query)]


@router.post('/courses')
def add_course(payload: CourseInput, user: Account = Depends(manager), db: Session = Depends(get_db)):
    resolve_write_area_id(user, None)
    if payload.video_id:
        asset = validate_asset(db, payload.video_id, user)
        if asset.mime != 'video/mp4':
            raise HTTPException(422, '课程视频必须为 MP4')
    row = Course(**payload.model_dump())
    db.add(row)
    audit(db, user, 'course.create', 'courses', '创建教育课程')
    db.commit()
    return course_dict(row)


@router.put('/courses/{course_id}')
def update_course(course_id: int, payload: CourseInput, user: Account = Depends(manager), db: Session = Depends(get_db)):
    resolve_write_area_id(user, None)
    row = db.get(Course, course_id)
    if not row:
        raise HTTPException(404, '课程不存在')
    if db.scalar(select(Study.id).where(Study.course_id == course_id)) or db.scalar(
        select(Education.id).where(Education.source_type == 'course', Education.source_id == course_id)
    ):
        raise HTTPException(409, '已有学习记录的课程请复制为新课程，保留既有课程内容和版本')
    if payload.video_id and payload.video_id != row.video_id:
        validate_asset(db, payload.video_id, user)
    for k, v in payload.model_dump().items():
        setattr(row, k, v)
    row.revision += 1
    audit(db, user, 'course.update', f'course:{row.id}', '更新课程并保存版本')
    db.commit()
    return course_dict(row)


@router.get('/events')
def events(area_id: int | None = None, user: Account = Depends(current_user), db: Session = Depends(get_db)):
    allowed = {e.id for e in db.scalars(visible_enrollments(db, user, area_id))}
    scope_limited = get_allowed_area_ids(user) is not None or user.role in ('foreman', 'worker')
    areas = host_area_catalog()
    output = []
    event_query = apply_area_filter(
        select(TrainingEvent).order_by(TrainingEvent.starts_at.desc()),
        TrainingEvent.area_id,
        user,
        area_id,
    )
    for e in db.scalars(event_query):
        attendance = db.scalars(select(Attendance).where(Attendance.event_id == e.id)).all()
        if user.role in ('foreman', 'worker'):
            attendance = [a for a in attendance if a.enrollment_id in allowed]
            if not attendance:
                continue
        elif scope_limited:
            attendance = [a for a in attendance if a.enrollment_id in allowed]
        people = []
        for a in attendance:
            entry = db.get(Enrollment, a.enrollment_id)
            p = db.get(Person, entry.person_id)
            people.append({
                'enrollment_id': entry.id,
                'person_id': p.id,
                'name': p.name,
                'checked_in_at': iso(a.checked_in_at),
                'completed_at': iso(a.completed_at),
            })
        output.append({
            'id': e.id,
            'title': e.title,
            'level': e.level,
            'trainer': e.trainer,
            'location': e.location,
            'starts_at': iso(e.starts_at),
            'minutes': e.minutes,
            'content': e.content,
            'status': e.status,
            'area_id': e.area_id,
            'area_name': areas[e.area_id]['full_name'] if e.area_id in areas else '未分配区域',
            'attendees': people,
            'proof_ids': e.proof_ids,
        })
    return output


@router.post('/events')
def create_event(payload: EventInput, user: Account = Depends(manager), db: Session = Depends(get_db)):
    target_area_id = resolve_write_area_id(user, payload.area_id)
    entries = []
    for identifier in set(payload.enrollment_ids):
        entry = require_enrollment(db, user, identifier)
        if entry.status != 'active':
            raise HTTPException(422, '参训人员必须处于在场状态')
        entries.append(entry)
    row = TrainingEvent(
        **payload.model_dump(exclude={'enrollment_ids', 'starts_at', 'area_id'}),
        area_id=target_area_id,
        starts_at=naive_utc(payload.starts_at),
    )
    db.add(row)
    db.flush()
    for e in entries:
        db.add(Attendance(event_id=row.id, enrollment_id=e.id))
    audit(db, user, 'event.create', f'event:{row.id}', f'建立集中培训场次，安排 {len(entries)} 人')
    db.commit()
    return {'id': row.id}


class CheckinInput(BaseModel):
    enrollment_id: int
    actual_at: datetime | None = None
    note: str = Field(default='', max_length=300)


@router.post('/events/{event_id}/checkin')
def checkin(event_id: int, payload: CheckinInput, user: Account = Depends(manager), db: Session = Depends(get_db)):
    event = require_event(db, user, event_id)
    require_enrollment(db, user, payload.enrollment_id)
    if event.status != 'scheduled':
        raise HTTPException(409, '此场次无法签到')
    checked_at = naive_utc(payload.actual_at) if payload.actual_at else now()
    if not event.starts_at - timedelta(minutes=15) <= checked_at <= event.starts_at + timedelta(minutes=5):
        raise HTTPException(422, '签到窗口为开课前 15 分钟至开课后 5 分钟；补录请填写实际签到时间及原因')
    if checked_at > now():
        raise HTTPException(422, '实际签到时间不能晚于当前时间')
    if payload.actual_at and (user.role not in ('admin', 'safety') or len(payload.note.strip()) < 5):
        raise HTTPException(422, '补录签到需安全员填写至少 5 字的实际情况说明')
    row = db.scalar(select(Attendance).where(Attendance.event_id == event_id, Attendance.enrollment_id == payload.enrollment_id))
    if not row:
        raise HTTPException(422, '此人不在参训名单中')
    if not row.checked_in_at:
        row.checked_in_at = checked_at
        audit(
            db,
            user,
            'event.checkin.backfill' if payload.actual_at else 'event.checkin',
            f'event:{event_id}',
            ('补录实际签到：' + payload.note.strip()) if payload.actual_at else '确认现场签到',
        )
    db.commit()
    return {'ok': True}


class WorkerCheckin(BaseModel):
    token: str = Field(max_length=200)
    enrollment_id: int


@router.post('/event-checkin')
def worker_checkin(payload: WorkerCheckin, user: Account = Depends(current_user), db: Session = Depends(get_db)):
    invitation = get_invitation(db, payload.token, 'checkin')
    entry = require_enrollment(db, user, payload.enrollment_id)
    event = db.get(TrainingEvent, invitation.event_id)
    if not event or event.status != 'scheduled':
        raise HTTPException(409, '场次已结束')
    if not event.starts_at - timedelta(minutes=15) <= now() <= event.starts_at + timedelta(minutes=5):
        raise HTTPException(422, '不在本场签到时间内，请联系安全员安排补训或核对实际到场情况')
    row = db.scalar(select(Attendance).where(Attendance.event_id == event.id, Attendance.enrollment_id == entry.id))
    if not row:
        raise HTTPException(403, '不在本场参训名单中，请联系安全员')
    row.checked_in_at = row.checked_in_at or now()
    db.commit()
    return {'ok': True, 'title': event.title}


class EventFinish(BaseModel):
    proof_ids: list[str] = Field(default_factory=list, max_length=12)
    confirm_actual_training: bool


@router.post('/events/{event_id}/complete')
def finish_event(event_id: int, payload: EventFinish, user: Account = Depends(manager), db: Session = Depends(get_db)):
    event = require_event(db, user, event_id)
    if event.status == 'completed':
        return {'ok': True}
    if not payload.confirm_actual_training:
        raise HTTPException(422, '请确认实际开展了本次培训')
    if event.starts_at + timedelta(minutes=event.minutes) > now():
        raise HTTPException(422, '尚未到培训结束时间，请实际完成培训后再确认')
    if not payload.proof_ids:
        raise HTTPException(422, '请上传现场培训照片')
    for identifier in payload.proof_ids:
        asset = validate_asset(db, identifier, user)
        if asset.kind != 'proof':
            raise HTTPException(422, '请使用现场照片附件')
        asset.area_id = event.area_id
    rows = db.scalars(select(Attendance).where(Attendance.event_id == event.id, Attendance.checked_in_at.is_not(None))).all()
    if not rows:
        raise HTTPException(422, '尚无人签到')
    active_rows = [r for r in rows if db.get(Enrollment, r.enrollment_id).status == 'active']
    qualified = [r for r in active_rows if r.checked_in_at + timedelta(minutes=event.minutes) <= now()]
    if not qualified or len(qualified) != len(active_rows):
        raise HTTPException(422, '仍有已签到人员的实际到场时长不足，请完成完整培训后再确认，系统不会省略这些人员')
    for row in qualified:
        entry = db.get(Enrollment, row.enrollment_id)
        if entry.status != 'active':
            continue
        existing = db.scalar(select(Education).where(Education.enrollment_id == entry.id, Education.source_type == 'event', Education.source_id == event.id))
        if not existing:
            db.add(
                Education(
                    enrollment_id=entry.id,
                    level=event.level,
                    title=event.title,
                    method='现场集中培训',
                    minutes=event.minutes,
                    source_type='event',
                    source_id=event.id,
                    snapshot={
                        'trainer': event.trainer,
                        'location': event.location,
                        'content': event.content,
                        'starts_at': iso(event.starts_at),
                        'proof_ids': payload.proof_ids,
                    },
                )
            )
        row.completed_at = now()
    event.status, event.proof_ids = 'completed', payload.proof_ids
    audit(db, user, 'event.complete', f'event:{event.id}', '确认实际培训并保存到场人员教育记录')
    db.commit()
    return {'ok': True}


class StudyInput(BaseModel):
    enrollment_id: int
    course_id: int


@router.post('/study/start')
def start_study(payload: StudyInput, user: Account = Depends(current_user), db: Session = Depends(get_db)):
    entry = require_enrollment(db, user, payload.enrollment_id)
    course = db.get(Course, payload.course_id)
    if not course or not course.published:
        raise HTTPException(404, '课程未发布')
    if user.role != 'worker':
        raise HTTPException(403, '管理端可预览课程，学习记录请使用工人本人入口')
    if entry.status != 'active':
        raise HTTPException(403, '请先完成进场登记')
    progress = education_progress(db, entry.id)[course.level - 1]
    if not progress['unlocked']:
        raise HTTPException(403, '请先完成上一级考核并本人签字')
    row = db.scalar(select(Study).where(Study.enrollment_id == entry.id, Study.course_id == course.id, Study.revision == course.revision))
    if not row:
        row = Study(enrollment_id=entry.id, course_id=course.id, revision=course.revision)
        db.add(row)
    else:
        row.last_ping = now()
    db.commit()
    return {
        'id': row.id,
        'active_seconds': row.active_seconds,
        'required_seconds': course.minutes * 60,
        'completed': bool(db.get(VideoEnd, row.id)) if course.video_id else row.completed,
    }


class HeartbeatInput(BaseModel):
    active: bool = True


@router.post('/study/{study_id}/heartbeat')
def study_heartbeat(study_id: int, payload: HeartbeatInput, user: Account = Depends(current_user), db: Session = Depends(get_db)):
    row = db.get(Study, study_id)
    if not row:
        raise HTTPException(404, '学习记录不存在')
    entry = require_enrollment(db, user, row.enrollment_id)
    if user.role != 'worker' or entry.status != 'active':
        raise HTTPException(403, '无法写入学习记录')
    course = db.get(Course, row.course_id)
    if not education_progress(db, entry.id)[course.level - 1]['unlocked']:
        raise HTTPException(403, '请先完成上一级考核并本人签字')
    elapsed = max(0, int((now() - row.last_ping).total_seconds()))
    if payload.active and elapsed <= 25 and not row.completed:
        row.active_seconds += min(15, elapsed)
    row.last_ping = now()
    if not course.video_id and row.active_seconds >= course.minutes * 60 and not row.completed:
        row.completed = True
        db.add(
            Education(
                enrollment_id=entry.id,
                level=course.level,
                title=course.title,
                method='手机课程学习',
                minutes=course.minutes,
                source_type='course',
                source_id=course.id,
                snapshot={'revision': course.revision, 'content': course.content, 'video_id': course.video_id},
            )
        )
        audit(db, user, 'study.complete', f'study:{row.id}', '完成课程规定学习时间')
    db.commit()
    return {
        'active_seconds': row.active_seconds,
        'required_seconds': course.minutes * 60,
        'completed': bool(db.get(VideoEnd, row.id)) if course.video_id else row.completed,
    }


class VideoEndInput(BaseModel):
    duration: float = Field(gt=0, le=86400, allow_inf_nan=False)
    position: float = Field(ge=0, le=86400, allow_inf_nan=False)


@router.post('/study/{study_id}/video-ended')
def finish_video(study_id: int, payload: VideoEndInput, user: Account = Depends(current_user), db: Session = Depends(get_db)):
    row = db.get(Study, study_id)
    if not row:
        raise HTTPException(404, '学习记录不存在')
    entry = require_enrollment(db, user, row.enrollment_id)
    course = db.get(Course, row.course_id)
    if user.role != 'worker' or entry.status != 'active':
        raise HTTPException(403, '请使用在场工人本人入口学习')
    if not course.video_id or not course.published or row.revision != course.revision:
        raise HTTPException(409, '视频版本已变化，请重新打开课程')
    if not education_progress(db, entry.id)[course.level - 1]['unlocked']:
        raise HTTPException(403, '请先完成上一级考核并本人签字')
    tolerance = max(1.5, payload.duration * 0.02)
    if abs(payload.position - payload.duration) > tolerance:
        raise HTTPException(422, '请将视频播放到结尾')
    if not db.get(VideoEnd, row.id):
        db.add(VideoEnd(study_id=row.id, duration=payload.duration))
        row.completed = True
        if not db.scalar(select(Education.id).where(Education.enrollment_id == entry.id, Education.source_type == 'course', Education.source_id == course.id)):
            db.add(
                Education(
                    enrollment_id=entry.id,
                    level=course.level,
                    title=course.title,
                    method='视频播放结束',
                    minutes=row.active_seconds // 60,
                    source_type='course',
                    source_id=course.id,
                    snapshot={
                        'revision': course.revision,
                        'content': course.content,
                        'video_id': course.video_id,
                        'video_duration': payload.duration,
                        'active_seconds': row.active_seconds,
                        'seek_allowed': True,
                    },
                )
            )
        audit(db, user, 'video.complete', f'study:{row.id}', '视频播放到结尾，允许拖动快进')
    db.commit()
    return {'id': row.id, 'active_seconds': row.active_seconds, 'required_seconds': course.minutes * 60, 'completed': True}


class SignatureInput(BaseModel):
    enrollment_id: int
    level: int = Field(ge=1, le=3)
    asset_id: str
    consent: bool


@router.post('/signatures')
def sign(payload: SignatureInput, user: Account = Depends(current_user), db: Session = Depends(get_db)):
    entry = require_enrollment(db, user, payload.enrollment_id)
    if user.role != 'worker':
        raise HTTPException(403, '请使用工人本人入口签字')
    if not payload.consent:
        raise HTTPException(422, '请确认本人参加培训并核对记录后签字')
    progress = education_progress(db, entry.id)[payload.level - 1]
    if not progress['unlocked']:
        raise HTTPException(422, '请先完成上一级考核并本人签字')
    if not progress['educated'] or not progress['passed']:
        raise HTTPException(422, '请先完成本级培训和考试')
    if db.scalar(select(Signature).where(Signature.enrollment_id == entry.id, Signature.level == payload.level)):
        raise HTTPException(409, '本级已签字，已签记录不能覆盖')
    asset = validate_asset(db, payload.asset_id, user)
    if asset.kind != 'signature' or not asset.mime.startswith('image/'):
        raise HTTPException(422, '签字图片无效')
    asset.person_id = entry.person_id
    row = Signature(enrollment_id=entry.id, level=payload.level, asset_id=asset.id, signer_id=user.id)
    db.add(row)
    audit(db, user, 'signature.create', f'enrollment:{entry.id}', '保存本人手写签字与确认声明')
    db.commit()
    return {'id': row.id}


@router.post('/signatures/{signature_id}/confirm')
def confirm_signature(signature_id: int, user: Account = Depends(manager), db: Session = Depends(get_db)):
    row = db.get(Signature, signature_id)
    if not row:
        raise HTTPException(404, '签字记录不存在')
    require_enrollment(db, user, row.enrollment_id)
    row.confirmed_by = row.confirmed_by or user.id
    row.confirmed_at = row.confirmed_at or now()
    audit(db, user, 'signature.confirm', f'signature:{row.id}', '负责人审核本级教育及签字记录')
    db.commit()
    return {'ok': True}
