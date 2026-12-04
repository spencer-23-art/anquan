from sqlalchemy import or_
from sqlalchemy.orm import Session, joinedload

from app.models.ai_analysis_history import AIAnalysisHistory
from app.models.area import Area
from app.models.user import User
from app.services.area_scope import ensure_area_access, managed_area_ids


def search_analysis_history(
    db: Session,
    user: User,
    *,
    module: str,
    area_id: int | None,
    keyword: str,
    offset: int,
    limit: int,
) -> list[AIAnalysisHistory]:
    history = AIAnalysisHistory
    query = db.query(history).options(joinedload(history.area), joinedload(history.creator))
    query = query.filter(history.module == module)
    if area_id is not None:
        ensure_area_access(db, user, area_id)
        query = query.filter(history.area_id == area_id)
    else:
        allowed_ids = managed_area_ids(db, user)
        if allowed_ids is not None:
            query = query.filter(history.area_id.in_(allowed_ids))

    term = keyword.strip()[:100]
    if term:
        query = query.filter(or_(
            history.title.icontains(term, autoescape=True),
            history.payload.icontains(term, autoescape=True),
            history.area.has(or_(
                Area.name.icontains(term, autoescape=True),
                Area.parent.has(Area.name.icontains(term, autoescape=True)),
            )),
        ))
    return (
        query.order_by(history.created_at.desc(), history.id.desc())
        .offset(max(0, offset))
        .limit(max(1, min(limit, 200)))
        .all()
    )
