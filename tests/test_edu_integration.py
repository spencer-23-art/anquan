import io
import os
import tempfile
import unittest
import uuid
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import openpyxl
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from app.config import settings
from app.core.security import create_access_token, hash_password
from app.database import Base as HostBase
from app.edu.db import Base as EduBase, now as edu_now
from app.edu.models import Account as EduAccount, Audit as EduAudit, AuthSession as EduAuthSession, Person as EduPerson, Project
from app.main import app
from app.models.area import Area as HostArea
from app.models.user import User as HostUser, UserRole, UserStatus


def _valid_id_card(birth: str = "19900512", seq: str = "011") -> str:
    body = f"110101{birth}{seq}"
    weights = (7, 9, 10, 5, 8, 4, 2, 1, 6, 3, 7, 9, 10, 5, 8, 4, 2)
    check = "10X98765432"[sum(int(body[i]) * w for i, w in enumerate(weights)) % 11]
    return body + check


def _tiny_png_bytes() -> bytes:
    buf = io.BytesIO()
    Image.new("RGBA", (80, 40), (20, 40, 80, 255)).save(buf, format="PNG")
    return buf.getvalue()


def _tiny_mp4_bytes() -> bytes:
    # Minimal ftyp + moov + mdat layout (ftyp header sufficient for backend video validation + faststart)
    return b"\x00\x00\x00\x18ftypisom\x00\x00\x02\x00isomiso2avc1mp41" + b"\x00\x00\x00\x08mdat"


def _tiny_xlsx_bytes() -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["题型", "题干", "解析", "答案", "选项A", "选项B", "选项C", "选项D"])
    ws.append(["单选", "进入施工现场必须佩戴什么防护用品", "佩戴安全帽", "B", "凉鞋", "安全帽", "手套", "墨镜"])
    ws.append(["多选", "高处作业三宝包括哪些", "安全帽安全带安全网", "ACD", "安全帽", "雨衣", "安全带", "安全网"])
    ws.append(["判断", "高处作业可以不系安全带", "必须系安全带", "错"])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


