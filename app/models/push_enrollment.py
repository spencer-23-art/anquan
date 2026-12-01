from sqlalchemy import BigInteger, Column, ForeignKey, Integer, String

from app.database import Base


class PushEnrollment(Base):
    __tablename__ = "push_enrollments"

    device_id = Column(String(32), primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    kind = Column(String(7), nullable=False)
    expires = Column(BigInteger, nullable=False)
    key_digest = Column(String(64), nullable=False)
