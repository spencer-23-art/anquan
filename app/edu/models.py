from datetime import datetime
from sqlalchemy import String, Text, Integer, ForeignKey, DateTime, Boolean, JSON, UniqueConstraint, Index, text
from sqlalchemy.orm import Mapped, mapped_column
from .db import Base, now


class Project(Base):
    __tablename__ = 'projects'
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(160), default='当前工地')
    company: Mapped[str] = mapped_column(String(160), default='')
    address: Mapped[str] = mapped_column(String(300), default='')
    safety_contact: Mapped[str] = mapped_column(String(100), default='')
    passing_score: Mapped[int] = mapped_column(default=90)
    exam_minutes: Mapped[int] = mapped_column(default=30)
    question_count: Mapped[int] = mapped_column(default=20)


class Organization(Base):
    __tablename__ = 'organizations'
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey('projects.id'), default=1)
    name: Mapped[str] = mapped_column(String(160))
    kind: Mapped[str] = mapped_column(String(16), default='company')
    parent_id: Mapped[int | None] = mapped_column(ForeignKey('organizations.id'))
    __table_args__ = (UniqueConstraint('project_id', 'kind', 'name'),)


class Account(Base):
    __tablename__ = 'accounts'
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(80), unique=True)
    name: Mapped[str] = mapped_column(String(80))
    password_hash: Mapped[str] = mapped_column(Text, default='')
    role: Mapped[str] = mapped_column(String(16), default='safety')
    person_id: Mapped[int | None] = mapped_column(ForeignKey('people.id'))
    team_id: Mapped[int | None] = mapped_column(ForeignKey('organizations.id'))
    active: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(default=now)


class AuthSession(Base):
    __tablename__ = 'auth_sessions'
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey('accounts.id'))
    csrf: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime]


class Person(Base):
    __tablename__ = 'people'
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80))
    id_encrypted: Mapped[str] = mapped_column(Text)
    id_hash: Mapped[str] = mapped_column(String(64), unique=True)
    id_suffix: Mapped[str] = mapped_column(String(6))
    nation: Mapped[str] = mapped_column(String(30), default='汉')
    gender: Mapped[str] = mapped_column(String(8), default='')
    birth_date: Mapped[str] = mapped_column(String(10), default='')
    phone_encrypted: Mapped[str] = mapped_column(Text, default='')
    address_encrypted: Mapped[str] = mapped_column(Text, default='')
    education: Mapped[str] = mapped_column(String(60), default='')
    region: Mapped[str] = mapped_column(String(100), default='')
    remark: Mapped[str] = mapped_column(Text, default='')
    emergency_contact: Mapped[str] = mapped_column(String(100), default='')
    emergency_phone_encrypted: Mapped[str] = mapped_column(Text, default='')
    review_status: Mapped[str] = mapped_column(String(20), default='pending')
    photo_id: Mapped[str | None] = mapped_column(String(36))
    id_asset_id: Mapped[str | None] = mapped_column(String(36))
    medical_asset_id: Mapped[str | None] = mapped_column(String(36))
    created_at: Mapped[datetime] = mapped_column(default=now)
    updated_at: Mapped[datetime] = mapped_column(default=now)


class Enrollment(Base):
    __tablename__ = 'enrollments'
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey('projects.id'), default=1)
    person_id: Mapped[int] = mapped_column(ForeignKey('people.id'), index=True)
    company_id: Mapped[int | None] = mapped_column(ForeignKey('organizations.id'))
    team_id: Mapped[int | None] = mapped_column(ForeignKey('organizations.id'))
    area_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    job: Mapped[str] = mapped_column(String(80), default='普工')
    status: Mapped[str] = mapped_column(String(16), default='active')
    entered_at: Mapped[datetime] = mapped_column(default=now)
    exited_at: Mapped[datetime | None]
    source: Mapped[str] = mapped_column(String(30), default='manual')
    __table_args__ = (Index('uq_one_active_enrollment', 'project_id', 'person_id', unique=True, sqlite_where=text("status = 'active'"), postgresql_where=text("status = 'active'")),)


class Asset(Base):
    __tablename__ = 'assets'
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    name: Mapped[str] = mapped_column(String(240))
    path: Mapped[str] = mapped_column(String(300))
    mime: Mapped[str] = mapped_column(String(100))
    kind: Mapped[str] = mapped_column(String(40), default='attachment')
    owner_id: Mapped[int | None] = mapped_column(ForeignKey('accounts.id'))
    person_id: Mapped[int | None] = mapped_column(ForeignKey('people.id'))
    area_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    size: Mapped[int] = mapped_column(default=0)
    created_at: Mapped[datetime] = mapped_column(default=now)


