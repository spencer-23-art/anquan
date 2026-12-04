import unittest
from io import BytesIO
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.api.deps import get_current_user, get_db
from app.api.tasks import router
from app.database import Base
from app.models.area import Area
from app.models.task import ChecklistItem, Task
from app.models.user import User, UserRole, UserStatus


class ChecklistNoteTest(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        self.addCleanup(engine.dispose)
        Base.metadata.create_all(engine)
        with Session(engine) as db:
            db.add(Area(id=1, name="Example site"))
            db.add_all([User(
                id=user_id, username=f"account{user_id}", real_name=f"Person {user_id}",
                password_hash="not used", role=role, status=UserStatus.APPROVED, managed_area_id=1,
            ) for user_id, role in (
                (1, UserRole.ADMIN), (2, UserRole.INSPECTOR), (3, UserRole.CONSTRUCTOR), (4, UserRole.INSPECTOR),
            )])
            db.flush()
            db.add_all([Task(id=task_id, title="Example task", area_id=1, creator_id=1,
                             assignee_id=assignee, kind=kind)
                        for task_id, assignee, kind in ((12, 2, "safety"), (13, 3, "quality"))])
            db.flush()
            db.add_all([ChecklistItem(id=task_id + 100, task_id=task_id, risk_description="Example item")
                        for task_id in (12, 13)])
            db.commit()

        def session():
            with Session(engine) as db:
                yield db

        def current_account():
            with Session(engine) as db:
                return db.get(User, self.actor)

        api = FastAPI()
        api.include_router(router)
        api.dependency_overrides[get_db] = session
        api.dependency_overrides[get_current_user] = current_account
        self.client = TestClient(api)
        self.addCleanup(self.client.close)
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        settings = patch("app.api.tasks.settings.UPLOAD_DIR", directory.name)
        settings.start()
        self.addCleanup(settings.stop)

    @staticmethod
    def item_url(task_id):
        return f"/api/tasks/{task_id}/items/{task_id + 100}"

    def test_assignees_can_save_a_note_without_a_photo(self):
        for actor, task_id in ((2, 12), (3, 13)):
            self.actor = actor
            with self.subTest(actor=actor):
                path = self.item_url(task_id)
                note = "Equipment is running.\nTake a photo after shutdown."
                result = self.client.put(path + "/note", json={"note": f"  {note}  "})
                self.assertEqual(result.status_code, 200, result.text)
                item = result.json()
                self.assertEqual(item["note"], note)
                self.assertIsNone(item["photo_url"])
                self.assertIsNone(item["checked_at"])
                self.assertEqual(item["status"], "pending")
                self.assertEqual(self.client.post(path + "/check", data={"note": note}).status_code, 422)
                self.actor = 1
                task = self.client.get(f"/api/tasks/{task_id}").json()
                self.assertEqual(task["checklist_items"][0]["note"], note)
                self.assertEqual(task["status"], "pending")

    def test_photo_upload_preserves_note_and_executor_can_edit_or_clear_it(self):
        self.actor = 2
        path = self.item_url(12)
        self.assertEqual(self.client.put(path + "/note", json={"note": "Waiting for safe access"}).status_code, 200)
        buffer = BytesIO()
        Image.new("RGB", (2, 2)).save(buffer, "PNG")
        upload = self.client.post(path + "/check", data={"note": ""},
                                  files={"photo": ("inspection.png", buffer.getvalue(), "image/png")})
        self.assertEqual(upload.status_code, 200, upload.text)
        task = self.client.get("/api/tasks/12").json()
        self.assertEqual(task["status"], "completed")
        prior = task["checklist_items"][0]
        self.assertEqual(prior["note"], "Waiting for safe access")
        amended = self.client.put(path + "/note", json={"note": "Access restored"}).json()
        self.assertEqual(amended["note"], "Access restored")
        self.assertEqual(amended["photo_url"], prior["photo_url"])
        self.assertEqual(amended["checked_at"], prior["checked_at"])
        cleared = self.client.put(path + "/note", json={"note": " "}).json()
        self.assertIsNone(cleared["note"])
        self.assertEqual(cleared["status"], "checked")

    def test_permissions_and_item_membership(self):
        for actor in (1, 3, 4):
            self.actor = actor
            response = self.client.put(self.item_url(12) + "/note", json={"note": "Not my item"})
            self.assertEqual(response.status_code, 403)
        self.actor = 2
        self.assertEqual(self.client.put("/api/tasks/12/items/113/note", json={"note": "Wrong task"}).status_code, 404)
        self.assertEqual(self.client.put(self.item_url(12) + "/note", json={"note": "x" * 1001}).status_code, 422)
