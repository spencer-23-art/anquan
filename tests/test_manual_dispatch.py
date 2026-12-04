import unittest
from unittest.mock import patch

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

import app.models  # noqa: F401
from app.api import ai_risk, quality
from app.database import Base
from app.models.ai_analysis_history import AIAnalysisHistory
from app.models.area import Area
from app.models.task import Task
from app.models.user import User, UserRole, UserStatus
from app.schemas.system_config import AICreateTaskRequest


class ManualDispatchTest(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        Base.metadata.create_all(engine)
        self.db = Session(engine)
        self.addCleanup(self.db.close)
        self.db.add_all([Area(id=1, name="First site"), Area(id=2, name="Second site")])
        for user_id, role, area_id in (
            (1, UserRole.PROJECT_MANAGER, 1),
            (2, UserRole.INSPECTOR, 1),
            (3, UserRole.CONSTRUCTOR, 1),
            (4, UserRole.PROJECT_MANAGER, 2),
        ):
            self.db.add(User(id=user_id, username=f"user{user_id}", real_name=f"Person {user_id}",
                             password_hash="unused", role=role, status=UserStatus.APPROVED,
                             managed_area_id=area_id))
        self.db.commit()
        self.manager = self.db.get(User, 1)

    def draft(self, assignee, **updates):
        return AICreateTaskRequest.model_validate({
            "session_id": "", "area_id": 1, "assignee_id": assignee, "title": "Beam checks",
            "work_point": "Beam B", "process_name": "Structure",
            "items": [{"source": "manual", "risk_description": "  Check the joints  ",
                       "severity": "high", "measure": "Repair damaged joints"}],
            **updates,
        })

    def test_safety_manual_dispatch_without_ai_is_reloadable(self):
        with patch.object(ai_risk.risk_inquiry, "get_last_checklist") as get_checklist:
            result = ai_risk.create_task_from_ai(self.draft(2), self.db, self.manager)
            get_checklist.assert_not_called()
        task = self.db.get(Task, result["task_id"])
        self.assertTrue(task.ai_session_id.startswith("manual-"))
        self.assertEqual(task.checklist_items[0].risk_description, "Check the joints")
        with patch.object(ai_risk, "_filter_permits_by_area_validity") as match_permits:
            records = ai_risk.list_ai_analysis_history(
                area_id=1, include_payload=False, db=self.db, current_user=self.manager,
            )
            self.assertEqual(len(records), 1)
            self.assertTrue(records[0].has_manual_items)
            self.assertEqual(records[0].payload, {})
            match_permits.assert_not_called()
        detail = ai_risk.get_ai_analysis_history(records[0].id, self.db, self.manager)
        self.assertEqual(detail.payload["work_point"], "Beam B")
        self.assertEqual(detail.payload["process_name"], "Structure")
        self.assertEqual(detail.payload["items"][0]["source"], "manual")
        with self.assertRaises(HTTPException) as denied:
            ai_risk.get_ai_analysis_history(records[0].id, self.db, self.db.get(User, 4))
        self.assertEqual(denied.exception.status_code, 403)
        replay = self.draft(2, session_id=detail.session_id, items=detail.payload["items"])
        self.assertNotEqual(ai_risk.create_task_from_ai(replay, self.db, self.manager)["task_id"], task.id)

    def test_quality_mixed_batch_keeps_only_sent_items_and_no_permits(self):
        payload = self.draft(3, session_id="quality-ai").model_dump()
        payload["items"].insert(0, {"risk_description": "AI check", "severity": "medium"})
        result = quality.create_task_from_quality_ai(AICreateTaskRequest(**payload), self.db, self.manager)
        task = self.db.get(Task, result["task_id"])
        self.assertEqual(task.required_permits, "[]")
        summaries = quality.list_quality_analysis_history(db=self.db, current_user=self.manager, include_payload=False)
        self.assertEqual([(row.item_count, row.has_manual_items) for row in summaries], [(2, True)])
        detail = quality.get_quality_analysis_history(summaries[0].id, self.db, self.manager)
        self.assertEqual([item["risk_description"] for item in detail.payload["items"]], ["AI check", "Check the joints"])
        self.assertEqual(detail.payload["permits"], [])
        self.assertEqual(ai_risk.list_ai_analysis_history(db=self.db, current_user=self.manager), [])

    def test_failed_dispatch_and_ai_only_batches_do_not_create_manual_history(self):
        with self.assertRaises(ValidationError):
            self.draft(2, items=[{"source": "manual", "risk_description": "   "}])
        with self.assertRaises(HTTPException):
            ai_risk.create_task_from_ai(self.draft(3), self.db, self.manager)
        self.assertEqual(self.db.query(Task).count(), 0)
        self.assertEqual(self.db.query(AIAnalysisHistory).count(), 0)
        ai_risk.create_task_from_ai(
            self.draft(2, session_id="ai-only", items=[{"risk_description": "AI check"}]), self.db, self.manager,
        )
        self.assertEqual(self.db.query(AIAnalysisHistory).count(), 0)
