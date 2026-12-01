from hashlib import sha256
from secrets import token_hex, token_urlsafe
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.api import enterprise_push as push
from app.api.deps import get_current_user, get_db
from app.database import Base
from app.models.user import User, UserRole, UserStatus


class EnterprisePushTest(unittest.TestCase):
    def setUp(self):
        from sqlalchemy.pool import StaticPool

        engine = create_engine(
            "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool,
        )
        Base.metadata.create_all(engine)
        self.db = Session(engine)
        self.addCleanup(engine.dispose)
        self.addCleanup(self.db.close)
        self.db.add(User(id=17, username="alice", real_name="Alice", password_hash="unused",
                         role=UserRole.INSPECTOR, status=UserStatus.APPROVED))
        self.db.add(User(id=18, username="worker", real_name="Worker", password_hash="unused",
                         role=UserRole.CONSTRUCTOR, status=UserStatus.APPROVED))
        self.db.flush()
        self.db.add_all([push.PushRecipient(user_id=17), push.PushRecipient(user_id=18)])
        self.db.commit()
        api = FastAPI()
        api.include_router(push.router)
        api.dependency_overrides[get_db] = lambda: self.db
        self.api = api
        self.client = TestClient(api)
        self.addCleanup(self.client.close)
        self.key = token_urlsafe(32)
        self.device = {
            "deviceId": token_hex(16), "deviceKey": token_urlsafe(32),
            "expires": 2_000_000_000, "origin": push.ORIGIN, "unexpected": self.key,
        }

    def login(self, username, role=UserRole.INSPECTOR, user_id=17):
        self.api.dependency_overrides[get_current_user] = lambda: SimpleNamespace(
            username=username, role=role, id=user_id,
        )

    def test_enrollment_requires_correct_business_user(self):
        with patch.object(push, "push_call") as upstream:
            path = "/api/enterprise-push/devices"
            self.assertEqual(self.client.post(path, json={"kind": "web"}).status_code, 401)
            self.login("other", UserRole.ADMIN)
            self.assertEqual(self.client.post(path, json={"kind": "web"}).status_code, 403)
            self.login("alice")
            self.assertEqual(self.client.post(path, json={"kind": "web", "user": "other"}).status_code, 422)
            upstream.assert_not_called()

    def test_each_kind_only_returns_new_device_key_and_stores_digest(self):
        for kind, user_id, username, role in (
            ("web", 17, "alice", UserRole.INSPECTOR),
            ("android", 18, "worker", UserRole.CONSTRUCTOR),
        ):
            self.login(username, role, user_id)
            self.device.update(deviceId=token_hex(16), deviceKey=token_urlsafe(32))
            with patch.object(push, "app_key", return_value=self.key), patch.object(
                push, "push_call", return_value=self.device,
            ) as upstream:
                path = "/api/enterprise-push/devices"
                response = self.client.post(path, json={"kind": kind})
                self.assertEqual(response.status_code, 201)
                self.assertEqual(response.headers["Cache-Control"], "no-store")
                self.assertTrue(response.json()["deviceKey"] == self.device["deviceKey"])
                self.assertFalse(self.key in response.text)
                self.assertEqual(self.client.get(path).status_code, 405)
                self.assertEqual(upstream.call_count, 1)
                args = upstream.call_args.args
                audience = self.db.get(push.PushRecipient, user_id).audience
                self.assertEqual(args[:2], ("devices", {"kind": kind, "user": audience, "ttlSeconds": 604800}))
                self.assertTrue(args[2] == self.key)
                row = self.db.get(push.PushEnrollment, self.device["deviceId"])
                self.assertEqual(row.user_id, user_id)
                self.assertTrue(row.key_digest == sha256(self.device["deviceKey"].encode()).hexdigest())

    def test_publish_admin_only_and_destination_confined(self):
        path = "/api/enterprise-push/publish"
        body = {"recipient_id": 18, "title": "Update", "message": "Ticket 42", "click": "/enterprise-push/?task=42"}
        with patch.object(push, "app_key", return_value=self.key), patch.object(
            push, "push_call", return_value={"id": "0123456789ab", "time": 10, "expires": 100},
        ) as upstream:
            self.login("alice")
            self.assertEqual(self.client.post(path, json=body).status_code, 403)
            self.login("admin", UserRole.ADMIN)
            for target in ("https://alphaazure.top/enterprise-push/", "//example.org/", "/anquan/",
                           "/enterprise-push/../", "/enterprise-push/%2f", "/enterprise-push/?a=%0a"):
                self.assertEqual(self.client.post(path, json={**body, "click": target}).status_code, 400)
            upstream.assert_not_called()
            self.assertEqual(self.client.post(path, json=body).status_code, 200)
            self.assertEqual(upstream.call_args.args[1], {
                "user": self.db.get(push.PushRecipient, 18).audience,
                **{field: value for field, value in body.items() if field != "recipient_id"},
            })
