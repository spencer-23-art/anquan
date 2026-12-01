from secrets import token_hex

from sqlalchemy import BigInteger, Column, ForeignKey, Integer, String

from app.database import Base


class PushEnrollment(Base):
    __tablename__ = "push_enrollments"

    device_id = Column(String(32), primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    kind = Column(String(7), nullable=False)
    expires = Column(BigInteger, nullable=False)
    key_digest = Column(String(64), nullable=False)


class PushRecipient(Base):
    __tablename__ = "push_recipients"

    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    audience = Column(String(40), nullable=False, unique=True, default=lambda: "staff_" + token_hex(16))


class TaskPushDelivery(Base):
    __tablename__ = "task_push_deliveries"

    task_id = Column(Integer, ForeignKey("tasks.id", ondelete="CASCADE"), primary_key=True)
    assignee_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    next_attempt = Column(BigInteger, nullable=False, index=True)
    expires_at = Column(BigInteger, nullable=False)