class Certificate(Base):
    __tablename__ = 'certificates'
    id: Mapped[int] = mapped_column(primary_key=True)
    person_id: Mapped[int] = mapped_column(ForeignKey('people.id'))
    name: Mapped[str] = mapped_column(String(120))
    number: Mapped[str] = mapped_column(String(100), default='')
    expires_on: Mapped[str] = mapped_column(String(10), default='')
    asset_id: Mapped[str | None] = mapped_column(ForeignKey('assets.id'))


class Course(Base):
    __tablename__ = 'courses'
    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(160))
    level: Mapped[int] = mapped_column(default=1)
    content: Mapped[str] = mapped_column(Text, default='')
    minutes: Mapped[int] = mapped_column(default=10)
    video_id: Mapped[str | None] = mapped_column(ForeignKey('assets.id'))
    published: Mapped[bool] = mapped_column(default=False)
    revision: Mapped[int] = mapped_column(default=1)
    created_at: Mapped[datetime] = mapped_column(default=now)


class TrainingEvent(Base):
    __tablename__ = 'training_events'
    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(160))
    level: Mapped[int] = mapped_column(default=1)
    trainer: Mapped[str] = mapped_column(String(80))
    location: Mapped[str] = mapped_column(String(160), default='现场会议室')
    starts_at: Mapped[datetime]
    minutes: Mapped[int] = mapped_column(default=30)
    content: Mapped[str] = mapped_column(Text, default='')
    status: Mapped[str] = mapped_column(String(20), default='scheduled')
    proof_ids: Mapped[list] = mapped_column(JSON, default=list)
    area_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)


class Attendance(Base):
    __tablename__ = 'attendance'
    id: Mapped[int] = mapped_column(primary_key=True)
    event_id: Mapped[int] = mapped_column(ForeignKey('training_events.id'))
    enrollment_id: Mapped[int] = mapped_column(ForeignKey('enrollments.id'))
    checked_in_at: Mapped[datetime | None]
    completed_at: Mapped[datetime | None]
    __table_args__ = (UniqueConstraint('event_id', 'enrollment_id'),)


class Education(Base):
    __tablename__ = 'education'
    id: Mapped[int] = mapped_column(primary_key=True)
    enrollment_id: Mapped[int] = mapped_column(ForeignKey('enrollments.id'))
    level: Mapped[int]
    title: Mapped[str] = mapped_column(String(160))
    method: Mapped[str] = mapped_column(String(20))
    minutes: Mapped[int]
    source_type: Mapped[str] = mapped_column(String(20))
    source_id: Mapped[int]
    snapshot: Mapped[dict] = mapped_column(JSON, default=dict)
    completed_at: Mapped[datetime] = mapped_column(default=now)
    __table_args__ = (UniqueConstraint('enrollment_id', 'source_type', 'source_id'),)


class Study(Base):
    __tablename__ = 'studies'
    id: Mapped[int] = mapped_column(primary_key=True)
    enrollment_id: Mapped[int] = mapped_column(ForeignKey('enrollments.id'))
    course_id: Mapped[int] = mapped_column(ForeignKey('courses.id'))
    revision: Mapped[int]
    active_seconds: Mapped[int] = mapped_column(default=0)
    last_ping: Mapped[datetime] = mapped_column(default=now)
    completed: Mapped[bool] = mapped_column(default=False)
    __table_args__ = (UniqueConstraint('enrollment_id', 'course_id', 'revision'),)


class LevelVideo(Base):
    __tablename__ = 'level_videos'
    level: Mapped[int] = mapped_column(primary_key=True)
    course_id: Mapped[int] = mapped_column(ForeignKey('courses.id'))


class VideoEnd(Base):
    __tablename__ = 'video_ends'
    study_id: Mapped[int] = mapped_column(ForeignKey('studies.id'), primary_key=True)
    duration: Mapped[float]
    completed_at: Mapped[datetime] = mapped_column(default=now)


class Question(Base):
    __tablename__ = 'questions'
    id: Mapped[int] = mapped_column(primary_key=True)
    level: Mapped[int]
    kind: Mapped[str] = mapped_column(String(20), default='single')
    prompt: Mapped[str] = mapped_column(Text)
    options: Mapped[list] = mapped_column(JSON, default=list)
    answer: Mapped[str] = mapped_column(Text)
    explanation: Mapped[str] = mapped_column(Text, default='')
    active: Mapped[bool] = mapped_column(default=True)
    source: Mapped[str] = mapped_column(String(80), default='manual')
    fingerprint: Mapped[str] = mapped_column(String(64), unique=True)


