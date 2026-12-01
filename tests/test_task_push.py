import time
import unittest
from unittest.mock import patch

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.api import ai_risk, auth, quality, tasks, users
from app.api.deps import get_db, require_admin
from app.database import Base
from app.models.area import Area
from app.models.push_enrollment import PushRecipient, TaskPushDelivery
from app.models.task import Task
from app.models.user import User, UserRole, UserStatus
from app.services.push_roster import roster
from app.services import task_push


class TaskPushTest(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine(
            "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool,
        )
        self.addCleanup(self.engine.dispose)
        Base.metadata.create_all(self.engine)
        self.db = Session(self.engine)
        self.addCleanup(self.db.close)
        self.db.add(Area(id=1, name="Project"))
        self.db.flush()
        self.db.add_all([User(
            id=user_id, username=f"account{user_id}", real_name=f"Name {user_id}",
            password_hash="unused", role=role, status=status, managed_area_id=1,
        ) for user_id, role, status in (
            (1, UserRole.ADMIN, UserStatus.APPROVED),
            (2, UserRole.INSPECTOR, UserStatus.APPROVED),
            (3, UserRole.CONSTRUCTOR, UserStatus.APPROVED),
            (4, UserRole.INSPECTOR, UserStatus.PENDING),
            (5, UserRole.INSPECTOR, UserStatus.APPROVED),
        )])
        self.db.commit()
        self.identities = roster(self.db)
        api = FastAPI()
        for module in (tasks, ai_risk, quality, users):
            api.include_router(module.router)
        api.include_router(auth.router, prefix="/api/auth")
        api.dependency_overrides[get_db] = lambda: self.db
        api.dependency_overrides[require_admin] = lambda: self.db.get(User, 1)
        self.client = TestClient(api)
        self.addCleanup(self.client.close)

    def enqueue(self, path, assignee, kind="safety", valid=True):
        body = {"assignee_id": assignee, "area_id": 1, "title": "Project work"}
        items = [{"risk_description": "Check steel", "severity": "medium"}]
        if path in ("/api/tasks", "/api/tasks/from-ai"):
            body.update(kind=kind, checklist_items=items)
        else:
            body["items"] = items
        if path != "/api/tasks":
            body["session_id"] = "session"
        response = self.client.post(path, json=body)
        if valid:
            self.assertIn(response.status_code, (200, 201), response.text)
            result = response.json()
            return result.get("id", result.get("task_id"))
        self.assertEqual(response.status_code, 422)

    def run_delivery(self, publish):
        with patch.object(task_push, "SessionLocal", lambda: Session(self.engine)), patch.object(
            task_push, "app_key", return_value="fake-unused-fixture",
        ), patch.object(task_push, "push_call", side_effect=publish):
            task_push.deliver_task_pushes()
        self.db.expire_all()

    def test_dispatch_routes_publish_only_to_real_assignees(self):
        self.enqueue("/api/tasks", 3, valid=False)
        self.assertEqual(self.db.query(TaskPushDelivery).count(), 0)
        expected = {
            self.enqueue("/api/tasks", 2): 2,
            self.enqueue("/api/tasks/from-ai", 5): 5,
            self.enqueue("/api/ai/create-task", 2): 2,
            self.enqueue("/api/quality/create-task", 3): 3,
        }
        calls = []
        self.run_delivery(lambda action, payload, key: calls.append(payload))
        self.assertEqual(len(calls), len(expected))
        for item in calls:
            task_id = int(item["click"].split("task=")[1])
            self.assertEqual(item["user"], self.db.get(PushRecipient, expected[task_id]).audience)
            self.assertNotIn("Project work", item["message"])
        self.assertEqual(self.db.query(TaskPushDelivery).count(), 0)

    def test_upstream_failure_keeps_task_and_retries_without_broadcasting(self):
        task_id = self.enqueue("/api/tasks", 2)

        def fail(*_args):
            raise HTTPException(502, "Service temporarily unavailable")

        self.run_delivery(fail)
        delivery = self.db.get(TaskPushDelivery, task_id)
        self.assertIsNotNone(self.db.get(Task, task_id))
        self.assertGreater(delivery.next_attempt, time.time())
        delivery.next_attempt = 0
        self.db.get(User, 2).status = UserStatus.SUSPENDED
        self.db.commit()
        self.run_delivery(lambda *_: self.fail("Suspended user must not receive a notification"))
        self.assertIsNone(self.db.get(TaskPushDelivery, task_id))

    def test_roster_keeps_identity_when_username_changes(self):
        self.assertEqual(len(self.identities), 3)
        self.assertIsNone(self.db.get(PushRecipient, 1))
        self.assertIsNone(self.db.get(PushRecipient, 4))
        self.db.get(User, 2).username = "renamed"
        self.db.commit()
        self.assertEqual(roster(self.db), self.identities)

    def test_new_registered_staff_is_included_after_approval_and_removed_after_suspension(self):
        account = self.client.post("/api/auth/register", json={
            "username": "new_construction", "real_name": "New workforce", "password": "local-qa-only",
        })
        self.assertEqual(account.status_code, 201)
        new_user = account.json()["id"]
        self.assertEqual(roster(self.db), self.identities)
        with patch("app.services.area_scope.settings.ADMIN_USERNAME", "account1"):
            result = self.client.put(f"/api/users/{new_user}/permissions", json={
                "role": "constructor", "managed_area_id": 1, "status": "approved",
            })
            self.assertEqual(result.status_code, 200, result.text)
            self.assertIn(self.db.get(PushRecipient, 2).audience, roster(self.db))
            audience = self.db.get(PushRecipient, new_user).audience
            item = self.enqueue("/api/tasks", new_user, kind="quality")
            delivered = []
            self.run_delivery(lambda _, payload, key: delivered.append(payload["user"]))
            self.assertEqual(delivered, [audience])
            self.assertEqual(self.client.delete(f"/api/users/{new_user}").status_code, 409)
            self.assertEqual(self.client.put(f"/api/users/{new_user}/suspend").status_code, 200)
            self.assertNotIn(audience, roster(self.db))
            self.assertIsNotNone(self.db.get(Task, item))
            self.assertEqual(self.client.delete(f"/api/users/{new_user}").status_code, 409)
