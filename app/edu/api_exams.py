import hashlib
import io
import json
import uuid
from datetime import timedelta
import openpyxl
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form
from sqlalchemy import select, update, or_
from sqlalchemy.orm import Session
from .db import get_db, now
from .domain import normalize_answer, education_progress, person_dict, iso
from .models import Account, Attempt, LegacyExam, Person, Project, Question
from .question_layout import align_answer_layout
from .schemas import QuestionInput, ExamStartInput, AnswerInput
from .security import (
    current_user,
    non_worker,
    manager,
    require_enrollment,
    require_person,
    visible_enrollments,
    get_allowed_area_ids,
    resolve_write_area_id,
    host_area_catalog,
    audit,
    decrypt,
)

router = APIRouter(prefix='/api/edu', tags=['edu'])


def add_question(db, data, source='manual'):
    if data.kind in ('single', 'multiple') and len(data.options) < 2:
        raise HTTPException(422, '选择题至少需要两个选项')
    answer = normalize_answer(data.answer, data.kind)
    if data.kind in ('single', 'multiple') and (
        not answer or any(ord(c) - 65 >= len(data.options) for c in answer) or (data.kind == 'single' and len(answer) != 1)
    ):
        raise HTTPException(422, '正确答案与选项不匹配')
    if data.kind == 'judge' and answer not in ('对', '错'):
        raise HTTPException(422, '判断题答案应为“对”或“错”')
    original_fingerprint = hashlib.sha256(
        json.dumps([data.level, data.kind, data.prompt.strip(), data.options], ensure_ascii=False).encode()
    ).hexdigest()
    values = {**data.model_dump(), 'answer': answer}
    if data.kind in ('single', 'multiple', 'judge'):
        try:
            values = align_answer_layout(values)
        except ValueError as error:
            raise HTTPException(422, str(error))
    fingerprint = values.pop('fingerprint', original_fingerprint)
    existing = db.scalar(select(Question).where(or_(Question.fingerprint == fingerprint, Question.fingerprint == original_fingerprint)))
    if existing:
        existing.prompt, existing.options, existing.answer, existing.explanation, existing.active = (
            values['prompt'],
            values['options'],
            values['answer'],
            values['explanation'],
            True,
        )
        existing.fingerprint = fingerprint
        return existing, False
    row = Question(**values, source=source, fingerprint=fingerprint)
    db.add(row)
    db.flush()
    return row, True


@router.get('/questions')
def list_questions(level: int = 0, user: Account = Depends(non_worker), db: Session = Depends(get_db)):
    query = select(Question).order_by(Question.level, Question.id)
    if level:
        query = query.where(Question.level == level)
    return [
        {
            'id': q.id,
            'level': q.level,
            'kind': q.kind,
            'prompt': q.prompt,
            'options': q.options,
            'answer': q.answer,
            'explanation': q.explanation,
            'active': q.active,
            'source': q.source,
        }
        for q in db.scalars(query)
    ]


@router.post('/questions')
def create_question(payload: QuestionInput, user: Account = Depends(manager), db: Session = Depends(get_db)):
    resolve_write_area_id(user, None)
    row, created = add_question(db, payload)
    audit(db, user, 'question.save', f'question:{row.id}', '保存题库题目')
    db.commit()
    return {'id': row.id, 'created': created}


@router.post('/questions/{question_id}/toggle')
def toggle_question(question_id: int, user: Account = Depends(manager), db: Session = Depends(get_db)):
    resolve_write_area_id(user, None)
    row = db.get(Question, question_id)
    if not row:
        raise HTTPException(404, '题目不存在')
    row.active = not row.active
    db.commit()
    return {'active': row.active}


