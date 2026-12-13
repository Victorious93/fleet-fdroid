import copy
import hashlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from scripts import fetch_verified


class Response(io.BytesIO):
    def geturl(self):
        return "https://release-assets.githubusercontent.com/example"


class FeedTest(unittest.TestCase):
    def setUp(self):
        self.records = json.loads(Path("releases.json").read_text())

    def test_exact_public_release_scope(self):
        self.assertEqual(len(fetch_verified.validate(self.records)), 3)
        for key, val in (("repository", "unreviewed"), ("package_id", "ai.other"),
                         ("tag", "../bad"), ("filename", "../app.apk"), ("size", True),
                         ("signer", "unknown"), ("url", "https://example.org/asset.apk")):
            records = copy.deepcopy(self.records)
            records[0][key] = val
            with self.subTest(key=key), self.assertRaises(ValueError):
                fetch_verified.validate(records)

    def test_reject_over_budget_and_duplicate(self):
        self.records[0]["size"] = 975_000_000
        with self.assertRaisesRegex(ValueError, "budget"):
            fetch_verified.validate(self.records)
        self.records[0] = self.records[1]
        with self.assertRaisesRegex(ValueError, "duplicate"):
            fetch_verified.validate(self.records)

    def test_no_partial_output_if_digest_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "repo"
            for row in self.records:
                row["size"] = 4
            self.records[0]["sha256"] = hashlib.sha256(b"good").hexdigest()
            with patch.object(fetch_verified, "urlopen", side_effect=[Response(b"good"), Response(b"nope")]):
                with patch.object(fetch_verified, "verify_binary") as check:
                    with self.assertRaisesRegex(ValueError, "digest mismatch"):
                        fetch_verified.stage(self.records, dest)
            self.assertEqual(check.call_count, 1)
            self.assertFalse(dest.exists())

    def test_unexpected_signer_and_package_are_refused(self):
        apk = self.records[0]
        def result(text):
            return type("Result", (), {"stdout": text})()
        with patch.object(fetch_verified.subprocess, "run", return_value=result(
                "Signer #1 certificate SHA-256 digest: " + "0" * 64)):
            with self.assertRaisesRegex(ValueError, "Unexpected signer"):
                fetch_verified.verify_binary(apk, Path("fake.apk"))
        good = result("Signer #1 certificate SHA-256 digest: " + apk["signer"])
        wrong = result("package: name='fake.package' versionCode='256'")
        with patch.object(fetch_verified.subprocess, "run", side_effect=[good, wrong]):
            with self.assertRaisesRegex(ValueError, "Unexpected package"):
                fetch_verified.verify_binary(apk, Path("fake.apk"))

    def test_stages_only_after_all_three_checks(self):
        body = b"one"
        for row in self.records:
            row["size"] = len(body)
            row["sha256"] = hashlib.sha256(body).hexdigest()
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "repo"
            with patch.object(fetch_verified, "urlopen", side_effect=[Response(body) for _ in self.records]):
                with patch.object(fetch_verified, "verify_binary") as check:
                    fetch_verified.stage(self.records, dest)
            self.assertEqual(check.call_count, 3)
            self.assertEqual(sorted(p.name for p in dest.iterdir()),
                             sorted(x["filename"] for x in self.records))
