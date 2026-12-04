import enum
from datetime import datetime

from sqlalchemy import Column, DateTime, Enum as SAEnum, ForeignKey, Integer, String
from sqlalchemy.orm import relationship

from app.config import settings
from app.database import Base


class UserRole(str, enum.Enum):
    ADMIN = "admin"
    PROJECT_MANAGER = "project_manager"
    PRODUCTION_MANAGER = "production_manager"
    INSPECTOR = "inspector"
    CONSTRUCTOR = "constructor"
    EXTERNAL = "external"


class UserStatus(str, enum.Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    SUSPENDED = "suspended"


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    username = Column(String(50), unique=True, nullable=False, index=True)
    password_hash = Column(String(255), nullable=False)
    real_name = Column(String(50), nullable=False)
    phone = Column(String(20), nullable=True)
    role = Column(SAEnum(UserRole), default=UserRole.INSPECTOR, nullable=False)
    managed_area_id = Column(Integer, ForeignKey("areas.id"), nullable=True)
    status = Column(SAEnum(UserStatus), default=UserStatus.PENDING, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)

    assigned_tasks = relationship("Task", back_populates="assignee", foreign_keys="Task.assignee_id")
    created_tasks = relationship("Task", back_populates="creator", foreign_keys="Task.creator_id")
    work_permits = relationship("WorkPermit", back_populates="applicant", foreign_keys="WorkPermit.applicant_id")
    managed_area = relationship("Area", back_populates="managed_users")

    @property
    def is_super_admin(self) -> bool:
        return self.role == UserRole.ADMIN and self.username == settings.ADMIN_USERNAME
