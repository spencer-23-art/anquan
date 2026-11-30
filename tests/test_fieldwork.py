import unittest
from types import SimpleNamespace

from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

import app.models
from app.api.tasks import refresh_task_status
from app.database import Base
from app.models.area import Area
from app.models.task import CheckItemStatus, ChecklistItem, Task, TaskKind, TaskStatus
from app.models.user import User, UserRole, UserStatus
from app.services.task_assignment import require_assignable, require_task_operator


class FieldworkTest(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://")
        Base.metadata.create_all(self.engine)
        self.db = Session(self.engine, autoflush=False)
        self.db.add_all([
            Area(id=1, name="Project A"), Area(id=2, name="Zone A", parent_id=1),
            Area(id=3, name="Project B"), Area(id=4, name="Archived", is_active=False),
            Area(id=5, name="Child of archive", parent_id=4),
        ])
        self.db.flush()
        for identifier, role, area, status in [
            (11, UserRole.INSPECTOR, 1, UserStatus.APPROVED),
            (12, UserRole.CONSTRUCTOR, 1, UserStatus.APPROVED),
            (13, UserRole.CONSTRUCTOR, 3, UserStatus.APPROVED),
            (14, UserRole.INSPECTOR, None, UserStatus.APPROVED),
            (15, UserRole.CONSTRUCTOR, 1, UserStatus.SUSPENDED),
        ]:
            self.db.add(User(id=identifier, username=f"user{identifier}", real_name="Employee",
                             password_hash="unused", role=role, managed_area_id=area, status=status))
        self.db.commit()

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def test_assignment_post_and_area(self):
        self.assertEqual(require_assignable(self.db, 11, 2, TaskKind.SAFETY).id, 11)
        self.assertEqual(require_assignable(self.db, 12, 2, TaskKind.QUALITY).id, 12)
        for user, area, kind in [
            (12, 2, TaskKind.SAFETY), (11, 2, TaskKind.QUALITY), (13, 2, TaskKind.QUALITY),
            (14, 2, TaskKind.SAFETY), (15, 2, TaskKind.QUALITY), (11, 5, TaskKind.SAFETY),
        ]:
            with self.subTest(user=user, area=area), self.assertRaises(HTTPException) as error:
                require_assignable(self.db, user, area, kind)
            self.assertEqual(error.exception.status_code, 422)

    def test_execution_and_legacy(self):
        user = self.db.get(User, 12)
        require_task_operator(SimpleNamespace(assignee_id=12, kind="quality"), user)
        require_task_operator(SimpleNamespace(assignee_id=12, kind="legacy"), user)
        for owner, kind, permit in [(11, "quality", False), (12, "safety", False), (12, "quality", True)]:
            with self.assertRaises(HTTPException) as error:
                require_task_operator(SimpleNamespace(assignee_id=owner, kind=kind), user, permit=permit)
            self.assertEqual(error.exception.status_code, 403)

    def test_required_permit_still_blocks_completion(self):
        task = Task(title="Inspection", area_id=2, assignee_id=11, creator_id=11,
                    kind="safety", required_permits='[{"permit_id": null, "photo_url": null}]')
        self.db.add(task)
        self.db.flush()
        self.db.add(ChecklistItem(task_id=task.id, risk_description="Check", status=CheckItemStatus.CHECKED))
        refresh_task_status(self.db, task)
        self.assertEqual(task.status, TaskStatus.IN_PROGRESS)
        task.required_permits = '[{"permit_id": 1, "photo_url": "evidence.jpg"}]'
        refresh_task_status(self.db, task)
        self.assertEqual(task.status, TaskStatus.COMPLETED)
