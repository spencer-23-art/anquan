from datetime import datetime
from typing import Literal
from pydantic import BaseModel, Field, field_validator


class LoginInput(BaseModel):
    username: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=1, max_length=200)
    remember_me: bool = False


class SetupInput(LoginInput):
    name: str = Field(min_length=1, max_length=80)
    project_name: str = Field(min_length=1, max_length=160)


class PersonInput(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    id_card: str = Field(min_length=18, max_length=18)
    nation: str = Field(default='汉', max_length=30)
    phone: str = Field(default='', max_length=30)
    address: str = Field(default='', max_length=300)
    education: str = Field(default='', max_length=60)
    region: str = Field(default='', max_length=100)
    remark: str = Field(default='', max_length=2000)
    emergency_contact: str = Field(default='', max_length=100)
    emergency_phone: str = Field(default='', max_length=30)
    company_id: int | None = None
    team_id: int | None = None
    area_id: int | None = None
    job: str = Field(default='普工', min_length=1, max_length=80)
    photo_id: str | None = None
    id_asset_id: str | None = None
    medical_asset_id: str | None = None

    @field_validator('name', 'job', 'id_card', mode='before')
    @classmethod
    def strip_value(cls, value):
        return value.strip() if isinstance(value, str) else value


class CourseInput(BaseModel):
    title: str = Field(min_length=2, max_length=160)
    level: int = Field(ge=1, le=3)
    content: str = Field(min_length=10, max_length=100000)
    minutes: int = Field(default=10, ge=1, le=480)
    video_id: str | None = None
    published: bool = False


class EventInput(BaseModel):
    title: str = Field(min_length=2, max_length=160)
    level: int = Field(ge=1, le=3)
    trainer: str = Field(min_length=1, max_length=80)
    location: str = Field(min_length=1, max_length=160)
    starts_at: datetime
    minutes: int = Field(ge=1, le=480)
    content: str = Field(min_length=5, max_length=20000)
    enrollment_ids: list[int] = Field(default_factory=list, max_length=5000)
    area_id: int | None = None


class QuestionInput(BaseModel):
    level: int = Field(ge=1, le=3)
    kind: Literal['single', 'multiple', 'judge', 'blank'] = 'single'
    prompt: str = Field(min_length=2, max_length=5000)
    options: list[str] = Field(default_factory=list, max_length=8)
    answer: str = Field(min_length=1, max_length=1000)
    explanation: str = Field(default='', max_length=5000)


class ExamStartInput(BaseModel):
    enrollment_id: int
    level: int = Field(ge=1, le=3)


class AnswerInput(BaseModel):
    answers: dict[str, str] = Field(max_length=500)
    paper_version: str | None = Field(default=None, max_length=64)
    current_index: int | None = Field(default=None, ge=0)
    save_revision: int | None = Field(default=None, gt=0)


class ProjectInput(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    company: str = Field(default='', max_length=160)
    address: str = Field(default='', max_length=300)
    safety_contact: str = Field(default='', max_length=100)
    passing_score: int = Field(ge=1, le=100)
    exam_minutes: int = Field(ge=1, le=180)
    question_count: int = Field(ge=1, le=200)
