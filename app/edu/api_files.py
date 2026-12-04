import hashlib
import io
import json
import mimetypes
import os
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Lock
from typing import Literal
from PIL import Image, ImageOps, UnidentifiedImageError
from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, Response
from sqlalchemy import select
from sqlalchemy.orm import Session
from .config import FILES, TEMP
from .db import get_db, SessionLocal, now
from .domain import current_enrollment
from .models import Asset, Account, Job, Course, TrainingEvent, Attendance, Enrollment
from .security import (
    asset_user,
    audit,
    current_user,
    manager,
    require_person,
    encrypt,
    decrypt,
    visible_enrollments,
    get_allowed_area_ids,
    is_edu_editor,
    resolve_write_area_id,
    rate_limit,
)

router = APIRouter(prefix='/api/edu', tags=['edu'])
pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix='idcard-ocr')


MIME_EXTENSIONS = {
    'image/jpeg': '.jpg',
    'image/png': '.png',
    'image/webp': '.webp',
    'application/pdf': '.pdf',
    'application/msword': '.doc',
    'application/vnd.openxmlformats-officedocument.wordprocessingml.document': '.docx',
    'application/vnd.ms-excel': '.xls',
    'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet': '.xlsx',
    'video/mp4': '.mp4',
}


def save_asset(db, data, name, mime, kind, owner_id, person_id=None, area_id=None):
    identifier = str(uuid.uuid4())
    suffix = MIME_EXTENSIONS.get(mime) or mimetypes.guess_extension(mime) or '.bin'
    filename = identifier + suffix
    (FILES / filename).write_bytes(data)
    safe_name = Path(str(name).replace('\\', '/')).name.replace('\r', '').replace('\n', '')[:240]
    if safe_name in ('', '.', '..'):
        safe_name = '附件' + suffix
    row = Asset(
        id=identifier,
        name=safe_name,
        mime=mime,
        path=filename,
        kind=kind,
        owner_id=owner_id,
        person_id=person_id,
        area_id=area_id,
        size=len(data),
    )
    db.add(row)
    db.flush()
    return row


def sanitize_image(content):
    try:
        with Image.open(io.BytesIO(content)) as image:
            if image.width * image.height > 40_000_000:
                raise HTTPException(413, '照片尺寸过大，请使用相机拍照或压缩后上传')
            image = ImageOps.exif_transpose(image)
            image.thumbnail((4000, 4000))
            output = io.BytesIO()
            has_alpha = image.mode in ('RGBA', 'LA')
            image.convert('RGBA' if has_alpha else 'RGB').save(
                output,
                format='PNG' if has_alpha else 'JPEG',
                **({} if has_alpha else {'quality': 92}),
            )
            return output.getvalue(), 'image/png' if has_alpha else 'image/jpeg'
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
        raise HTTPException(422, '无法读取图片，请使用 JPG、PNG 或 WebP')


