import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.main import _frontend_response


class PwaServingTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        self.root.joinpath("index.html").write_text("<html></html>", encoding="utf-8")
        static_dir = patch("app.main.STATIC_DIR", self.root)
        static_dir.start()
        self.addCleanup(static_dir.stop)

    def test_pwa_assets_and_html_are_revalidated(self):
        for name, media_type in (
            ("manifest.webmanifest", "application/manifest+json"),
            ("sw.js", None),
            ("_app.config.js", None),
            ("pwa/apple-touch-icon.png", "image/png"),
        ):
            file = self.root / name
            file.parent.mkdir(exist_ok=True)
            file.touch()
            with self.subTest(name=name):
                response = _frontend_response(name)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.headers["cache-control"], "no-cache")
                if media_type:
                    self.assertEqual(response.media_type, media_type)

        for path in ("", "index.html", "auth/login", "tasks/42"):
            with self.subTest(path=path):
                response = _frontend_response(path)
                self.assertEqual(response.path, self.root / "index.html")
                self.assertEqual(response.headers["cache-control"], "no-cache")

    def test_missing_install_assets_do_not_fall_back_to_html(self):
        for path in ("manifest.webmanifest", "sw.js", "pwa/icon-512.png"):
            with self.subTest(path=path):
                response = _frontend_response(path)
                self.assertEqual(response.status_code, 404)
                self.assertEqual(response.headers["cache-control"], "no-cache")
