import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import app.models  # noqa: F401
from app.api.deps import get_db
from app.config import settings
from app.core.security import create_access_token, hash_password
from app.database import Base
from app.edu.security import _ROLE_MAP as EDU_ROLE_MAP
from app.main import app
from app.models.area import Area
from app.models.task import TaskKind, TaskStatus
from app.models.user import User, UserRole, UserStatus


def _tiny_png_bytes() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (64, 64), (30, 90, 160)).save(buf, format="PNG")
    return buf.getvalue()


class RolesAndUsersTest(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)
        self.root = Path(self._tmpdir.name).resolve()
        self.upload_dir = self.root / "uploads"
        self.upload_dir.mkdir(parents=True, exist_ok=True)

        db_path = self.root / "test_roles.db"
        self.engine = create_engine(
            f"sqlite:///{db_path.as_posix()}",
            connect_args={"check_same_thread": False},
        )
        self.addCleanup(self.engine.dispose)
        Base.metadata.create_all(self.engine)
        self.SessionLocal = sessionmaker(bind=self.engine, autoflush=False, autocommit=False)

        with self.SessionLocal() as db:
            db.add_all([
                Area(id=1, name="一号标段", is_active=True),
                Area(id=2, name="北区工地", parent_id=1, is_active=True),
                Area(id=3, name="二号标段", is_active=True),
            ])
            db.flush()
            db.add_all([
                User(
                    id=1,
                    username=settings.ADMIN_USERNAME,
                    password_hash=hash_password("AdminPass123"),
                    real_name="超级管理员",
                    role=UserRole.ADMIN,
                    status=UserStatus.APPROVED,
                ),
                User(
                    id=2,
                    username="pm_user",
                    password_hash=hash_password("Pass123456"),
                    real_name="张项目",
                    role=UserRole.PROJECT_MANAGER,
                    managed_area_id=None,
                    status=UserStatus.APPROVED,
                ),
                User(
                    id=3,
                    username="prod_user",
                    password_hash=hash_password("Pass123456"),
                    real_name="李生产",
                    role=UserRole.PRODUCTION_MANAGER,
                    managed_area_id=None,
                    status=UserStatus.APPROVED,
                ),
                User(
                    id=4,
                    username="prod_scoped",
                    password_hash=hash_password("Pass123456"),
                    real_name="王生产",
                    role=UserRole.PRODUCTION_MANAGER,
                    managed_area_id=1,
                    status=UserStatus.APPROVED,
                ),
                User(
                    id=5,
                    username="safety_user",
                    password_hash=hash_password("Pass123456"),
                    real_name="赵安全",
                    role=UserRole.INSPECTOR,
                    managed_area_id=1,
                    status=UserStatus.APPROVED,
                ),
                User(
                    id=6,
                    username="builder_user",
                    password_hash=hash_password("Pass123456"),
                    real_name="钱施工",
                    role=UserRole.CONSTRUCTOR,
                    managed_area_id=1,
                    status=UserStatus.APPROVED,
                ),
                User(
                    id=7,
                    username="secondary_admin",
                    password_hash=hash_password("Pass123456"),
                    real_name="副管理员",
                    role=UserRole.ADMIN,
                    managed_area_id=None,
                    status=UserStatus.APPROVED,
                ),
            ])
            db.commit()

        def override_get_db():
            db = self.SessionLocal()
            try:
                yield db
            finally:
                db.close()

        app.dependency_overrides[get_db] = override_get_db
        self.addCleanup(app.dependency_overrides.clear)

        upload_patch = patch.object(settings, "UPLOAD_DIR", str(self.upload_dir))
        upload_patch.start()
        self.addCleanup(upload_patch.stop)

        self.client = TestClient(app)
        self.addCleanup(self.client.close)

    @staticmethod
    def _headers(user_id: int) -> dict[str, str]:
        return {"Authorization": f"Bearer {create_access_token(subject=str(user_id))}"}

    def test_super_admin_creates_users_resets_password_and_blocks_managers(self):
        # Super admin directly creates project_manager, production_manager, inspector, constructor
        for idx, (uname, role, area_id) in enumerate([
            ("pm_new", "project_manager", None),
            ("prod_new", "production_manager", 1),
            ("insp_new", "inspector", 2),
            ("cons_new", "constructor", 2),
        ]):
            resp = self.client.post(
                "/api/users",
                headers=self._headers(1),
                json={
                    "username": uname,
                    "password": "InitPassword1",
                    "real_name": f"测试员工{idx}",
                    "phone": f"1380000000{idx}",
                    "role": role,
                    "managed_area_id": area_id,
                    "status": "approved",
                },
            )
            self.assertEqual(resp.status_code, 201, resp.text)
            body = resp.json()
            self.assertEqual(body["role"], role)
            self.assertEqual(body["status"], "approved")

        # Super admin resets password and user can log in with the new password
        created = self.client.get("/api/users?status_filter=approved", headers=self._headers(1)).json()
        target = next(item for item in created if item["username"] == "prod_new")
        reset_resp = self.client.put(
            f"/api/users/{target['id']}/reset-password",
            headers=self._headers(1),
            json={"new_password": "NewPassword99"},
        )
        self.assertEqual(reset_resp.status_code, 200, reset_resp.text)

        login_resp = self.client.post("/api/auth/login", json={"username": "prod_new", "password": "NewPassword99"})
        self.assertEqual(login_resp.status_code, 200, login_resp.text)

        # Non-super-admin managers cannot create, edit, reset password, or list pending/all users
        for mgr_id in (2, 3):
            self.assertEqual(
                self.client.post(
                    "/api/users",
                    headers=self._headers(mgr_id),
                    json={"username": "x1", "password": "Password1", "real_name": "X", "role": "inspector", "managed_area_id": 1},
                ).status_code,
                403,
            )
            self.assertEqual(
                self.client.put(
                    f"/api/users/{target['id']}/permissions",
                    headers=self._headers(mgr_id),
                    json={"role": "inspector", "managed_area_id": 1},
                ).status_code,
                403,
            )
            self.assertEqual(
                self.client.put(
                    f"/api/users/{target['id']}/reset-password",
                    headers=self._headers(mgr_id),
                    json={"new_password": "Password2"},
                ).status_code,
                403,
            )
            self.assertEqual(self.client.get("/api/users", headers=self._headers(mgr_id)).status_code, 403)
            self.assertEqual(self.client.get("/api/users?status_filter=approved", headers=self._headers(mgr_id)).status_code, 200)

    def test_assignees_include_production_manager_and_dispatch_permissions(self):
        # Dispatchers (admin, project_manager, production_manager) can query assignees; role field is included
        for dispatcher_id in (1, 2, 3):
            safety_list = self.client.get(
                "/api/tasks/assignees?area_id=2&kind=safety",
                headers=self._headers(dispatcher_id),
            )
            self.assertEqual(safety_list.status_code, 200, safety_list.text)
            safety_people = safety_list.json()
            safety_ids = {p["id"]: p["role"] for p in safety_people}
            self.assertEqual(safety_ids.get(5), "inspector")
            self.assertEqual(safety_ids.get(3), "production_manager")
            self.assertEqual(safety_ids.get(4), "production_manager")
            self.assertNotIn(6, safety_ids)

            quality_list = self.client.get(
                "/api/tasks/assignees?area_id=2&kind=quality",
                headers=self._headers(dispatcher_id),
            )
            self.assertEqual(quality_list.status_code, 200, quality_list.text)
            quality_ids = {p["id"]: p["role"] for p in quality_list.json()}
            self.assertEqual(quality_ids.get(6), "constructor")
            self.assertEqual(quality_ids.get(3), "production_manager")
            self.assertEqual(quality_ids.get(4), "production_manager")
            self.assertNotIn(5, quality_ids)

        # Unscoped production manager appears in other areas too; scoped one respects area hierarchy
        area3_quality = self.client.get("/api/tasks/assignees?area_id=3&kind=quality", headers=self._headers(2)).json()
        area3_ids = {p["id"] for p in area3_quality}
        self.assertIn(3, area3_ids)
        self.assertNotIn(4, area3_ids)

        # Inspector and constructor are forbidden from querying assignees or creating tasks
        for op_id in (5, 6):
            self.assertEqual(
                self.client.get("/api/tasks/assignees?area_id=2&kind=safety", headers=self._headers(op_id)).status_code,
                403,
            )
            self.assertEqual(
                self.client.post(
                    "/api/tasks",
                    headers=self._headers(op_id),
                    json={"title": "越权下发", "area_id": 2, "assignee_id": 5, "kind": "safety", "checklist_items": []},
                ).status_code,
                403,
            )

    def test_production_manager_receives_self_assigns_and_executes_both_kinds(self):
        # 1. Admin dispatches safety task (with required permit) to production_manager
        safety_task = self.client.post(
            "/api/tasks",
            headers=self._headers(1),
            json={
                "title": "动火作业安全复查",
                "area_id": 2,
                "assignee_id": 3,
                "kind": TaskKind.SAFETY.value,
                "checklist_items": [{"risk_description": "现场灭火器配置齐全", "severity": "high"}],
            },
        )
        self.assertEqual(safety_task.status_code, 201, safety_task.text)
        safety_task_id = safety_task.json()["id"]
        safety_item_id = safety_task.json()["checklist_items"][0]["id"]

        # Inject required permit onto the safety task cleanly in DB to verify permit upload permission
        with self.SessionLocal() as db:
            from app.models.task import Task

            t = db.get(Task, safety_task_id)
            t.required_permits = json.dumps([
                {"type": "hot_work_level1", "reason": "一级动火", "permit_id": None, "photo_url": None}
            ])
            db.commit()

        # 2. Project manager dispatches quality task to production_manager
        pm_quality = self.client.post(
            "/api/tasks",
            headers=self._headers(2),
            json={
                "title": "模板支撑体系质量检查",
                "area_id": 2,
                "assignee_id": 3,
                "kind": TaskKind.QUALITY.value,
                "checklist_items": [{"risk_description": "扫地杆及剪刀撑安装规范", "severity": "high"}],
            },
        )
        self.assertEqual(pm_quality.status_code, 201, pm_quality.text)

        # 3. Production manager self-assigns BOTH a safety task and a quality task
        self_safety = self.client.post(
            "/api/tasks",
            headers=self._headers(4),
            json={
                "title": "生产经理自派安全巡检",
                "area_id": 2,
                "assignee_id": 4,
                "kind": TaskKind.SAFETY.value,
                "checklist_items": [{"risk_description": "临边护栏完好", "severity": "medium"}],
            },
        )
        self.assertEqual(self_safety.status_code, 201, self_safety.text)

        self_quality = self.client.post(
            "/api/tasks",
            headers=self._headers(3),
            json={
                "title": "生产经理自派质量检查",
                "area_id": 2,
                "assignee_id": 3,
                "kind": TaskKind.QUALITY.value,
                "checklist_items": [{"risk_description": "钢筋保护层垫块间距合格", "severity": "medium"}],
            },
        )
        self.assertEqual(self_quality.status_code, 201, self_quality.text)
        self_quality_id = self_quality.json()["id"]
        self_quality_item_id = self_quality.json()["checklist_items"][0]["id"]

        # 4. Production manager executes safety task (check item + upload required permit) -> completes
        png = _tiny_png_bytes()
        check_resp = self.client.post(
            f"/api/tasks/{safety_task_id}/items/{safety_item_id}/check",
            headers=self._headers(3),
            data={"note": "已配齐2具干粉灭火器"},
            files={"photo": ("check.png", png, "image/png")},
        )
        self.assertEqual(check_resp.status_code, 200, check_resp.text)
        uploaded_photo_url = check_resp.json()["photo_urls"][0]

        permit_resp = self.client.post(
            f"/api/tasks/{safety_task_id}/permits/0/photo",
            headers=self._headers(3),
            data={"responsible_person": "李生产", "description": "一级动火"},
            files={"photo": ("permit.png", png, "image/png")},
        )
        self.assertEqual(permit_resp.status_code, 200, permit_resp.text)
        self.assertEqual(permit_resp.json()["status"], TaskStatus.COMPLETED.value)

        # Unscoped & scoped production managers can read protected upload files
        rel_path = uploaded_photo_url.removeprefix("/uploads/")
        file_resp_unscoped = self.client.get(f"/api/files/{rel_path}", headers=self._headers(3))
        self.assertEqual(file_resp_unscoped.status_code, 200)
        file_resp_scoped = self.client.get(f"/api/files/{rel_path}", headers=self._headers(4))
        self.assertEqual(file_resp_scoped.status_code, 200)
        self.assertEqual(self.client.get(f"/api/files/{rel_path}").status_code, 401)
        token = self._headers(3)["Authorization"].split()[1]
        self.assertEqual(self.client.get(f"/api/files/{rel_path}", params={"token": token}).status_code, 401)

        # 5. Production manager executes quality task check item -> completed; permit upload on quality task still blocked
        q_check = self.client.post(
            f"/api/tasks/{self_quality_id}/items/{self_quality_item_id}/check",
            headers=self._headers(3),
            data={"note": "垫块已加密"},
            files={"photo": ("qcheck.png", png, "image/png")},
        )
        self.assertEqual(q_check.status_code, 200, q_check.text)

        q_permit = self.client.post(
            f"/api/tasks/{self_quality_id}/permits/0/photo",
            headers=self._headers(3),
            data={"responsible_person": "李生产"},
            files={"photo": ("qpermit.png", png, "image/png")},
        )
        self.assertEqual(q_permit.status_code, 403)

    def test_edu_role_mapping_for_new_managers(self):
        self.assertEqual(EDU_ROLE_MAP[UserRole.ADMIN], "safety")
        self.assertEqual(EDU_ROLE_MAP[UserRole.PROJECT_MANAGER], "safety")
        self.assertEqual(EDU_ROLE_MAP[UserRole.INSPECTOR], "safety")
        self.assertEqual(EDU_ROLE_MAP[UserRole.PRODUCTION_MANAGER], "viewer")
        self.assertEqual(EDU_ROLE_MAP[UserRole.CONSTRUCTOR], "viewer")
        self.assertEqual(EDU_ROLE_MAP[UserRole.EXTERNAL], "viewer")

    def test_super_admin_only_settings_and_me(self):
        me_super = self.client.get("/api/auth/me", headers=self._headers(1))
        self.assertEqual(me_super.status_code, 200)
        self.assertTrue(me_super.json()["is_super_admin"])

        ai_get_super = self.client.get("/api/ai/config", headers=self._headers(1))
        self.assertEqual(ai_get_super.status_code, 200)

        for uid in (2, 3, 5, 6, 7):
            with self.subTest(user_id=uid):
                me_resp = self.client.get("/api/auth/me", headers=self._headers(uid))
                self.assertEqual(me_resp.status_code, 200)
                self.assertFalse(me_resp.json()["is_super_admin"])

                self.assertEqual(self.client.get("/api/ai/config", headers=self._headers(uid)).status_code, 403)
                self.assertEqual(
                    self.client.put(
                        "/api/ai/config",
                        json={"providers": [], "active_provider_id": None},
                        headers=self._headers(uid),
                    ).status_code,
                    403,
                )