def parse_question_workbook(content, level):
    workbook = openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    sheet = workbook.active
    rows = []
    for index, row in enumerate(sheet.iter_rows(min_row=2, values_only=True), start=2):
        if index > 5001:
            raise HTTPException(422, '题库单次最多 5000 道题')
        if len(row) < 4 or not row[1]:
            continue
        typ = str(row[0] or '判断题')
        kind = 'multiple' if '多选' in typ else 'single' if ('单选' in typ or '选择' in typ) else 'blank' if '填空' in typ else 'judge'
        options = [str(v).strip() for v in row[4:12] if v is not None and str(v).strip()]
        rows.append(
            QuestionInput(
                level=level,
                kind=kind,
                prompt=str(row[1]).strip(),
                answer=str(row[3] or '').strip(),
                explanation=str(row[2] or '').strip(),
                options=options,
            )
        )
    workbook.close()
    return rows


@router.post('/questions/import')
async def import_questions(
    level: int = Form(...),
    file: UploadFile = File(...),
    user: Account = Depends(manager),
    db: Session = Depends(get_db),
):
    resolve_write_area_id(user, None)
    if level not in (1, 2, 3):
        raise HTTPException(422, '教育级别无效')
    content = await file.read(8 * 1024 * 1024 + 1)
    if len(content) > 8 * 1024 * 1024:
        raise HTTPException(413, '文件超过 8MB')
    try:
        rows = parse_question_workbook(content, level)
        if not rows:
            raise HTTPException(422, '没有有效题目')
        created = sum(add_question(db, row, source=file.filename or 'Excel')[1] for row in rows)
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(422, '题库格式错误：A题型、B题干、C解析、D答案、E起选项')
    audit(db, user, 'question.import', 'questions', f'导入题库，新建 {created} 题、更新 {len(rows)-created} 题')
    db.commit()
    return {'created': created, 'updated': len(rows) - created}


