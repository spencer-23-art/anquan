from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.task import Severity


class AIProviderConfigInput(BaseModel):
    id: Optional[str] = None
    name: str = ""
    base_url: str = ""
    api_key: str = ""
    model: str = ""
    enabled: bool = True


class AIProviderConfigOut(BaseModel):
    id: str
    name: str
    base_url: str
    model: str
    enabled: bool = True
    is_active: bool = False
    api_key_masked: Optional[str] = None


class SystemConfigUpdate(BaseModel):
    ai_base_url: Optional[str] = None
    ai_api_key: Optional[str] = None
    ai_model: Optional[str] = None
    active_provider_id: Optional[str] = None
    providers: Optional[list[AIProviderConfigInput]] = None


class SystemConfigOut(BaseModel):
    ai_base_url: Optional[str] = None
    ai_api_key_masked: Optional[str] = None
    ai_model: Optional[str] = None
    active_provider_id: Optional[str] = None
    providers: list[AIProviderConfigOut] = []


class AIRuntimeConfigOut(BaseModel):
    ai_base_url: Optional[str] = None
    ai_model: Optional[str] = None
    active_provider_id: Optional[str] = None
    providers: list[AIProviderConfigOut] = []


class AIChatMessage(BaseModel):
    session_id: Optional[str] = Field(default=None, max_length=64)
    message: str = Field(min_length=1, max_length=12000)
    provider_id: Optional[str] = None
    area_id: Optional[int] = None
    work_point: Optional[str] = None
    process_name: Optional[str] = None


class AIChatResponse(BaseModel):
    session_id: str
    type: str
    content: str


class AICreatePermitData(BaseModel):
    type: str
    end_time: Optional[str] = None
    photo_url: Optional[str] = None
    reason: Optional[str] = None
    description: Optional[str] = None
    covered_by_existing_permit: bool = Field(default=False, exclude=True)
    existing_permit_match: Optional[dict] = Field(default=None, exclude=True)


class ManualAnalysisItem(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    source: Literal["manual"]
    risk_description: str = Field(min_length=1, max_length=1000)
    severity: Severity = Severity.MEDIUM
    inspection_points: str | None = Field(default=None, max_length=1000)
    photo_requirements: str | None = Field(default=None, max_length=1000)
    measure: str | None = Field(default=None, max_length=1000)


class AICreateTaskRequest(BaseModel):
    session_id: str = Field(max_length=64)
    area_id: int
    assignee_id: int
    title: Optional[str] = None
    project_name: Optional[str] = None
    work_point: Optional[str] = None
    process_name: Optional[str] = None
    items: Optional[list[dict]] = []
    permits: Optional[list[AICreatePermitData]] = []

    @field_validator("items")
    @classmethod
    def validate_manual_items(cls, items: list[dict] | None) -> list[dict] | None:
        if items is None:
            return None
        return [
            ManualAnalysisItem.model_validate(item).model_dump(mode="json", exclude_none=True)
            if item.get("source") == "manual" else item
            for item in items
        ]

class AIAnalysisHistoryOut(BaseModel):
    id: int
    session_id: str
    title: str
    area_id: Optional[int] = None
    area_name: Optional[str] = None
    creator_name: Optional[str] = None
    item_count: int = 0
    permit_count: int = 0
    has_manual_items: bool = False
    created_at: datetime
    payload: dict
