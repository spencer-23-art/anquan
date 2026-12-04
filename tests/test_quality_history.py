import unittest
from datetime import datetime, timedelta

import app.models
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.api.ai_risk import _save_analysis_history, get_ai_analysis_history, list_ai_analysis_history
from app.api.quality import _save_quality_history, get_quality_analysis_history, list_quality_analysis_history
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
                User(id=1, username="pm_manager", real_name="Manager", role=UserRole.PROJECT_MANAGER,
                     status=UserStatus.APPROVED, managed_area_id=1, password_hash="unused"),
                User(id=2, username="secondary_admin", real_name="Admin", role=UserRole.ADMIN,
                     status=UserStatus.APPROVED, managed_area_id=1, password_hash="unused"),
            ])
            for history_id, area_id, age, module in [(1, 1, 1, "quality"), (2, 2, 1, "quality"),
                                                       (3, 1, 31, "quality"), (4, 1, 1, "risk")]:
                db.add(AIAnalysisHistory(
                    id=history_id, area_id=area_id, creator_id=1, title="Check surfaces",
                    module=module, ai_session_id="fixture",
                    created_at=datetime.now() - timedelta(days=age),
                    payload='{"items": [{"risk_description": "Check joints"}]}',
                ))
            db.commit()
            manager = db.get(User, 1)
            summaries = list_quality_analysis_history(db=db, current_user=manager, include_payload=False)
            self.assertEqual([(entry.id, entry.item_count, entry.payload) for entry in summaries],
                             [(1, 1, {}), (3, 1, {})])
            self.assertEqual(db.query(AIAnalysisHistory).count(), 4)
            detail = get_quality_analysis_history(1, db=db, current_user=manager)
            self.assertEqual(detail.payload["items"][0]["risk_description"], "Check joints")
            self.assertEqual(get_quality_analysis_history(3, db=db, current_user=manager).id, 3)
            for history_id in (2, 4):
                with self.assertRaises(HTTPException) as error:
                    get_quality_analysis_history(history_id, db=db, current_user=manager)
                self.assertEqual(error.exception.status_code, 404)

            secondary_admin = db.get(User, 2)
            admin_summaries = list_quality_analysis_history(db=db, current_user=secondary_admin, include_payload=False)
            self.assertEqual([entry.id for entry in admin_summaries], [2, 1, 3])

    def test_search_reaches_the_entire_archive_and_keeps_scope(self):
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        Base.metadata.create_all(engine)
        now = datetime.now()
        with Session(engine) as db:
            db.add_all([
                Area(id=1, name="西区项目"),
                Area(id=2, name="塔下厂房", parent_id=1),
                Area(id=3, name="东区厂房"),
                User(id=1, username="manager", real_name="Manager", role=UserRole.PROJECT_MANAGER,
                     status=UserStatus.APPROVED, managed_area_id=1, password_hash="unused"),
            ])
            db.commit()
            manager = db.get(User, 1)
            for module, save, list_history, detail in (
                ("risk", _save_analysis_history, list_ai_analysis_history, get_ai_analysis_history),
                ("quality", _save_quality_history, list_quality_analysis_history, get_quality_analysis_history),
            ):
                with self.subTest(module=module):
                    db.add_all([
                        AIAnalysisHistory(area_id=1, creator_id=1, title="新记录", module=module,
                                          ai_session_id=str(i), created_at=now, payload="{}")
                        for i in range(205)
                    ])
                    sample = '{"items": [{"risk_description": "旧隐患 100% 检查"}], "work_point": "梁柱交接处"}'
                    old = AIAnalysisHistory(area_id=2, creator_id=1, title="旧检查记录", module=module,
                                            ai_session_id="archive", created_at=now - timedelta(days=730), payload=sample)
                    db.add_all([
                        old,
                        AIAnalysisHistory(area_id=3, creator_id=1, title="不可见", module=module,
                                          ai_session_id="other", created_at=now, payload=sample),
                    ])
                    db.flush()
                    save(db, session_id="fresh", area_id=1, creator_id=1, payload={"items": []})
                    db.commit()
                    params = {"db": db, "current_user": manager, "include_payload": False}
                    page = list_history(limit=6, **params)
                    next_page = list_history(limit=6, offset=6, **params)
                    self.assertEqual(len(page), 6)
                    self.assertEqual(len(next_page), 6)
                    self.assertTrue({row.id for row in page}.isdisjoint(row.id for row in next_page))
                    self.assertNotIn(old.id, {row.id for row in list_history(**params)})
                    for keyword in ("旧检查记录", "塔下厂房", "旧隐患", "梁柱交接处", "100%", "%"):
                        results = list_history(q=keyword, **params)
                        self.assertEqual([record.id for record in results], [old.id])
                    self.assertIn(old.id, [row.id for row in list_history(q="西区项目", offset=206, **params)])
                    self.assertEqual(detail(old.id, db=db, current_user=manager).payload["work_point"], "梁柱交接处")
