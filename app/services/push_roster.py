"""Export only provider identities for the current, approved task workforce."""
import json

from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models.push_enrollment import PushRecipient
from app.models.user import User, UserStatus
from app.services.task_push import PUSH_ROLES


def roster(db: Session) -> list[str]:
    users = db.query(User.id).filter(
        User.role.in_(PUSH_ROLES), User.status == UserStatus.APPROVED,
    ).order_by(User.id).all()
    existing = {record.user_id: record for record in db.query(PushRecipient)}
    active = []
    for (user_id,) in users:
        recipient = existing.get(user_id)
        if recipient is None:
            recipient = PushRecipient(user_id=user_id)
            db.add(recipient)
        active.append(recipient)
    db.flush()
    identities = sorted(record.audience for record in active)
    db.commit()
    return identities


if __name__ == "__main__":
    with SessionLocal() as session:
        print(json.dumps(roster(session)))
