import hashlib
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock


script = Path(__file__).resolve().parents[1] / "deploy/enterprise-push/sync-roster.py"
spec = importlib.util.spec_from_file_location("sync_roster", script)
sync_roster = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sync_roster)

NEW = "staff_" + "a" * 32
EXISTING = "staff_" + "b" * 32


class PushRosterSyncTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.runtime = Path(directory.name)
        self.applied = self.runtime / "applied"
        self.registry = {
            "vapidPublic": "fixture",
            "apps": {
                "demo": {
                    "origin": sync_roster.ORIGIN, "key": "fixture", "publish": "fixture",
                    "users": {"alice": {"topic": "legacy", "read": "fixture"},
                              EXISTING: {"topic": "existing", "read": "fixture"}},
                },
                "other": {"origin": "https://example.test", "users": {"existing": {"topic": "other"}}},
            },
        }
        current = self.account("existing")
        self.server = {
            "base-url": "https://push.example.test",
            "web-push-email-address": "team@example.test",
            "web-push-private-key": "fixture",
            "auth-users": ["manual:fixture:admin", current + ":fixture:user"],
            "auth-access": ["manual:root:rw", current + ":existing:ro"],
            "auth-tokens": ["manual:fixture:other", current + ":fixture:enterprise-adapter"],
            "custom-setting": True,
        }
        self.original = {
            sync_roster.REGISTRY: sync_roster.marshal(self.registry),
            sync_roster.NTFY: sync_roster.marshal(self.server),
        }
        for name, payload in self.original.items():
            (self.runtime / name).write_bytes(payload)

    @staticmethod
    def account(topic):
        return "sub_" + hashlib.sha256(topic.encode()).hexdigest()[:24]

    def generate(self, original, proposed):
        registry, server = (json.loads(original[name]) for name in (sync_roster.REGISTRY, sync_roster.NTFY))
        current = registry["apps"]["demo"]["users"]
        registry["apps"]["demo"]["users"] = {
            identity: current.get(identity, {"topic": "new", "read": "fixture"})
            for identity in proposed["apps"]["demo"]["users"]
        }
        if NEW in proposed["apps"]["demo"]["users"]:
            for field, value in (("auth-users", ":fixture:user"), ("auth-access", ":new:ro"),
                                 ("auth-tokens", ":fixture:enterprise-adapter")):
                server[field].append(self.account("new") + value)
        return {sync_roster.REGISTRY: sync_roster.marshal(registry), sync_roster.NTFY: sync_roster.marshal(server)}

    def test_add_new_approved_staff_without_disturbing_others_and_skip_unchanged_roster(self):
        reload_provider = Mock()
        self.assertTrue(sync_roster.sync(self.runtime, self.applied, {NEW, EXISTING}, self.generate, reload_provider))
        self.assertFalse(sync_roster.sync(self.runtime, self.applied, {NEW, EXISTING}, self.generate, reload_provider))
        reload_provider.assert_called_once()
        registry = json.loads((self.runtime / sync_roster.REGISTRY).read_bytes())
        self.assertEqual(registry["apps"]["other"], self.registry["apps"]["other"])
        self.assertEqual(registry["apps"]["demo"]["users"][EXISTING], self.registry["apps"]["demo"]["users"][EXISTING])
        self.assertEqual(registry["apps"]["demo"]["users"][NEW]["topic"], "new")
        server = json.loads((self.runtime / sync_roster.NTFY).read_bytes())
        self.assertIn(self.account("new") + ":new:ro", server["auth-access"])
        self.assertIn("manual:root:rw", server["auth-access"])

    def test_remove_suspended_staff_only_and_restore_on_provider_failure(self):
        reload_provider = Mock(side_effect=[OSError("restart failed"), None])
        with self.assertRaises(OSError):
            sync_roster.sync(self.runtime, self.applied, {NEW}, self.generate, reload_provider)
        self.assertEqual(reload_provider.call_count, 2)
        self.assertFalse(self.applied.exists())
        for name, value in self.original.items():
            self.assertEqual((self.runtime / name).read_bytes(), value)
        sync_roster.sync(self.runtime, self.applied, {NEW}, self.generate, lambda: None)
        registry = json.loads((self.runtime / sync_roster.REGISTRY).read_bytes())
        self.assertEqual(set(registry["apps"]["demo"]["users"]), {"alice", NEW})
        server = json.loads((self.runtime / sync_roster.NTFY).read_bytes())
        self.assertNotIn(self.account("existing") + ":existing:ro", server["auth-access"])