@router.post('/files')
def upload_file(
    file: UploadFile = File(...),
    kind: str = Form('attachment'),
    person_id: int | None = Form(None),
    user: Account = Depends(current_user),
    db: Session = Depends(get_db),
):
    if kind not in ('attachment', 'photo', 'idcard', 'certificate', 'medical_report', 'signature', 'video', 'proof'):
        raise HTTPException(422, '不支持的附件类型')
    if user.role == 'worker':
        if kind != 'signature':
            raise HTTPException(403, '请联系安全员补充资料')
    elif not is_edu_editor(user):
        raise HTTPException(403, '仅安全员、项目经理和管理员可上传资料')
    asset_area_id: int | None = None
    if person_id:
        require_person(db, user, person_id)
        cur = current_enrollment(db, person_id)
        asset_area_id = cur.area_id if cur else None
    elif user.role != 'worker':
        resolved_area = resolve_write_area_id(user, None)
        asset_area_id = None if kind == 'video' else resolved_area
    maximum = 200 * 1024 * 1024 if kind == 'video' else 12 * 1024 * 1024
    content = file.file.read(maximum + 1)
    if not content or len(content) > maximum:
        raise HTTPException(413, '文件为空或超过限制（图片/文档 12MB，视频 200MB）')
    ext = Path(file.filename or '').suffix.lower()
    content_type = (file.content_type or '').lower()
    if content_type.startswith('image/') or (
        content_type in ('', 'application/octet-stream') and ext in ('.jpg', '.jpeg', '.png', '.webp')
    ):
        content, mime = sanitize_image(content)
    elif content.startswith(b'%PDF') and kind in ('certificate', 'attachment', 'medical_report'):
        mime = 'application/pdf'
    elif kind in ('attachment', 'medical_report') and ext == '.docx' and content.startswith(b'PK\x03\x04'):
        mime = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
    elif kind in ('attachment', 'medical_report') and ext == '.doc' and content.startswith(b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1'):
        mime = 'application/msword'
    elif kind in ('attachment', 'medical_report') and ext == '.xlsx' and content.startswith(b'PK\x03\x04'):
        mime = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    elif kind in ('attachment', 'medical_report') and ext == '.xls' and content.startswith(b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1'):
        mime = 'application/vnd.ms-excel'
    elif kind == 'video' and len(content) > 12 and content[4:8] == b'ftyp':
        mime = 'video/mp4'
    else:
        raise HTTPException(422, '文件内容或格式不支持')
    if kind in ('photo', 'idcard', 'signature', 'proof') and not mime.startswith('image/'):
        raise HTTPException(422, '此资料必须为图片')
    row = save_asset(db, content, file.filename or '上传资料', mime, kind, user.id, person_id, area_id=asset_area_id)
    if kind == 'medical_report' and person_id:
        person = require_person(db, user, person_id)
        person.medical_asset_id = row.id
        person.updated_at = now()
        audit(db, user, 'person.medical_report', f'person:{person.id}', '上传保存体检报告')
    if mime == 'video/mp4':
        from .mp4_faststart import ensure_faststart
        target = FILES / row.path
        if ensure_faststart(target):
            row.size = target.stat().st_size
    db.commit()
    return {'id': row.id, 'name': row.name, 'mime': row.mime, 'url': f'/api/edu/files/{row.id}'}


_thumbnail_lock = Lock()


def image_thumbnail(target, asset_id, size):
    stat = target.stat()
    digest = hashlib.sha256(f'{asset_id}:{stat.st_mtime_ns}:{stat.st_size}:{size}:jpeg-v1'.encode()).hexdigest()
    folder = TEMP / 'thumbnails'
    folder.mkdir(exist_ok=True)
    preview = folder / (digest + '.jpg')
    with _thumbnail_lock:
        if not preview.exists():
            try:
                with Image.open(target) as image:
                    if image.width * image.height > 40_000_000:
                        raise HTTPException(413, '照片尺寸过大')
                    image = ImageOps.exif_transpose(image)
                    image.thumbnail((size, size), Image.Resampling.LANCZOS)
                    if image.mode in ('RGBA', 'LA') or 'transparency' in image.info:
                        rgba = image.convert('RGBA')
                        background = Image.new('RGB', rgba.size, 'white')
                        background.paste(rgba, mask=rgba.getchannel('A'))
                        image = background
                    else:
                        image = image.convert('RGB')
                    temporary = preview.with_suffix('.tmp')
                    image.save(temporary, 'JPEG', quality=80, optimize=True)
                    os.replace(temporary, preview)
            except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
                raise HTTPException(422, '无法读取图片')
    return preview, '"' + digest + '"'


@router.get('/files/{asset_id}')
def download_file(
    asset_id: str,
    request: Request,
    download: bool = False,
    thumbnail: Literal['96', '320', '960'] | None = None,
    user: Account = Depends(asset_user),
    db: Session = Depends(get_db),
):
    row = db.get(Asset, asset_id)
    if not row:
        raise HTTPException(404, '文件不存在')
    if row.kind == 'backup' and user.role != 'admin':
        raise HTTPException(403, '完整备份仅限管理员下载')
    allowed = get_allowed_area_ids(user)
    if row.person_id:
        require_person(db, user, row.person_id)
    elif allowed is not None or user.role in ('worker', 'foreman'):
        public_course = db.scalar(select(Course.id).where(Course.video_id == row.id, Course.published == True))
        is_editor_video = is_edu_editor(user) and row.kind == 'video' and row.area_id is None and bool(allowed)
        area_visible = (
            user.role not in ('worker', 'foreman')
            and allowed is not None
            and row.area_id is not None
            and row.area_id in allowed
        )
        member_events = (
            db.scalars(
                select(TrainingEvent)
                .join(Attendance, Attendance.event_id == TrainingEvent.id)
                .where(Attendance.enrollment_id.in_(visible_enrollments(db, user).with_only_columns(Enrollment.id)))
            ).all()
            if row.kind == 'proof'
            else []
        )
        event_member = any(row.id in e.proof_ids for e in member_events)
        owner_allowed = row.owner_id == user.id and (
            allowed is None
            or row.area_id is None
            or row.area_id in allowed
        )
        if not (owner_allowed or public_course or is_editor_video or area_visible or event_member):
            raise HTTPException(403, '没有查看此附件的权限')
    target = (FILES / row.path).resolve()
    if not target.is_relative_to(FILES) or not target.is_file():
        raise HTTPException(404, '文件已丢失，请联系管理员恢复备份')
    if thumbnail and not download:
        if not row.mime.startswith('image/'):
            raise HTTPException(422, '此文件不是图片')
        preview, etag = image_thumbnail(target, row.id, int(thumbnail))
        headers = {'Cache-Control': 'private, no-cache', 'ETag': etag, 'Vary': 'Cookie, Authorization'}
        if etag in [v.strip() for v in request.headers.get('if-none-match', '').split(',')]:
            return Response(status_code=304, headers=headers)
        return FileResponse(preview, media_type='image/jpeg', headers=headers)
    if download:
        return FileResponse(target, media_type=row.mime, filename=row.name, headers={'Cache-Control': 'no-store'})
    cache_control = 'private, max-age=604800, immutable' if row.mime.startswith('video/') else 'no-store'
    return FileResponse(target, media_type=row.mime, headers={
        'Cache-Control': cache_control, 'Content-Disposition': 'inline', 'Vary': 'Cookie, Authorization',
    })


_ocr_lock = Lock()


def warm_ocr():
    try:
        from .ocr_core import init_ppocrv6
    except ImportError:
        return
    with _ocr_lock:
        init_ppocrv6(cached_only=True)


def process_ocr(job_id, input_path, framed, kind='idcard'):
    with SessionLocal() as db:
        job = db.get(Job, job_id)
        if not job:
            input_path.unlink(missing_ok=True)
            return
        job.status = 'processing'
        db.commit()
        try:
            if kind == 'certificate':
                from .certificate_ocr import recognize_certificate
                content, mime = sanitize_image(input_path.read_bytes())
                asset = save_asset(db, content, '资质证件照片.jpg', mime, 'certificate', job.owner_id)
                job.result_encrypted = encrypt(json.dumps({'asset_id': asset.id}))
                with _ocr_lock:
                    result = recognize_certificate(input_path)
                result['asset_id'] = asset.id
                job.result_encrypted = encrypt(json.dumps(result, ensure_ascii=False))
                job.status = 'complete'
                return
            from .ocr_core import ocr_idcard_process
            with _ocr_lock:
                result = ocr_idcard_process(str(input_path), is_framed=framed)
            result_path = Path(result.pop('temp_id_card_img'))
            if result_path.is_file() and result_path.resolve().is_relative_to(TEMP):
                if result_path.resolve() == input_path.resolve():
                    content, mime = result_path.read_bytes(), 'image/jpeg'
                else:
                    content, mime = sanitize_image(result_path.read_bytes())
                    result_path.unlink(missing_ok=True)
                asset = save_asset(db, content, '身份证人像面.jpg', mime, 'idcard', job.owner_id)
                result['asset_id'] = asset.id
            from .domain import valid_id
            result['id_valid'] = valid_id(result.get('id_card', ''))
            result['needs_review'] = True
            job.result_encrypted = encrypt(json.dumps(result, ensure_ascii=False))
            job.status = 'complete'
        except Exception:
            job.status = 'failed'
            job.error = '识别未完成，请将身份证对准取景框重拍，或直接填写信息。'
        finally:
            input_path.unlink(missing_ok=True)
            db.commit()


@router.post('/ocr')
def start_ocr(
    file: UploadFile = File(...),
    framed: bool = Form(False),
    kind: str = Form('idcard'),
    user: Account = Depends(manager),
    db: Session = Depends(get_db),
):
    resolve_write_area_id(user, None)
    rate_limit(f'ocr:{user.id}', 20, 60)
    if kind not in ('idcard', 'certificate'):
        raise HTTPException(422, '不支持的识别类型')
    data = file.file.read(12 * 1024 * 1024 + 1)
    if len(data) > 12 * 1024 * 1024:
        raise HTTPException(413, '照片不能超过 12MB')
    content, _ = sanitize_image(data)
    identifier = str(uuid.uuid4())
    path = TEMP / (identifier + '.jpg')
    path.write_bytes(content)
    job = Job(id=identifier, owner_id=user.id, kind='ocr')
    db.add(job)
    db.commit()
    pool.submit(process_ocr, identifier, path, framed, kind)
    return {'id': identifier, 'status': 'queued'}


@router.get('/jobs/{job_id}')
def get_job(job_id: str, user: Account = Depends(current_user), db: Session = Depends(get_db)):
    row = db.get(Job, job_id)
    if not row or row.owner_id != user.id:
        raise HTTPException(404, '任务不存在')
    return {
        'id': row.id,
        'status': row.status,
        'result': json.loads(decrypt(row.result_encrypted)) if row.result_encrypted else None,
        'error': row.error,
    }