class EduIntegrationTest(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)
        self.root = Path(self._tmpdir.name).resolve()
        self.edu_data = self.root / "edu_data"
        self.edu_files = self.edu_data / "files"
        self.edu_temp = self.edu_data / "temp"
        self.edu_data.mkdir(parents=True, exist_ok=True)
        self.edu_files.mkdir(parents=True, exist_ok=True)
        self.edu_temp.mkdir(parents=True, exist_ok=True)

        key = Fernet.generate_key()
        (self.edu_data / "encryption.key").write_bytes(key)
        self.fernet = Fernet(key)

        self.host_db_path = self.root / "host.db"
        self.edu_db_path = self.edu_data / "edu.db"
        self.host_engine = create_engine(
            f"sqlite:///{self.host_db_path.as_posix()}",
            connect_args={"check_same_thread": False},
        )
        self.addCleanup(self.host_engine.dispose)
        self.edu_engine = create_engine(
            f"sqlite:///{self.edu_db_path.as_posix()}",
            connect_args={"check_same_thread": False},
        )
        self.addCleanup(self.edu_engine.dispose)

        @event.listens_for(self.edu_engine, "connect")
        def _pragmas(conn, _):
            conn.execute("PRAGMA foreign_keys=ON")

        HostBase.metadata.create_all(self.host_engine)
        EduBase.metadata.create_all(self.edu_engine)

        self.HostSession = sessionmaker(bind=self.host_engine, expire_on_commit=False)
        self.EduSession = sessionmaker(bind=self.edu_engine, expire_on_commit=False)

        with self.EduSession() as edb:
            edb.add(Project(id=1, name="测试项目工程", passing_score=90, exam_minutes=30, question_count=20))
            edb.commit()

        with self.HostSession() as hdb:
            self.root_area = HostArea(name="总区", is_active=True)
            hdb.add(self.root_area)
            hdb.flush()
            self.area_a = HostArea(name="一区", parent_id=self.root_area.id, is_active=True)
            self.area_b = HostArea(name="二区", parent_id=self.root_area.id, is_active=True)
            hdb.add_all([self.area_a, self.area_b])
            hdb.flush()

            self.admin_user = HostUser(
                username=settings.ADMIN_USERNAME,
                password_hash=hash_password("AdminPass12345"),
                real_name="系统管理员",
                role=UserRole.ADMIN,
                status=UserStatus.APPROVED,
            )
            self.safety_user = HostUser(
                username="safety_test",
                password_hash=hash_password("SafetyPass12345"),
                real_name="张安全",
                role=UserRole.INSPECTOR,
                status=UserStatus.APPROVED,
                managed_area_id=self.area_a.id,
            )
            self.foreman_user = HostUser(
                username="foreman_test",
                password_hash=hash_password("ForemanPass12345"),
                real_name="王工长",
                role=UserRole.CONSTRUCTOR,
                status=UserStatus.APPROVED,
                managed_area_id=self.area_a.id,
            )
            hdb.add_all([self.admin_user, self.safety_user, self.foreman_user])
            hdb.commit()
            hdb.refresh(self.root_area)
            hdb.refresh(self.area_a)
            hdb.refresh(self.area_b)
            hdb.refresh(self.admin_user)
            hdb.refresh(self.safety_user)
            hdb.refresh(self.foreman_user)

        self.admin_token = create_access_token(subject=str(self.admin_user.id))
        self.safety_token = create_access_token(subject=str(self.safety_user.id))

        def override_edu_db():
            with self.EduSession() as db:
                yield db

        self._patches = [
            patch("app.edu.db.engine", self.edu_engine),
            patch("app.edu.db.SessionLocal", self.EduSession),
            patch("app.edu.api_files.SessionLocal", self.EduSession),
            patch("app.edu.api_workspace.engine", self.edu_engine),
            patch("app.edu.api_workspace.DATABASE_URL", f"sqlite:///{self.edu_db_path.as_posix()}"),
            patch("app.edu.security.HostSessionLocal", self.HostSession),
            patch("app.edu.security.KEY", key),
            patch("app.edu.security.fernet", self.fernet),
            patch("app.edu.config.DATA", self.edu_data),
            patch("app.edu.config.FILES", self.edu_files),
            patch("app.edu.config.TEMP", self.edu_temp),
            patch("app.edu.security.DATA", self.edu_data),
            patch("app.edu.api_files.FILES", self.edu_files),
            patch("app.edu.api_files.TEMP", self.edu_temp),
            patch("app.edu.api_people.FILES", self.edu_files),
            patch("app.edu.api_training.FILES", self.edu_files),
            patch("app.edu.api_workspace.DATA", self.edu_data),
            patch("app.edu.api_workspace.FILES", self.edu_files),
            patch("app.edu.api_workspace.TEMP", self.edu_temp),
            patch("app.edu.reports.FILES", self.edu_files),
            patch("app.edu.config.BASE_PATH", "/anquan"),
            patch("app.edu.public_urls.BASE_PATH", "/anquan"),
            patch("app.edu.config.PUBLIC_ORIGIN", "https://example.test"),
            patch("app.edu.public_urls.PUBLIC_ORIGIN", "https://example.test"),
        ]
        for p in self._patches:
            p.start()
            self.addCleanup(p.stop)

        from app.edu.db import get_db as edu_get_db
        from app.api.deps import get_db as host_get_db

        def override_host_db():
            with self.HostSession() as db:
                yield db

        app.dependency_overrides[edu_get_db] = override_edu_db
        app.dependency_overrides[host_get_db] = override_host_db
        self.addCleanup(app.dependency_overrides.clear)
        self.client = TestClient(app)
        self.addCleanup(self.client.close)

    def tearDown(self):
        pass

    def _auth_headers(self, token: str | None = None) -> dict[str, str]:
        return {"Authorization": f"Bearer {token or self.admin_token}"}

    def test_host_health_and_bearer_bridge(self):
        health = self.client.get("/api/health")
        self.assertEqual(health.status_code, 200)
        edu_health = self.client.get("/api/edu/health")
        self.assertEqual(edu_health.status_code, 200)

        unauth = self.client.get("/api/edu/dashboard")
        self.assertEqual(unauth.status_code, 401)

        me = self.client.get("/api/edu/auth/me", headers=self._auth_headers(self.safety_token))
        self.assertEqual(me.status_code, 200)
        body = me.json()
        self.assertEqual(body["role"], "safety")
        self.assertEqual(body["username"], f"aq:{self.safety_user.id}")
        self.assertEqual(body["project"]["name"], "测试项目工程")

    def test_full_worker_lifecycle_video_exam_signature_exports_backup(self):
        hdr = self._auth_headers(self.admin_token)

        # 1. Organizations
        comp = self.client.post("/api/edu/organizations", json={"name": "中建一局测试公司", "kind": "company"}, headers=hdr)
        self.assertEqual(comp.status_code, 200)
        company_id = comp.json()["id"]

        team = self.client.post(
            "/api/edu/organizations",
            json={"name": "木工一班", "kind": "team", "parent_id": company_id},
            headers=hdr,
        )
        self.assertEqual(team.status_code, 200)
        team_id = team.json()["id"]

        # 2. Import questions for Level 1 & verify alignment
        q_resp = self.client.post(
            "/api/edu/questions/import",
            data={"level": "1"},
            files={"file": ("bank.xlsx", _tiny_xlsx_bytes(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
            headers=hdr,
        )
        self.assertEqual(q_resp.status_code, 200)
        self.assertEqual(q_resp.json()["created"], 3)
        q_list = self.client.get("/api/edu/questions?level=1", headers=hdr).json()
        self.assertEqual(len(q_list), 3)
        self.assertEqual(q_list[0]["answer"], "A")
        self.assertEqual(q_list[1]["answer"], "ABC")
        self.assertEqual(q_list[2]["answer"], "对")

        # 3. Create person + upload Level 1 video
        id_card = _valid_id_card("19910815", "023")
        person_resp = self.client.post(
            "/api/edu/people",
            json={
                "name": "李大锤",
                "id_card": id_card,
                "nation": "汉",
                "phone": "13800138000",
                "address": "广西玉林市测试路1号",
                "company_id": company_id,
                "team_id": team_id,
                "job": "木工",
            },
            headers=hdr,
        )
        self.assertEqual(person_resp.status_code, 200)
        person = person_resp.json()
        enrollment_id = person["enrollment_id"]

        video_up = self.client.post(
            "/api/edu/files",
            data={"kind": "video"},
            files={"file": ("level1.mp4", _tiny_mp4_bytes(), "video/mp4")},
            headers=hdr,
        )
        self.assertEqual(video_up.status_code, 200)
        video_id = video_up.json()["id"]
        self.assertTrue(video_up.json()["url"].startswith("/api/edu/files/"))

        set_vid = self.client.put("/api/edu/level-videos/1", json={"video_id": video_id}, headers=hdr)
        self.assertEqual(set_vid.status_code, 200)
        lv = self.client.get("/api/edu/level-videos", headers=hdr).json()
        course_id = lv[0]["course"]["id"]

        # 4. Generate worker QR invitation & check /edu-join/ base path
        inv = self.client.post(
            "/api/edu/invitations",
            json={"kind": "worker", "person_id": person["id"]},
            headers=hdr,
        )
        self.assertEqual(inv.status_code, 200)
        inv_data = inv.json()
        self.assertIn("/anquan/edu-join/", inv_data["url"])

        # 5. Worker session in a clean cookie jar client (no Bearer header!)
        worker_client = TestClient(app)
        wlogin = worker_client.post("/api/edu/public/worker-login", json={"token": inv_data["token"]})
        self.assertEqual(wlogin.status_code, 200)
        csrf = wlogin.json()["csrf"]
        w_hdr = {"X-CSRF-Token": csrf}

        # CSRF check enforced for cookie sessions
        no_csrf = worker_client.post("/api/edu/study/start", json={"enrollment_id": enrollment_id, "course_id": course_id})
        self.assertEqual(no_csrf.status_code, 403)

        # Study -> finish video -> start exam -> optimistic save_revision -> submit
        study = worker_client.post(
            "/api/edu/study/start",
            json={"enrollment_id": enrollment_id, "course_id": course_id},
            headers=w_hdr,
        )
        self.assertEqual(study.status_code, 200)
        study_id = study.json()["id"]

        end_vid = worker_client.post(
            f"/api/edu/study/{study_id}/video-ended",
            json={"duration": 120.0, "position": 119.5},
            headers=w_hdr,
        )
        self.assertEqual(end_vid.status_code, 200)
        self.assertTrue(end_vid.json()["completed"])

        attempt_resp = worker_client.post(
            "/api/edu/exam/start",
            json={"enrollment_id": enrollment_id, "level": 1},
            headers=w_hdr,
        )
        self.assertEqual(attempt_resp.status_code, 200)
        attempt = attempt_resp.json()
        attempt_id = attempt["id"]
        answers = {
            str(q["id"]): ("A" if q["kind"] == "single" else "ABC" if q["kind"] == "multiple" else "对")
            for q in attempt["questions"]
        }

        # Save revision 2 succeeds, stale revision 1 does not overwrite
        save2 = worker_client.put(
            f"/api/edu/exam/{attempt_id}/answers",
            json={"answers": answers, "paper_version": attempt["paper_version"], "current_index": 2, "save_revision": 2},
            headers=w_hdr,
        )
        self.assertTrue(save2.json()["saved"])
        save1 = worker_client.put(
            f"/api/edu/exam/{attempt_id}/answers",
            json={"answers": {str(attempt["questions"][0]["id"]): "D"}, "paper_version": attempt["paper_version"], "save_revision": 1},
            headers=w_hdr,
        )
        self.assertFalse(save1.json()["saved"])

        # Bad paper version rejected with 409
        bad_ver = worker_client.put(
            f"/api/edu/exam/{attempt_id}/answers",
            json={"answers": answers, "paper_version": "stale-hash", "save_revision": 3},
            headers=w_hdr,
        )
        self.assertEqual(bad_ver.status_code, 409)

        submitted = worker_client.post(
            f"/api/edu/exam/{attempt_id}/submit",
            json={"answers": answers, "paper_version": attempt["paper_version"]},
            headers=w_hdr,
        ).json()
        self.assertEqual(submitted["score"], 100)
        self.assertTrue(submitted["passed"])

        # 6. Worker signature upload + confirm + level 2 unlock check
        sig_up = worker_client.post(
            "/api/edu/files",
            data={"kind": "signature"},
            files={"file": ("sign.png", _tiny_png_bytes(), "image/png")},
            headers=w_hdr,
        )
        self.assertEqual(sig_up.status_code, 200)
        sig = worker_client.post(
            "/api/edu/signatures",
            json={"enrollment_id": enrollment_id, "level": 1, "asset_id": sig_up.json()["id"], "consent": True},
            headers=w_hdr,
        )
        self.assertEqual(sig.status_code, 200)
        sig_id = sig.json()["id"]

        confirm = self.client.post(f"/api/edu/signatures/{sig_id}/confirm", headers=hdr)
        self.assertEqual(confirm.status_code, 200)
        worker_client.close()

        # 7. Exports (roster xlsx, person-pdf, person-zip) + Backup ZIP
        for kind in ("roster", "person-pdf", "person-zip"):
            exp = self.client.post(
                "/api/edu/exports",
                json={"kind": kind, "person_ids": [person["id"]]},
                headers=hdr,
            )
            self.assertEqual(exp.status_code, 200)
            url = exp.json()["url"]
            dl = self.client.get(url, headers=hdr)
            self.assertEqual(dl.status_code, 200)
            self.assertGreater(len(dl.content), 100)

        bkp = self.client.post("/api/edu/backup", headers=hdr)
        self.assertEqual(bkp.status_code, 200)
        bkp_dl = self.client.get(bkp.json()["url"], headers=hdr)
        self.assertEqual(bkp_dl.status_code, 200)
        with zipfile.ZipFile(io.BytesIO(bkp_dl.content)) as zf:
            names = set(zf.namelist())
            self.assertIn("edu.db", names)
            self.assertIn("encryption.key", names)
            self.assertIn("backup-info.json", names)

    def test_self_register_and_batch_delete_and_event_flow(self):
        admin_hdr = self._auth_headers(self.admin_token)
        hdr = self._auth_headers(self.safety_token)
        comp_id = self.client.post("/api/edu/organizations", json={"name": "劳务分包公司", "kind": "company"}, headers=admin_hdr).json()["id"]
        team_id = self.client.post("/api/edu/organizations", json={"name": "钢筋班", "kind": "team", "parent_id": comp_id}, headers=admin_hdr).json()["id"]

        reg_inv = self.client.post("/api/edu/invitations", json={"kind": "register", "team_id": team_id}, headers=hdr).json()
        id_card = _valid_id_card("19881003", "131")
        pub_reg = self.client.post(
            f"/api/edu/public/register/{reg_inv['token']}",
            json={"name": "赵铁柱", "id_card": id_card, "phone": "13900139000", "job": "钢筋工"},
        )
        self.assertEqual(pub_reg.status_code, 200)

        listed = self.client.get("/api/edu/people", headers=hdr).json()
        self.assertEqual(listed["total"], 1)
        self.assertEqual(listed["items"][0]["review_status"], "approved")
        pid = listed["items"][0]["id"]
        eid = listed["items"][0]["enrollment_id"]

        # Past training event + check-in + proof completion
        past_start = (edu_now() + timedelta(hours=8) - timedelta(minutes=60)).strftime("%Y-%m-%dT%H:%M:%S")
        ev = self.client.post(
            "/api/edu/events",
            json={
                "title": "钢筋工进场班前培训",
                "level": 2,
                "trainer": "张安全",
                "location": "现场会议室",
                "starts_at": past_start,
                "minutes": 30,
                "content": "现场钢筋加工区及吊装作业安全交底。",
                "enrollment_ids": [eid],
            },
            headers=hdr,
        )
        self.assertEqual(ev.status_code, 200)
        event_id = ev.json()["id"]

        checkin = self.client.post(
            f"/api/edu/events/{event_id}/checkin",
            json={"enrollment_id": eid, "actual_at": past_start, "note": "现场补录全部正常签字参训"},
            headers=hdr,
        )
        self.assertEqual(checkin.status_code, 200)

        proof_id = self.client.post(
            "/api/edu/files",
            data={"kind": "proof"},
            files={"file": ("proof.png", _tiny_png_bytes(), "image/png")},
            headers=hdr,
        ).json()["id"]

        complete = self.client.post(
            f"/api/edu/events/{event_id}/complete",
            json={"proof_ids": [proof_id], "confirm_actual_training": True},
            headers=hdr,
        )
        self.assertEqual(complete.status_code, 200)

        docx_exp = self.client.post(
            "/api/edu/exports",
            json={"kind": "event", "event_id": event_id},
            headers=hdr,
        )
        self.assertEqual(docx_exp.status_code, 200)

        # Batch delete removes person and unlinks files
        deleted = self.client.post("/api/edu/people/batch-delete", json={"person_ids": [pid]}, headers=hdr)
        self.assertEqual(deleted.status_code, 200)
        self.assertEqual(deleted.json()["deleted"], 1)

    def test_non_super_admin_cannot_access_edu_settings(self):
        with self.HostSession() as hdb:
            pm = HostUser(
                username="pm_edu",
                password_hash=hash_password("PmPass12345"),
                real_name="项目经理",
                role=UserRole.PROJECT_MANAGER,
                status=UserStatus.APPROVED,
            )
            secondary_admin = HostUser(
                username="secondary_admin_edu",
                password_hash=hash_password("SecPass12345"),
                real_name="普通管理员",
                role=UserRole.ADMIN,
                status=UserStatus.APPROVED,
            )
            hdb.add_all([pm, secondary_admin])
            hdb.commit()
            hdb.refresh(pm)
            hdb.refresh(secondary_admin)
            pm_token = create_access_token(subject=str(pm.id))
            sec_token = create_access_token(subject=str(secondary_admin.id))

        for label, tok in [("project_manager", pm_token), ("secondary_admin", sec_token)]:
            hdr = {"Authorization": f"Bearer {tok}"}
            with self.subTest(role=label):
                self.assertEqual(self.client.get("/api/edu/dashboard", headers=hdr).status_code, 200)
                self.assertEqual(self.client.get("/api/edu/archives", headers=hdr).status_code, 200)

                self.assertEqual(
                    self.client.put(
                        "/api/edu/project",
                        json={
                            "name": "越权修改项目",
                            "company": "测试公司",
                            "address": "",
                            "safety_contact": "",
                            "passing_score": 80,
                            "exam_minutes": 20,
                            "question_count": 10,
                        },
                        headers=hdr,
                    ).status_code,
                    403,
                )
                self.assertEqual(
                    self.client.post("/api/edu/organizations", json={"name": "越权分包", "kind": "company"}, headers=hdr).status_code,
                    403,
                )
                self.assertEqual(self.client.get("/api/edu/accounts", headers=hdr).status_code, 403)
                self.assertEqual(self.client.post("/api/edu/backup", headers=hdr).status_code, 403)
                self.assertEqual(self.client.get("/api/edu/audit", headers=hdr).status_code, 403)
                self.assertEqual(self.client.get("/api/edu/migration-report", headers=hdr).status_code, 403)

    def test_edu_role_edit_upload_and_area_isolation(self):
        with self.HostSession() as hdb:
            users = {
                "pm_a": HostUser(
                    username="pm_area_a",
                    password_hash=hash_password("Pass12345678"),
                    real_name="项目经理A",
                    role=UserRole.PROJECT_MANAGER,
                    status=UserStatus.APPROVED,
                    managed_area_id=self.area_a.id,
                ),
                "inspector_b": HostUser(
                    username="inspector_area_b",
                    password_hash=hash_password("Pass12345678"),
                    real_name="安全员B",
                    role=UserRole.INSPECTOR,
                    status=UserStatus.APPROVED,
                    managed_area_id=self.area_b.id,
                ),
                "prod_a": HostUser(
                    username="prod_area_a",
                    password_hash=hash_password("Pass12345678"),
                    real_name="生产经理A",
                    role=UserRole.PRODUCTION_MANAGER,
                    status=UserStatus.APPROVED,
                    managed_area_id=self.area_a.id,
                ),
                "ext_a": HostUser(
                    username="ext_area_a",
                    password_hash=hash_password("Pass12345678"),
                    real_name="外部单位A",
                    role=UserRole.EXTERNAL,
                    status=UserStatus.APPROVED,
                    managed_area_id=self.area_a.id,
                ),
                "unbound": HostUser(
                    username="unbound_inspector",
                    password_hash=hash_password("Pass12345678"),
                    real_name="未绑定安全员",
                    role=UserRole.INSPECTOR,
                    status=UserStatus.APPROVED,
                    managed_area_id=None,
                ),
                "root_pm": HostUser(
                    username="root_pm_user",
                    password_hash=hash_password("Pass12345678"),
                    real_name="总区经理",
                    role=UserRole.PROJECT_MANAGER,
                    status=UserStatus.APPROVED,
                    managed_area_id=self.root_area.id,
                ),
            }
            hdb.add_all(list(users.values()))
            hdb.commit()
            for u in users.values():
                hdb.refresh(u)
            tokens = {k: create_access_token(subject=str(u.id)) for k, u in users.items()}

        tokens["foreman_a"] = create_access_token(subject=str(self.foreman_user.id))
        admin_hdr = self._auth_headers(self.admin_token)
        pm_a_hdr = self._auth_headers(tokens["pm_a"])
        safety_a_hdr = self._auth_headers(self.safety_token)
        insp_b_hdr = self._auth_headers(tokens["inspector_b"])
        root_pm_hdr = self._auth_headers(tokens["root_pm"])
        unbound_hdr = self._auth_headers(tokens["unbound"])

        # 1. Editor in area A (pm_a & safety_user) creates, uploads, edits, invites, exports in area A
        id_a = _valid_id_card("19910305", "201")
        f_a = self.client.post(
            "/api/edu/files",
            data={"kind": "photo"},
            files={"file": ("a.png", _tiny_png_bytes(), "image/png")},
            headers=pm_a_hdr,
        )
        self.assertEqual(f_a.status_code, 200, f_a.text)
        f_a_id = f_a.json()["id"]

        p_a = self.client.post(
            "/api/edu/people",
            json={"name": "一区工人", "id_card": id_a, "job": "木工", "photo_id": f_a_id},
            headers=pm_a_hdr,
        )
        self.assertEqual(p_a.status_code, 200, p_a.text)
        p_a_id = p_a.json()["id"]
        e_a_id = p_a.json()["enrollment_id"]

        # Blocked from writing into area B
        self.assertEqual(
            self.client.post(
                "/api/edu/people",
                json={"name": "越区人员", "id_card": _valid_id_card("19910306", "203"), "area_id": self.area_b.id},
                headers=pm_a_hdr,
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.put(f"/api/edu/people/{p_a_id}", json={"name": "一区工人甲", "id_card": id_a, "job": "钢筋工"}, headers=safety_a_hdr).status_code,
            200,
        )
        q_res = self.client.post(
            "/api/edu/questions",
            json={"level": 1, "kind": "judge", "prompt": "进入一区施工现场必须规范佩戴安全帽", "answer": "对"},
            headers=safety_a_hdr,
        )
        self.assertEqual(q_res.status_code, 200, q_res.text)
        inv_a = self.client.post("/api/edu/invitations", json={"kind": "register"}, headers=safety_a_hdr)
        self.assertEqual(inv_a.status_code, 200, inv_a.text)

        future_start = (edu_now() + timedelta(hours=10)).strftime("%Y-%m-%dT%H:%M:%S")
        ev_a = self.client.post(
            "/api/edu/events",
            json={
                "level": 1,
                "title": "一区现场集中安全培训",
                "trainer": "张安全",
                "location": "一区会议室",
                "starts_at": future_start,
                "minutes": 30,
                "content": "一区高处作业和临时用电安全要求培训。",
                "enrollment_ids": [e_a_id],
            },
            headers=safety_a_hdr,
        )
        self.assertEqual(ev_a.status_code, 200, ev_a.text)
        ev_a_id = ev_a.json()["id"]

        exp_a = self.client.post("/api/edu/exports", json={"kind": "roster"}, headers=pm_a_hdr)
        self.assertEqual(exp_a.status_code, 200, exp_a.text)
        arch_a_asset_id = exp_a.json()["asset_id"]

        # 2. Editor in area B creates records in area B and is strictly isolated from area A
        id_b = _valid_id_card("19920408", "205")
        f_b_id = self.client.post(
            "/api/edu/files",
            data={"kind": "photo"},
            files={"file": ("b.png", _tiny_png_bytes(), "image/png")},
            headers=insp_b_hdr,
        ).json()["id"]
        p_b = self.client.post(
            "/api/edu/people",
            json={"name": "二区工人", "id_card": id_b, "job": "焊工", "photo_id": f_b_id},
            headers=insp_b_hdr,
        ).json()
        p_b_id = p_b["id"]
        e_b_id = p_b["enrollment_id"]
        ev_b_id = self.client.post(
            "/api/edu/events",
            json={
                "level": 2,
                "title": "二区安全交底培训",
                "trainer": "安全员B",
                "location": "二区会议室",
                "starts_at": future_start,
                "minutes": 30,
                "content": "二区焊接作业与消防防火措施安全培训。",
                "enrollment_ids": [e_b_id],
            },
            headers=insp_b_hdr,
        ).json()["id"]
        self.client.post("/api/edu/exports", json={"kind": "roster"}, headers=insp_b_hdr)

        b_people = self.client.get("/api/edu/people", headers=insp_b_hdr).json()
        self.assertEqual([item["id"] for item in b_people["items"]], [p_b_id])
        self.assertEqual([item["id"] for item in self.client.get("/api/edu/events", headers=insp_b_hdr).json()], [ev_b_id])
        self.assertEqual(self.client.get("/api/edu/dashboard", headers=insp_b_hdr).json()["active"], 1)
        self.assertEqual(len(self.client.get("/api/edu/archives", headers=insp_b_hdr).json()), 1)

        self.assertEqual(self.client.get(f"/api/edu/people/{p_a_id}", headers=insp_b_hdr).status_code, 403)
        self.assertEqual(self.client.get(f"/api/edu/files/{f_a_id}", headers=insp_b_hdr).status_code, 403)
        self.assertEqual(
            self.client.post(f"/api/edu/events/{ev_a_id}/checkin", json={"enrollment_id": e_a_id}, headers=insp_b_hdr).status_code,
            403,
        )
        self.assertEqual(
            self.client.post("/api/edu/exports", json={"kind": "person-pdf", "person_ids": [p_a_id]}, headers=insp_b_hdr).status_code,
            403,
        )

        # 3. Root area manager sees full subtree (both area A and area B)
        root_people = self.client.get("/api/edu/people", headers=root_pm_hdr).json()
        self.assertEqual({item["id"] for item in root_people["items"]}, {p_a_id, p_b_id})
        self.assertEqual({item["id"] for item in self.client.get("/api/edu/events", headers=root_pm_hdr).json()}, {ev_a_id, ev_b_id})

        # 4. Read-only roles (production_manager, constructor, external) in area A: read/download own area ok, cross-area & writes 403
        for ro_key in ("prod_a", "foreman_a", "ext_a"):
            ro_hdr = self._auth_headers(tokens[ro_key])
            with self.subTest(read_only_role=ro_key):
                self.assertEqual(self.client.get("/api/edu/dashboard", headers=ro_hdr).status_code, 200)
                ro_people = self.client.get("/api/edu/people", headers=ro_hdr)
                self.assertEqual(ro_people.status_code, 200)
                self.assertEqual([x["id"] for x in ro_people.json()["items"]], [p_a_id])
                self.assertEqual(self.client.get(f"/api/edu/people/{p_a_id}", headers=ro_hdr).status_code, 200)
                self.assertEqual(self.client.get("/api/edu/people-options", headers=ro_hdr).status_code, 200)
                self.assertEqual(self.client.get("/api/edu/events", headers=ro_hdr).status_code, 200)
                self.assertEqual(self.client.get("/api/edu/courses", headers=ro_hdr).status_code, 200)
                self.assertEqual(self.client.get("/api/edu/level-videos", headers=ro_hdr).status_code, 200)
                self.assertEqual(self.client.get("/api/edu/questions", headers=ro_hdr).status_code, 200)
                self.assertEqual(self.client.get("/api/edu/exam-results", headers=ro_hdr).status_code, 200)
                self.assertEqual(self.client.get("/api/edu/archives", headers=ro_hdr).status_code, 200)
                self.assertEqual(self.client.get("/api/edu/areas", headers=ro_hdr).status_code, 200)
                self.assertEqual(self.client.get(f"/api/edu/files/{f_a_id}", headers=ro_hdr).status_code, 200)
                self.assertEqual(self.client.get(f"/api/edu/files/{arch_a_asset_id}", headers=ro_hdr).status_code, 200)

                # Cross-area blocked
                self.assertEqual(self.client.get(f"/api/edu/people/{p_b_id}", headers=ro_hdr).status_code, 403)
                self.assertEqual(self.client.get(f"/api/edu/files/{f_b_id}", headers=ro_hdr).status_code, 403)

                # All writes & uploads blocked
                self.assertEqual(
                    self.client.post("/api/edu/people", json={"name": "违规新增", "id_card": _valid_id_card("19930101", "301")}, headers=ro_hdr).status_code,
                    403,
                )
                self.assertEqual(
                    self.client.put(f"/api/edu/people/{p_a_id}", json={"name": "违规修改", "id_card": id_a}, headers=ro_hdr).status_code,
                    403,
                )
                self.assertEqual(
                    self.client.post("/api/edu/files", data={"kind": "photo"}, files={"file": ("x.png", _tiny_png_bytes(), "image/png")}, headers=ro_hdr).status_code,
                    403,
                )
                self.assertEqual(
                    self.client.post("/api/edu/events", json={"level": 1, "title": "违规场次", "content": "未授权创建场次测试内容。"}, headers=ro_hdr).status_code,
                    403,
                )
                self.assertEqual(
                    self.client.post(f"/api/edu/events/{ev_a_id}/checkin", json={"enrollment_id": e_a_id}, headers=ro_hdr).status_code,
                    403,
                )
                self.assertEqual(
                    self.client.post("/api/edu/questions", json={"level": 1, "kind": "judge", "prompt": "未授权新增题库题目测试", "answer": "对"}, headers=ro_hdr).status_code,
                    403,
                )
                self.assertEqual(
                    self.client.post("/api/edu/invitations", json={"kind": "register"}, headers=ro_hdr).status_code,
                    403,
                )
                self.assertEqual(
                    self.client.post("/api/edu/exports", json={"kind": "roster"}, headers=ro_hdr).status_code,
                    403,
                )

        # 5. Unbound inspector sees zero area records and cannot write/upload
        self.assertEqual(self.client.get("/api/edu/people", headers=unbound_hdr).json()["total"], 0)
        self.assertEqual(self.client.get("/api/edu/events", headers=unbound_hdr).json(), [])
        self.assertEqual(self.client.get("/api/edu/archives", headers=unbound_hdr).json(), [])
        self.assertEqual(self.client.get("/api/edu/areas", headers=unbound_hdr).json()["items"], [])
        self.assertEqual(
            self.client.post("/api/edu/people", json={"name": "未绑定录入", "id_card": _valid_id_card("19940202", "401")}, headers=unbound_hdr).status_code,
            403,
        )
        self.assertEqual(
            self.client.post("/api/edu/files", data={"kind": "photo"}, files={"file": ("u.png", _tiny_png_bytes(), "image/png")}, headers=unbound_hdr).status_code,
            403,
        )
        self.assertEqual(self.client.post("/api/edu/invitations", json={"kind": "register"}, headers=unbound_hdr).status_code, 403)

        # 6. Admin creates unassigned legacy record -> invisible to area B -> bulk assign makes it visible to area B
        p_u_id = self.client.post(
            "/api/edu/people",
            json={"name": "历史未归属工人", "id_card": _valid_id_card("19890707", "501")},
            headers=admin_hdr,
        ).json()["id"]
        self.assertNotIn(p_u_id, [item["id"] for item in self.client.get("/api/edu/people", headers=insp_b_hdr).json()["items"]])

        assign_res = self.client.post("/api/edu/areas/assign-unassigned", json={"area_id": self.area_b.id}, headers=admin_hdr)
        self.assertEqual(assign_res.status_code, 200, assign_res.text)
        self.assertEqual({item["id"] for item in self.client.get("/api/edu/people", headers=insp_b_hdr).json()["items"]}, {p_b_id, p_u_id})

    def test_medical_report_upload_and_immediate_bind(self):
        hdr = self._auth_headers(self.safety_token)
        # 1. Capture medical report before creating person -> attach on create
        up1 = self.client.post(
            "/api/edu/files",
            data={"kind": "medical_report"},
            files={"file": ("med1.png", _tiny_png_bytes(), "image/png")},
            headers=hdr,
        )
        self.assertEqual(up1.status_code, 200, up1.text)
        med1_id = up1.json()["id"]

        created = self.client.post(
            "/api/edu/people",
            json={
                "name": "体检测试员",
                "id_card": _valid_id_card("19900615", "031"),
                "job": "架子工",
                "medical_asset_id": med1_id,
            },
            headers=hdr,
        )
        self.assertEqual(created.status_code, 200, created.text)
        pid = created.json()["id"]
        self.assertEqual(created.json()["medical_asset_id"], med1_id)

        detail = self.client.get(f"/api/edu/people/{pid}", headers=hdr)
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(detail.json()["medical_asset_id"], med1_id)
        self.assertEqual(self.client.get(f"/api/edu/files/{med1_id}", headers=hdr).status_code, 200)

        # 2. Direct capture on existing person immediately updates person.medical_asset_id
        up2 = self.client.post(
            "/api/edu/files",
            data={"kind": "medical_report", "person_id": str(pid)},
            files={"file": ("med2.png", _tiny_png_bytes(), "image/png")},
            headers=hdr,
        )
        self.assertEqual(up2.status_code, 200, up2.text)
        med2_id = up2.json()["id"]
        detail2 = self.client.get(f"/api/edu/people/{pid}", headers=hdr).json()
        self.assertEqual(detail2["medical_asset_id"], med2_id)
        self.assertEqual(detail2["medical_asset_mime"], "image/png")
        self.assertEqual(detail2["medical_report"]["id"], med2_id)
        self.assertEqual(self.client.get(f"/api/edu/files/{med2_id}", headers=hdr).status_code, 200)

        # 3. Document uploads (PDF & DOCX) are accepted for medical_report; invalid binary rejected (422)
        bad_up = self.client.post(
            "/api/edu/files",
            data={"kind": "medical_report", "person_id": str(pid)},
            files={"file": ("bad.bin", b"not-a-valid-document", "application/octet-stream")},
            headers=hdr,
        )
        self.assertEqual(bad_up.status_code, 422)

        pdf_up = self.client.post(
            "/api/edu/files",
            data={"kind": "medical_report", "person_id": str(pid)},
            files={"file": ("体检报告.pdf", b"%PDF-1.4\n%test\n", "application/pdf")},
            headers=hdr,
        )
        self.assertEqual(pdf_up.status_code, 200, pdf_up.text)
        self.assertEqual(pdf_up.json()["mime"], "application/pdf")

        docx_up = self.client.post(
            "/api/edu/files",
            data={"kind": "medical_report", "person_id": str(pid)},
            files={"file": ("体检汇总.docx", b"PK\x03\x04mockdocxpayload", "application/octet-stream")},
            headers=hdr,
        )
        self.assertEqual(docx_up.status_code, 200, docx_up.text)
        med_doc_id = docx_up.json()["id"]
        self.assertEqual(
            docx_up.json()["mime"],
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        )
        detail3 = self.client.get(f"/api/edu/people/{pid}", headers=hdr).json()
        self.assertEqual(detail3["medical_asset_id"], med_doc_id)
        self.assertEqual(
            detail3["medical_asset_mime"],
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        )
        self.assertEqual(detail3["medical_asset_name"], "体检汇总.docx")
        self.assertEqual(detail3["medical_report"]["name"], "体检汇总.docx")

        # 4. Clean up deletes person and unlinks/removes medical report assets too
        deleted = self.client.post("/api/edu/people/batch-delete", json={"person_ids": [pid]}, headers=hdr)
        self.assertEqual(deleted.status_code, 200)
        self.assertEqual(self.client.get(f"/api/edu/files/{med_doc_id}", headers=hdr).status_code, 404)

    def test_batch_delete_person_with_worker_account_and_audit(self):
        admin_hdr = self._auth_headers(self.admin_token)
        up_med = self.client.post(
            "/api/edu/files",
            data={"kind": "medical_report"},
            files={"file": ("med.png", _tiny_png_bytes(), "image/png")},
            headers=admin_hdr,
        )
        self.assertEqual(up_med.status_code, 200, up_med.text)
        med_id = up_med.json()["id"]

        created = self.client.post(
            "/api/edu/people",
            json={
                "name": "老系统迁移工人",
                "id_card": _valid_id_card("19860214", "205"),
                "job": "电工",
                "area_id": self.area_a.id,
                "medical_asset_id": med_id,
            },
            headers=admin_hdr,
        )
        self.assertEqual(created.status_code, 200, created.text)
        pid = created.json()["id"]

        with self.EduSession() as edb:
            worker_acc = EduAccount(
                username=f"worker_test_{pid}",
                name="老系统迁移工人",
                password_hash="",
                role="worker",
                person_id=pid,
                active=True,
            )
            edb.add(worker_acc)
            edb.flush()
            worker_id = worker_acc.id
            edb.add(EduAuthSession(token_hash=f"tok_{uuid.uuid4().hex}", account_id=worker_id, csrf="c", expires_at=edu_now() + timedelta(hours=2)))
            audit_row = EduAudit(actor_id=worker_id, action="exam.submit", entity=f"person:{pid}", message="历史交卷")
            edb.add(audit_row)
            edb.commit()
            audit_id = audit_row.id

        deleted = self.client.post("/api/edu/people/batch-delete", json={"person_ids": [pid]}, headers=admin_hdr)
        self.assertEqual(deleted.status_code, 200, deleted.text)
        self.assertEqual(deleted.json()["deleted"], 1)

        with self.EduSession() as edb:
            self.assertIsNone(edb.get(EduPerson, pid))
            self.assertIsNone(edb.get(EduAccount, worker_id))
            refreshed_audit = edb.get(EduAudit, audit_id)
            self.assertIsNotNone(refreshed_audit)
            self.assertIsNone(refreshed_audit.actor_id)
        self.assertEqual(self.client.get(f"/api/edu/files/{med_id}", headers=admin_hdr).status_code, 404)

    def test_idcard_ocr_uses_viewfinder_image_without_cropping(self):
        from app.edu import ocr_core

        id_card = _valid_id_card("19920418", "313")
        img_path = self.edu_temp / "framed_viewfinder.jpg"
        Image.new("RGB", (1080, 681), (240, 240, 240)).save(img_path, format="JPEG", quality=90)

        calls = []

        def fake_engine(img):
            calls.append(img.shape[:2])
            return (
                [
                    ([[40, 40], [240, 40], [240, 80], [40, 80]], "姓名张建国", 0.99),
                    ([[40, 100], [220, 100], [220, 130], [40, 130]], "性别男民族汉", 0.98),
                    ([[40, 200], [420, 200], [420, 240], [40, 240]], "住址甘肃省兰州市西固区1号", 0.97),
                    ([[240, 480], [920, 480], [920, 520], [240, 520]], f"公民身份号码{id_card}", 0.99),
                ],
                None,
            )

        with patch.object(ocr_core, "init_ppocrv6", return_value=fake_engine):
            out = ocr_core.ocr_idcard_process(str(img_path), is_framed=True)

        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0], (681, 1080))
        self.assertEqual(out["temp_id_card_img"], str(img_path))
        self.assertEqual(out["name"], "张建国")
        self.assertEqual(out["id_card"], id_card)
        self.assertIn("甘肃省兰州市西固区", out["address"])

        # Legacy manual crop endpoint has been removed (SPA GET catch-all yields 405 on unknown POST)
        admin_hdr = self._auth_headers(self.admin_token)
        crop_resp = self.client.post("/api/edu/images/crop", json={"asset_id": "x", "points": [[0, 0], [1, 0], [1, 1], [0, 1]]}, headers=admin_hdr)
        self.assertIn(crop_resp.status_code, (404, 405))

    def test_cross_area_worker_transfer_moves_ownership_and_preserves_progress(self):
        from app.edu.models import Attempt as EduAttempt, Education as EduEducation, Question as EduQuestion, Signature as EduSignature

        with self.HostSession() as hdb:
            safety_b = HostUser(
                username="safety_area_b",
                password_hash=hash_password("SafetyPass12345"),
                real_name="安全员二区",
                role=UserRole.INSPECTOR,
                status=UserStatus.APPROVED,
                managed_area_id=self.area_b.id,
            )
            hdb.add(safety_b)
            hdb.commit()
            hdb.refresh(safety_b)
            safety_b_token = create_access_token(subject=str(safety_b.id))

        hdr_a = self._auth_headers(self.safety_token)
        hdr_b = self._auth_headers(safety_b_token)
        hdr_admin = self._auth_headers(self.admin_token)

        photo_res = self.client.post(
            "/api/edu/files",
            data={"kind": "photo"},
            files={"file": ("worker.png", _tiny_png_bytes(), "image/png")},
            headers=hdr_a,
        )
        self.assertEqual(photo_res.status_code, 200)
        photo_id = photo_res.json()["id"]

        id_card = _valid_id_card("19910315", "211")
        created = self.client.post(
            "/api/edu/people",
            json={
                "name": "张跨区",
                "id_card": id_card,
                "phone": "13800138001",
                "job": "电工",
                "area_id": self.area_a.id,
                "photo_id": photo_id,
            },
            headers=hdr_a,
        )
        self.assertEqual(created.status_code, 200)
        pid = created.json()["id"]
        eid_a = created.json()["enrollment_id"]

        # Seed completed Level 1 study + exam + signature in enrollment A
        attempt_id = str(uuid.uuid4())
        with self.EduSession() as edb:
            q = EduQuestion(
                level=1,
                kind="single",
                prompt="入场前必须佩戴什么？",
                options=["拖鞋", "安全帽"],
                answer="B",
                explanation="必须佩戴安全帽",
                fingerprint=uuid.uuid4().hex,
            )
            edb.add(q)
            edb.flush()
            edb.add(
                EduEducation(
                    enrollment_id=eid_a,
                    level=1,
                    title="公司级安全教育",
                    method="集中培训",
                    minutes=30,
                    source_type="event",
                    source_id=1,
                )
            )
            edb.add(
                EduAttempt(
                    id=attempt_id,
                    enrollment_id=eid_a,
                    level=1,
                    status="submitted",
                    started_at=edu_now(),
                    expires_at=edu_now() + timedelta(minutes=20),
                    submitted_at=edu_now(),
                    questions=[
                        {
                            "id": q.id,
                            "level": 1,
                            "kind": "single",
                            "prompt": "入场前必须佩戴什么？",
                            "options": ["拖鞋", "安全帽"],
                            "answer": "B",
                            "explanation": "必须佩戴安全帽",
                        }
                    ],
                    answers={str(q.id): "B"},
                    score=100,
                    passing_score=80,
                    passed=True,
                )
            )
            worker_acc = EduAccount(username=f"worker-{pid}", name="张跨区", role="worker", person_id=pid)
            edb.add(worker_acc)
            edb.flush()
            edb.add(EduSignature(enrollment_id=eid_a, level=1, asset_id=photo_id, signer_id=worker_acc.id))
            edb.commit()

        # Worker appears in Area B via create_person -> automatically transfers from Area A to Area B
        transferred = self.client.post(
            "/api/edu/people",
            json={
                "name": "张跨区",
                "id_card": id_card,
                "phone": "13800138001",
                "job": "电工",
                "area_id": self.area_b.id,
            },
            headers=hdr_b,
        )
        self.assertEqual(transferred.status_code, 200)
        tdata = transferred.json()
        self.assertEqual(tdata["id"], pid)
        self.assertEqual(tdata["area_id"], self.area_b.id)
        self.assertNotEqual(tdata["enrollment_id"], eid_a)
        self.assertEqual(tdata["passed_levels"], 1)
        self.assertTrue(tdata["progress"][0]["signed"])

        # Old area (Area A) must no longer see this worker or their files
        self.assertEqual(self.client.get("/api/edu/people", headers=hdr_a).json()["total"], 0)
        self.assertEqual(self.client.get("/api/edu/people-options", headers=hdr_a).json()["items"], [])
        self.assertEqual(self.client.get("/api/edu/dashboard", headers=hdr_a).json()["total"], 0)
        self.assertEqual(self.client.get("/api/edu/exam-results", headers=hdr_a).json(), [])
        self.assertEqual(self.client.get(f"/api/edu/people/{pid}", headers=hdr_a).status_code, 403)
        self.assertEqual(self.client.get(f"/api/edu/files/{photo_id}", headers=hdr_a).status_code, 403)

        # New area (Area B) sees worker, photo, exam Q&A details, and chronological transfer history
        self.assertEqual(self.client.get("/api/edu/people", headers=hdr_b).json()["total"], 1)
        detail_b = self.client.get(f"/api/edu/people/{pid}", headers=hdr_b)
        self.assertEqual(detail_b.status_code, 200)
        enrollments = detail_b.json()["enrollments"]
        self.assertEqual(len(enrollments), 2)
        self.assertEqual(enrollments[0]["area_id"], self.area_a.id)
        self.assertEqual(enrollments[0]["status"], "transferred")
        self.assertEqual(enrollments[1]["area_id"], self.area_b.id)
        self.assertEqual(enrollments[1]["status"], "active")
        self.assertEqual(enrollments[1]["source"], "transfer")
        self.assertIn("二区", enrollments[1]["area_name"])

        self.assertEqual(self.client.get(f"/api/edu/files/{photo_id}", headers=hdr_b).status_code, 200)
        exam_detail = self.client.get(f"/api/edu/exam/{attempt_id}", headers=hdr_b)
        self.assertEqual(exam_detail.status_code, 200)
        self.assertEqual(len(exam_detail.json()["details"]), 1)
        self.assertEqual(exam_detail.json()["details"][0]["user_answer"], "B")

        # Super admin filters by Area A -> no longer shown; without filter -> shown once in Area B
        self.assertEqual(self.client.get(f"/api/edu/people?area_id={self.area_a.id}", headers=hdr_admin).json()["total"], 0)
        admin_all = self.client.get("/api/edu/people", headers=hdr_admin).json()
        self.assertEqual(admin_all["total"], 1)
        self.assertEqual(admin_all["items"][0]["area_id"], self.area_b.id)

    def test_staff_area_transfer_isolation_across_edu_and_host(self):
        from app.models.fine_ticket import FineTicket, FineTicketType
        from app.models.safety_log_export import SafetyLogExport
        from app.models.task import Task, TaskKind
        from app.models.work_permit import PermitStatus, PermitType, WorkPermit

        with self.HostSession() as hdb:
            pm_user = HostUser(
                username="pm_transfer_test",
                password_hash=hash_password("PmPass12345"),
                real_name="项目经理甲",
                role=UserRole.PROJECT_MANAGER,
                status=UserStatus.APPROVED,
                managed_area_id=self.area_a.id,
            )
            sec_admin = HostUser(
                username="sec_admin_scoped",
                password_hash=hash_password("SecPass12345"),
                real_name="二级管理员",
                role=UserRole.ADMIN,
                status=UserStatus.APPROVED,
                managed_area_id=self.area_a.id,
            )
            hdb.add_all([pm_user, sec_admin])
            hdb.commit()
            hdb.refresh(pm_user)
            hdb.refresh(sec_admin)
            pm_id = pm_user.id
            sec_admin_id = sec_admin.id

            task_a = Task(
                title="一区隐患任务",
                area_id=self.area_a.id,
                assignee_id=self.safety_user.id,
                creator_id=pm_id,
                kind=TaskKind.SAFETY,
            )
            permit_a = WorkPermit(
                type=PermitType.HOT_WORK_LEVEL1,
                area_id=self.area_a.id,
                applicant_id=self.safety_user.id,
                responsible_person="张安全",
                status=PermitStatus.ACTIVE,
            )
            fine_a = FineTicket(
                number="FK-AREA-A-001",
                ticket_type=FineTicketType.SAFETY,
                area_id=self.area_a.id,
                creator_id=self.safety_user.id,
                project_name="一区工程",
                team_name="一班",
                location="一区南门",
                discovery_date="2026-12-03",
                amount=200,
                description="未系安全带",
                rule_id="r1",
                rule_reference="第1条",
                document_path="fines/area_a.docx",
            )
            log_a = SafetyLogExport(
                subject_user_id=self.safety_user.id,
                exported_by_id=pm_id,
                area_id=self.area_a.id,
                log_date=edu_now().date(),
                file_path="/uploads/safety_logs/area_a.docx",
            )
            hdb.add_all([task_a, permit_a, fine_a, log_a])
            hdb.commit()
            task_a_id = task_a.id
            permit_a_id = permit_a.id
            fine_a_id = fine_a.id

        hdr_a = self._auth_headers(self.safety_token)
        pm_hdr = self._auth_headers(create_access_token(subject=str(pm_id)))
        sec_admin_hdr = self._auth_headers(create_access_token(subject=str(sec_admin_id)))
        admin_hdr = self._auth_headers(self.admin_token)

        photo_id = self.client.post(
            "/api/edu/files",
            data={"kind": "photo"},
            files={"file": ("area_a.png", _tiny_png_bytes(), "image/png")},
            headers=hdr_a,
        ).json()["id"]
        pid_a = self.client.post(
            "/api/edu/people",
            json={
                "name": "一区工人",
                "id_card": _valid_id_card("19890707", "301"),
                "phone": "13800138002",
                "job": "焊工",
                "area_id": self.area_a.id,
                "photo_id": photo_id,
            },
            headers=hdr_a,
        ).json()["id"]

        # Transfer both safety officer and project manager from Area A -> Area B
        with self.HostSession() as hdb:
            hdb.get(HostUser, self.safety_user.id).managed_area_id = self.area_b.id
            hdb.get(HostUser, pm_id).managed_area_id = self.area_b.id
            hdb.commit()

        for staff_hdr in (hdr_a, pm_hdr):
            self.assertEqual(self.client.get("/api/edu/people", headers=staff_hdr).json()["total"], 0)
            self.assertEqual(self.client.get(f"/api/edu/people/{pid_a}", headers=staff_hdr).status_code, 403)
            self.assertEqual(self.client.get(f"/api/edu/files/{photo_id}", headers=staff_hdr).status_code, 403)

            tasks_res = self.client.get("/api/tasks", headers=staff_hdr)
            self.assertEqual(tasks_res.status_code, 200)
            self.assertNotIn(task_a_id, [t["id"] for t in tasks_res.json()])
            self.assertEqual(self.client.get(f"/api/tasks/{task_a_id}", headers=staff_hdr).status_code, 403)

            permits_res = self.client.get("/api/permits", headers=staff_hdr)
            self.assertEqual(permits_res.status_code, 200)
            self.assertNotIn(permit_a_id, [p["id"] for p in permits_res.json()])

            fines_res = self.client.get("/api/fines/history", headers=staff_hdr)
            self.assertEqual(fines_res.status_code, 200)
            self.assertNotIn(fine_a_id, [f["id"] for f in fines_res.json()])

            logs_res = self.client.get("/api/safety-logs/history", headers=staff_hdr)
            self.assertEqual(logs_res.status_code, 200)
            self.assertEqual(logs_res.json(), [])

        self.assertEqual(self.client.get("/api/edu/people", headers=sec_admin_hdr).json()["total"], 1)
        with self.HostSession() as hdb:
            hdb.get(HostUser, sec_admin_id).managed_area_id = self.area_b.id
            hdb.commit()
        self.assertEqual(self.client.get("/api/edu/people", headers=sec_admin_hdr).json()["total"], 0)
        self.assertEqual(self.client.get(f"/api/edu/files/{photo_id}", headers=sec_admin_hdr).status_code, 403)
        self.assertEqual(self.client.get("/api/edu/people", headers=admin_hdr).json()["total"], 1)

        # The training scope does not change existing admin permissions in the host app.
        for full_hdr in (admin_hdr, sec_admin_hdr):
            self.assertIn(task_a_id, [t["id"] for t in self.client.get("/api/tasks", headers=full_hdr).json()])
            self.assertIn(permit_a_id, [p["id"] for p in self.client.get("/api/permits", headers=full_hdr).json()])
            self.assertIn(fine_a_id, [f["id"] for f in self.client.get("/api/fines/history", headers=full_hdr).json()])
            self.assertEqual(len(self.client.get("/api/safety-logs/history", headers=full_hdr).json()), 1)

    def test_thumbnail_cache_control_headers(self):
        admin_hdr = self._auth_headers(self.admin_token)
        fid = self.client.post(
            "/api/edu/files",
            data={"kind": "photo"},
            files={"file": ("thumb.png", _tiny_png_bytes(), "image/png")},
            headers=admin_hdr,
        ).json()["id"]
        thumb = self.client.get(f"/api/edu/files/{fid}?thumbnail=320", headers=admin_hdr)
        self.assertEqual(thumb.status_code, 200)
        self.assertEqual(thumb.headers["cache-control"], "private, no-cache")
        cached = self.client.get(
            f"/api/edu/files/{fid}?thumbnail=320",
            headers={**admin_hdr, "If-None-Match": thumb.headers["etag"]},
        )
        self.assertEqual(cached.status_code, 304)
        self.assertIn("Authorization", cached.headers["vary"])

    def test_file_cookie_cannot_be_reused_as_a_host_access_token(self):
        admin_hdr = self._auth_headers(self.admin_token)
        with patch("app.edu.config.BASE_PATH", ""), patch("app.edu.security.SECURE_COOKIE", False):
            upload = self.client.post(
                "/api/edu/files",
                data={"kind": "photo"},
                files={"file": ("asset.png", _tiny_png_bytes(), "image/png")},
                headers=admin_hdr,
            )
            self.assertEqual(upload.status_code, 200, upload.text)
            cookie_response = self.client.get("/api/edu/auth/me", headers=admin_hdr)
            self.assertEqual(cookie_response.status_code, 200, cookie_response.text)
            self.assertIn("HttpOnly", cookie_response.headers["set-cookie"])
            self.assertIn("Path=/api/edu/files", cookie_response.headers["set-cookie"])
            media_token = self.client.cookies.get("edu_media")
            path = f'/api/edu/files/{upload.json()["id"]}'
            self.assertEqual(self.client.get(path, params={"staff": 1}).status_code, 200)
            self.assertEqual(self.client.get(path).status_code, 401)
            self.assertEqual(self.client.get("/api/auth/me", headers=self._auth_headers(media_token)).status_code, 401)
            self.assertEqual(self.client.get("/api/edu/people", headers=self._auth_headers(media_token)).status_code, 401)
            self.assertEqual(self.client.get("/api/edu/auth/me", params={"token": self.admin_token}).status_code, 401)
            self.assertEqual(self.client.delete("/api/edu/auth/media-session").status_code, 204)
            self.assertEqual(self.client.get(path, params={"staff": 1}).status_code, 401)
