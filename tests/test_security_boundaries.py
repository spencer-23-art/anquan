import json
import unittest
from datetime import datetime, timedelta
from unittest.mock import MagicMock, patch

import jwt
from fastapi import HTTPException

from app.api import ai_risk, quality
from app.core.security import ALGORITHM, SECRET_KEY, create_access_token, decode_access_token
from app.models.user import User, UserRole
from app.models.work_permit import PermitStatus, PermitType, WorkPermit
from app.schemas.system_config import AIChatMessage
from app.services.analysis_sessions import AnalysisSessions
from app.services.permit_clock import SITE_ZONE, get_permit_start_time, permit_now, refresh_permit_status


class SecurityBoundaryTest(unittest.TestCase):
    def test_external_ai_stays_behind_the_area_permission_check(self):
        db = MagicMock()
        caller = User(id=8, username="manager", role=UserRole.PROJECT_MANAGER)
        data = AIChatMessage(message="test review", area_id=11)
        for endpoint, service in (
            ("app.api.ai_risk", "risk_inquiry"),
            ("app.api.quality", "quality_inquiry"),
        ):
            run = ai_risk.ai_chat if service == "risk_inquiry" else quality.quality_chat
            with self.subTest(service=service), patch(f"{endpoint}.ensure_active_area"), patch(
                f"{endpoint}.ensure_area_access", side_effect=HTTPException(403),
            ), patch(f"{endpoint}.{service}.chat") as chat:
                with self.assertRaises(HTTPException) as exc:
                    run(data, db, caller)
                self.assertEqual(exc.exception.status_code, 403)
                chat.assert_not_called()

    def test_analysis_drafts_are_area_and_owner_scoped_and_bounded(self):
        drafts = AnalysisSessions(ttl=10, limit=1)
        with patch("app.services.analysis_sessions.monotonic", return_value=100) as now:
            sid, history = drafts.begin(1, 2, None, "instruction")
            checklist = {"type": "checklist", "items": ["inspection item"]}
            messages = [
                *history,
                *[{"role": "user", "content": str(i)} for i in range(20)],
                {"role": "assistant", "content": json.dumps(checklist)},
            ]
            drafts.save(1, 2, sid, messages)
            self.assertEqual(drafts.last_checklist(1, 2, sid), checklist)
            self.assertIsNone(drafts.last_checklist(2, 2, sid))
            self.assertIsNone(drafts.last_checklist(1, 3, sid))
            self.assertNotEqual(drafts.begin(2, 2, sid, "instruction")[0], sid)
            _, pruned = drafts.begin(1, 2, sid, "instruction")
            self.assertEqual(pruned[0], history[0])
            self.assertEqual(len(pruned), 17)

            newer, history = drafts.begin(1, 2, None, "instruction")
            drafts.save(1, 2, newer, history + messages[-1:])
            self.assertIsNone(drafts.last_checklist(1, 2, sid))
            self.assertEqual(drafts.last_checklist(1, 2, newer), checklist)
            now.return_value = 110
            self.assertIsNone(drafts.last_checklist(1, 2, newer))

    def test_access_tokens_require_expiry_and_reject_other_audiences(self):
        self.assertEqual(decode_access_token(create_access_token(subject="17")), "17")
        no_expiry = jwt.encode({"sub": "17"}, SECRET_KEY, algorithm=ALGORITHM)
        retired = create_access_token(subject="17", expires_delta=timedelta(seconds=-5))
        other_audience = create_access_token(data={"sub": "17", "aud": "media-only"})
        for token in (no_expiry, retired, other_audience):
            self.assertIsNone(decode_access_token(token))

    def test_permit_clock_uses_site_time_and_the_same_threshold(self):
        site = datetime(2026, 12, 4, 9, 10, tzinfo=SITE_ZONE)
        with patch("app.services.permit_clock.datetime") as clock:
            clock.now.return_value = site
            self.assertEqual(permit_now(), site.replace(tzinfo=None))
            clock.now.assert_called_once_with(SITE_ZONE)
        start = get_permit_start_time(PermitType.HOT_WORK_LEVEL1, site.replace(tzinfo=None))
        self.assertEqual(start, datetime(2026, 12, 4, 8))
        end = start + timedelta(hours=10)
        permit = WorkPermit(start_time=start, end_time=end, status=PermitStatus.ACTIVE)
        self.assertFalse(refresh_permit_status(permit, end - timedelta(hours=2, seconds=1)))
        self.assertTrue(refresh_permit_status(permit, end - timedelta(hours=2)))
        self.assertEqual(permit.status, PermitStatus.WARNING)
        self.assertTrue(refresh_permit_status(permit, end))
        self.assertEqual(permit.status, PermitStatus.EXPIRED)
