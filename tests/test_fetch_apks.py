import hashlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import fetch_apks


class RefreshTest(unittest.TestCase):
    published_url = "https://repo.example/release-assets.json"
    apk = b"test apk content"

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        previous_directory = Path.cwd()
        self.addCleanup(os.chdir, previous_directory)
        os.chdir(directory.name)
        Path("apps.txt").write_text("demo\n", encoding="utf-8")
        self.enterContext(patch.dict(os.environ, {"PUBLISHED_RELEASES_URL": self.published_url}))
        self.url = "https://github.com/owner/demo/releases/download/v1/demo-universal.apk"
        self.digest = "sha256:" + hashlib.sha256(self.apk).hexdigest()
        self.asset = {
            "id": 1,
            "size": len(self.apk),
            "name": "demo-universal.apk",
            "browser_download_url": self.url,
            "digest": self.digest,
        }
        self.filename = "demo-v1.apk"
        self.published = {
            self.filename: {"id": 1, "name": self.asset["name"], "url": self.url, "digest": self.digest}
        }

    def test_unchanged_assets_skip_apk_download(self):
        releases = [{"tag_name": "v1", "assets": [self.asset]}]
        with patch.object(fetch_apks, "read_json", side_effect=[releases, self.published]):
            with patch.object(fetch_apks.urllib.request, "urlopen") as download:
                self.assertFalse(fetch_apks.build_required())
        download.assert_not_called()
        self.assertFalse(Path("site").exists())

    def test_replaced_asset_on_same_release_triggers_rebuild(self):
        replacement = {**self.asset, "id": 2}
        releases = [{"tag_name": "v1", "assets": [replacement]}]
        with patch.object(fetch_apks, "read_json", side_effect=[releases, self.published]):
            with patch.object(fetch_apks.urllib.request, "urlopen", return_value=io.BytesIO(self.apk)):
                self.assertTrue(fetch_apks.build_required())
        self.assertEqual(Path("repo", self.filename).read_bytes(), self.apk)
        snapshot = json.loads(Path("site/release-assets.json").read_text(encoding="utf-8"))
        self.assertEqual(snapshot[self.filename], {**self.published[self.filename], "id": 2})

    def test_api_failure_does_not_publish_a_partial_repo(self):
        Path("apps.txt").write_text("demo\noffline\n", encoding="utf-8")
        releases = [{"tag_name": "v1", "assets": [self.asset]}]
        with patch.object(fetch_apks, "read_json", side_effect=[releases, OSError("API unavailable")]):
            with self.assertRaisesRegex(OSError, "API unavailable"):
                fetch_apks.build_required()
        self.assertFalse(Path("repo").exists())
        self.assertFalse(Path("site").exists())

    def test_wrong_download_digest_blocks_publication(self):
        releases = [{"tag_name": "v1", "assets": [self.asset]}]
        with patch.object(fetch_apks, "read_json", side_effect=[releases, {}]):
            with patch.object(fetch_apks.urllib.request, "urlopen", return_value=io.BytesIO(b"different bytes")):
                with self.assertRaisesRegex(ValueError, "release digest mismatch"):
                    fetch_apks.build_required()
        self.assertFalse(Path("site").exists())

    def test_combined_apk_sizes_over_pages_budget_stop_before_download(self):
        Path("apps.txt").write_text("demo\nlarge\n", encoding="utf-8")
        releases = [{"tag_name": "v1", "assets": [{**self.asset, "size": 500_000_000}]}]
        with patch.object(fetch_apks, "read_json", side_effect=[releases, releases, {}]):
            with patch.object(fetch_apks, "download_assets") as download:
                with self.assertRaisesRegex(ValueError, "GitHub Pages APK budget"):
                    fetch_apks.build_required()
        download.assert_not_called()
        self.assertFalse(Path("site").exists())

    def test_missing_asset_size_does_not_publish(self):
        asset = {key: value for key, value in self.asset.items() if key != "size"}
        releases = [{"tag_name": "v1", "assets": [asset]}]
        with patch.object(fetch_apks, "read_json", side_effect=[releases, {}]):
            with patch.object(fetch_apks, "download_assets") as download:
                with self.assertRaisesRegex(ValueError, "release asset size"):
                    fetch_apks.build_required()
        download.assert_not_called()
        self.assertFalse(Path("site").exists())