class Attempt(Base):
    __tablename__ = 'attempts'
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    enrollment_id: Mapped[int] = mapped_column(ForeignKey('enrollments.id'), index=True)
    level: Mapped[int]
    status: Mapped[str] = mapped_column(String(20), default='active')
    started_at: Mapped[datetime] = mapped_column(default=now)
    expires_at: Mapped[datetime]
    submitted_at: Mapped[datetime | None]
    questions: Mapped[list] = mapped_column(JSON)
    answers: Mapped[dict] = mapped_column(JSON, default=dict)
    current_index: Mapped[int | None] = mapped_column(Integer, default=0)
    progress_revision: Mapped[int] = mapped_column(Integer, default=0, server_default='0')
    score: Mapped[int | None]
    passing_score: Mapped[int]
    passed: Mapped[bool] = mapped_column(default=False)
    person_snapshot: Mapped[dict] = mapped_column(JSON, default=dict)
    __table_args__ = (Index('uq_one_active_attempt', 'enrollment_id', 'level', unique=True, sqlite_where=text("status = 'active'"), postgresql_where=text("status = 'active'")),)


class Signature(Base):
    __tablename__ = 'signatures'
    id: Mapped[int] = mapped_column(primary_key=True)
    enrollment_id: Mapped[int] = mapped_column(ForeignKey('enrollments.id'))
    level: Mapped[int]
    asset_id: Mapped[str] = mapped_column(ForeignKey('assets.id'))
    signed_at: Mapped[datetime] = mapped_column(default=now)
    signer_id: Mapped[int] = mapped_column(ForeignKey('accounts.id'))
    confirmed_by: Mapped[int | None] = mapped_column(ForeignKey('accounts.id'))
    confirmed_at: Mapped[datetime | None]
    __table_args__ = (UniqueConstraint('enrollment_id', 'level'),)


class Invitation(Base):
    __tablename__ = 'invitations'
    id: Mapped[int] = mapped_column(primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    kind: Mapped[str] = mapped_column(String(20))
    team_id: Mapped[int | None] = mapped_column(ForeignKey('organizations.id'))
    person_id: Mapped[int | None] = mapped_column(ForeignKey('people.id'))
    event_id: Mapped[int | None] = mapped_column(ForeignKey('training_events.id'))
    area_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    expires_at: Mapped[datetime]
    used: Mapped[bool] = mapped_column(default=False)


class Job(Base):
    __tablename__ = 'jobs'
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey('accounts.id'))
    kind: Mapped[str] = mapped_column(String(30))
    status: Mapped[str] = mapped_column(String(20), default='queued')
    result_encrypted: Mapped[str] = mapped_column(Text, default='')
    error: Mapped[str] = mapped_column(Text, default='')
    created_at: Mapped[datetime] = mapped_column(default=now)


class LegacyRecord(Base):
    __tablename__ = 'legacy_records'
    id: Mapped[int] = mapped_column(primary_key=True)
    source_key: Mapped[str] = mapped_column(String(150), unique=True)
    source_table: Mapped[str] = mapped_column(String(40))
    source_id: Mapped[str] = mapped_column(String(30))
    person_id: Mapped[int | None] = mapped_column(ForeignKey('people.id'))
    enrollment_id: Mapped[int | None] = mapped_column(ForeignKey('enrollments.id'))
    data_encrypted: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(default=now)


class LegacyExam(Base):
    __tablename__ = 'legacy_exams'
    id: Mapped[int] = mapped_column(primary_key=True)
    source_key: Mapped[str] = mapped_column(String(150), unique=True)
    person_id: Mapped[int | None] = mapped_column(ForeignKey('people.id'))
    level: Mapped[int] = mapped_column(default=0)
    name: Mapped[str] = mapped_column(String(80))
    company: Mapped[str] = mapped_column(String(160), default='')
    score: Mapped[int]
    occurred_at: Mapped[str] = mapped_column(String(40), default='')
    data_encrypted: Mapped[str] = mapped_column(Text)


class Audit(Base):
    __tablename__ = 'audit_log'
    id: Mapped[int] = mapped_column(primary_key=True)
    actor_id: Mapped[int | None] = mapped_column(ForeignKey('accounts.id'))
    action: Mapped[str] = mapped_column(String(80))
    entity: Mapped[str] = mapped_column(String(80), default='')
    message: Mapped[str] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(default=now)


class Archive(Base):
    __tablename__ = 'archives'
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    asset_id: Mapped[str] = mapped_column(ForeignKey('assets.id'))
    kind: Mapped[str] = mapped_column(String(30))
    area_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    snapshot_encrypted: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(default=now)