def paper_version(attempt):
    visible = [{key: q[key] for key in ('id', 'kind', 'prompt', 'options')} for q in attempt.questions]
    return hashlib.sha256(json.dumps(visible, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def require_paper_version(attempt, payload):
    if (attempt.person_snapshot.get('_layout_requires_version') or payload.paper_version is not None) and payload.paper_version != paper_version(attempt):
        raise HTTPException(409, '题目或选项已更新，请刷新页面后继续；已保存的作答会保留')


def public_attempt(attempt, result=False):
    questions = [{k: v for k, v in q.items() if k not in ('answer', 'explanation')} for q in attempt.questions]
    data = {
        'id': attempt.id,
        'enrollment_id': attempt.enrollment_id,
        'level': attempt.level,
        'status': attempt.status,
        'started_at': iso(attempt.started_at),
        'expires_at': iso(attempt.expires_at),
        'submitted_at': iso(attempt.submitted_at),
        'server_now': iso(now()),
        'questions': questions,
        'answers': attempt.answers,
        'score': attempt.score,
        'passed': attempt.passed,
        'passing_score': attempt.passing_score,
    }
    data['paper_version'] = paper_version(attempt)
    data['current_index'] = (
        attempt.current_index
        if attempt.current_index is not None
        else next((i for i, question in enumerate(attempt.questions) if not attempt.answers.get(str(question['id']))), 0)
    )
    data['save_revision'] = attempt.progress_revision
    if result and attempt.status == 'submitted':
        data['details'] = [
            {
                **q,
                'user_answer': attempt.answers.get(str(q['id']), ''),
                'correct': normalize_answer(attempt.answers.get(str(q['id']), ''), q['kind']) == normalize_answer(q['answer'], q['kind']),
            }
            for q in attempt.questions
        ]
    return data


@router.post('/exam/start')
def start_exam(payload: ExamStartInput, user: Account = Depends(current_user), db: Session = Depends(get_db)):
    entry = require_enrollment(db, user, payload.enrollment_id)
    if user.role != 'worker':
        raise HTTPException(403, '请让工人从本人入口作答')
    person = db.get(Person, entry.person_id)
    if entry.status != 'active':
        raise HTTPException(403, '请先完成进场登记')
    progress = education_progress(db, entry.id)[payload.level - 1]
    if not progress['can_exam']:
        raise HTTPException(403, '请完成本级培训及上一级考核、本人签字；已合格级别无需重复考试')
    existing = db.scalar(
        select(Attempt).where(Attempt.enrollment_id == entry.id, Attempt.level == payload.level, Attempt.status == 'active').order_by(Attempt.started_at.desc())
    )
    if existing:
        if existing.expires_at <= now():
            finalize_attempt(db, existing)
            db.commit()
            if existing.passed:
                return public_attempt(existing, result=True)
        else:
            return public_attempt(existing)
    project = db.get(Project, 1)
    bank = db.scalars(select(Question).where(Question.level == payload.level, Question.active == True).order_by(Question.id)).all()
    if not bank:
        raise HTTPException(422, '本级尚未发布题库，请联系安全员')
    questions = [
        {'id': q.id, 'kind': q.kind, 'prompt': q.prompt, 'options': q.options, 'answer': q.answer, 'explanation': q.explanation}
        for q in bank
    ]
    row = Attempt(
        id=str(uuid.uuid4()),
        enrollment_id=entry.id,
        level=payload.level,
        expires_at=now() + timedelta(minutes=project.exam_minutes),
        questions=questions,
        answers={},
        passing_score=project.passing_score,
        person_snapshot={k: v for k, v in person_dict(db, person, entry).items() if k in ('name', 'company', 'team', 'job', 'code')},
    )
    db.add(row)
    audit(db, user, 'exam.start', f'attempt:{row.id}', '开始本次进场考核')
    db.commit()
    return public_attempt(row)


def get_attempt(db, user, attempt_id):
    attempt = db.scalar(select(Attempt).where(Attempt.id == attempt_id).with_for_update())
    if not attempt:
        raise HTTPException(404, '考试不存在')
    require_enrollment(db, user, attempt.enrollment_id)
    if user.role in ('foreman', 'viewer') and attempt.status != 'submitted':
        raise HTTPException(403, '无法查看进行中的考试')
    return attempt


def finalize_attempt(db, attempt, incoming=None):
    if attempt.status == 'submitted':
        return
    answers = {**attempt.answers, **incoming} if incoming is not None and attempt.expires_at > now() else dict(attempt.answers)
    correct = sum(
        normalize_answer(answers.get(str(q['id']), ''), q['kind']) == normalize_answer(q['answer'], q['kind'])
        for q in attempt.questions
    )
    score = round(correct * 100 / len(attempt.questions))
    db.execute(
        update(Attempt)
        .where(Attempt.id == attempt.id, Attempt.status == 'active')
        .values(status='submitted', submitted_at=now(), answers=answers, score=score, passed=score >= attempt.passing_score)
    )
    db.flush()
    db.refresh(attempt)


@router.get('/exam/{attempt_id}')
def read_attempt(attempt_id: str, user: Account = Depends(current_user), db: Session = Depends(get_db)):
    row = get_attempt(db, user, attempt_id)
    if row.status == 'active' and row.expires_at <= now():
        finalize_attempt(db, row)
        db.commit()
    return public_attempt(row, result=True)


@router.put('/exam/{attempt_id}/answers')
def save_answers(attempt_id: str, payload: AnswerInput, user: Account = Depends(current_user), db: Session = Depends(get_db)):
    row = get_attempt(db, user, attempt_id)
    if user.role != 'worker':
        raise HTTPException(403, '请让本人作答')
    if row.status != 'active':
        return public_attempt(row, True)
    if row.expires_at <= now():
        finalize_attempt(db, row)
        db.commit()
        raise HTTPException(409, '考试时间已到，已按最后保存的答案交卷')
    require_paper_version(row, payload)
    valid = {str(q['id']) for q in row.questions}
    if set(payload.answers) - valid or any(len(v) > 2000 for v in payload.answers.values()):
        raise HTTPException(422, '答卷包含无效题目或答案')
    if payload.current_index is not None and payload.current_index >= len(row.questions):
        raise HTTPException(422, '题号超出本次试卷范围')
    merged = {**row.answers, **payload.answers}
    changes = {'answers': merged}
    if payload.current_index is not None:
        changes['current_index'] = payload.current_index
    changes['progress_revision'] = payload.save_revision or row.progress_revision + 1
    statement = update(Attempt).where(Attempt.id == row.id, Attempt.status == 'active')
    if payload.save_revision is not None:
        statement = statement.where(Attempt.progress_revision < payload.save_revision)
    updated = db.execute(statement.values(**changes))
    db.commit()
    return {'saved': updated.rowcount == 1, 'server_now': iso(now())}


@router.post('/exam/{attempt_id}/submit')
def submit_attempt(attempt_id: str, payload: AnswerInput, user: Account = Depends(current_user), db: Session = Depends(get_db)):
    row = get_attempt(db, user, attempt_id)
    if user.role != 'worker':
        raise HTTPException(403, '请让本人交卷')
    if row.status == 'submitted':
        return public_attempt(row, True)
    if row.expires_at > now():
        require_paper_version(row, payload)
        valid = {str(q['id']) for q in row.questions}
        if set(payload.answers) - valid or any(len(v) > 2000 for v in payload.answers.values()):
            raise HTTPException(422, '答卷包含无效题目或答案')
    finalize_attempt(db, row, payload.answers)
    audit(db, user, 'exam.submit', f'attempt:{row.id}', '完成交卷并生成服务端成绩')
    db.commit()
    return public_attempt(row, True)


@router.get('/exam-results')
def exam_results(area_id: int | None = None, user: Account = Depends(current_user), db: Session = Depends(get_db)):
    entries = db.scalars(visible_enrollments(db, user, area_id)).all()
    entry_map = {e.id: e for e in entries}
    areas = host_area_catalog()
    output = []
    if entry_map:
        for a in db.scalars(select(Attempt).where(Attempt.enrollment_id.in_(entry_map.keys())).order_by(Attempt.started_at.desc())):
            entry = entry_map[a.enrollment_id]
            p = db.get(Person, entry.person_id)
            output.append({
                'id': a.id,
                'person_id': p.id,
                'name': p.name,
                'level': a.level,
                'score': a.score,
                'passed': a.passed,
                'status': a.status,
                'area_id': entry.area_id,
                'area_name': areas[entry.area_id]['full_name'] if entry.area_id in areas else '未分配区域',
                'submitted_at': iso(a.submitted_at),
                'legacy': False,
            })
    person_ids = {e.person_id for e in entries}
    include_unmatched = get_allowed_area_ids(user) is None and not (area_id and area_id != 0)
    for a in db.scalars(select(LegacyExam).order_by(LegacyExam.id.desc())):
        if a.person_id is None:
            if not include_unmatched:
                continue
        elif a.person_id not in person_ids:
            continue
        output.append({
            'id': 'legacy-' + str(a.id),
            'person_id': a.person_id,
            'name': a.name,
            'level': a.level,
            'score': a.score,
            'passed': None,
            'status': '历史迁移',
            'submitted_at': a.occurred_at,
            'legacy': True,
        })
    return output


@router.get('/legacy-exams/{legacy_id}')
def legacy_exam(legacy_id: int, user: Account = Depends(current_user), db: Session = Depends(get_db)):
    row = db.get(LegacyExam, legacy_id)
    if not row:
        raise HTTPException(404, '历史成绩不存在')
    if get_allowed_area_ids(user) is not None or user.role not in ('admin', 'safety'):
        if not row.person_id:
            raise HTTPException(403, '未匹配身份的历史成绩仅超级管理员可查看')
        require_person(db, user, row.person_id)
    return json.loads(decrypt(row.data_encrypted))
