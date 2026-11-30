import unittest
from datetime import timedelta

import app.models
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.api.quality import get_quality_analysis_history, list_quality_analysis_history, local_now
from app.database import Base
from app.models.ai_analysis_history import AIAnalysisHistory
from app.models.area import Area
from app.models.user import User, UserRole, UserStatus


class QualityHistoryTest(unittest.TestCase):
    def test_summaries_and_scoped_detail(self):
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        Base.metadata.create_all(engine)
        with Session(engine) as db:
            db.add_all([
                Area(id=1, name="Project 1"),
                Area(id=2, name="Project 2"),
                User(id=1, username="area_admin", real_name="Manager", role=UserRole.ADMIN,
                     status=UserStatus.APPROVED, managed_area_id=1, password_hash="unused"),
            ])
            for history_id, area_id, age, module in [(1, 1, 1, "quality"), (2, 2, 1, "quality"),
                                                       (3, 1, 31, "quality"), (4, 1, 1, "risk")]:
                db.add(AIAnalysisHistory(
                    id=history_id, area_id=area_id, creator_id=1, title="Check surfaces",
                    module=module, ai_session_id="fixture",
                    created_at=local_now() - timedelta(days=age),
                    payload='{"items": [{"risk_description": "Check joints"}]}',
                ))
            db.commit()
            manager = db.get(User, 1)
            summaries = list_quality_analysis_history(db=db, current_user=manager, include_payload=False)
            self.assertEqual([(entry.id, entry.item_count, entry.payload) for entry in summaries],
                             [(1, 1, {})])
            self.assertEqual(db.query(AIAnalysisHistory).count(), 4)
            detail = get_quality_analysis_history(1, db=db, current_user=manager)
            self.assertEqual(detail.payload["items"][0]["risk_description"], "Check joints")
            for history_id in (2, 3, 4):
                with self.assertRaises(HTTPException) as error:
                    get_quality_analysis_history(history_id, db=db, current_user=manager)
                self.assertEqual(error.exception.status_code, 404)
