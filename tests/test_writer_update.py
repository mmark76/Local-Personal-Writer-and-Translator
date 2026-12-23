"""Synthetic update metadata, installer verification and loopback authorization."""
import hashlib
import http.client
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch
from urllib.request import Request

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import server
import writer_update as update


CURRENT = "v0.1.0-alpha.8"
NEXT = "v0.1.0-alpha.9"
PAYLOAD = b"synthetic unsigned Windows setup test bytes"
SHA = hashlib.sha256(PAYLOAD).hexdigest()


def release(tag=NEXT, **changes):
    return {"tag_name": tag, "published_at": "2026-12-24T00:00:00Z",
            "draft": False, "prerelease": "-alpha." in tag,
            "assets": [
                {"name": update.SETUP, "state": "uploaded", "size": len(PAYLOAD),
                 "browser_download_url": update.official_url(tag, update.SETUP), "digest": "sha256:" + SHA},
                {"name": update.SUMS, "state": "uploaded", "size": 94,
                 "browser_download_url": update.official_url(tag, update.SUMS)},
            ], **changes}


class ReleaseTests(unittest.TestCase):
    def test_select_latest_numeric_alpha_or_stable(self):
        self.assertEqual(update.select_release([release(), release("v0.1.0-alpha.10")], CURRENT).tag,
                         "v0.1.0-alpha.10")
        self.assertEqual(update.select_release([release("v0.1.0"), release()], CURRENT).tag, "v0.1.0")
        self.assertIsNone(update.select_release([release(CURRENT), release(draft=True)], CURRENT))
        self.assertIsNone(update.select_release([release("v0.2.0-alpha.1")], "v0.1.0"))
        self.assertEqual(update.select_release([release("v0.2.0-alpha.1"), release("v0.1.1")], "v0.1.0").tag,
                         "v0.1.1")

    def test_latest_malformed_release_fails_closed(self):
        for change in ({"size": update.MAX_SETUP + 1}, {"digest": None},
                       {"browser_download_url": "https://example.com/Writer-Translator-Setup.exe"},
                       {"state": "new"}):
            with self.subTest(change=change):
                item = release()
                item["assets"][0].update(change)
                with self.assertRaises(update.UpdateError):
                    update.select_release([item], CURRENT)
        with self.assertRaises(update.UpdateError):
            update.select_release([release(assets=[]), release("v0.1.0-alpha.8")], CURRENT)
        with self.assertRaises(update.UpdateError):
            update.select_release([release(), release()], CURRENT)
        with self.assertRaises(update.UpdateError):
            update.select_release({"fake": "response"}, CURRENT)

    def test_redirect_is_limited_to_official_asset_hosts(self):
        handler = update.ReleaseRedirect()
        original = Request(update.official_url(NEXT, update.SETUP))
        for url in ("http://release-assets.githubusercontent.com/file",
                    "https://evil.example/file",
                    "https://release-assets.githubusercontent.com@evil.example/file"):
            with self.subTest(url=url), self.assertRaises(update.UpdateError):
                handler.redirect_request(original, None, 302, "", {}, url)
        with self.assertRaises(update.UpdateError):
            handler.redirect_request(Request(update.RELEASES), None, 302, "", {},
                                     "https://release-assets.githubusercontent.com/file")
        self.assertIsNotNone(handler.redirect_request(original, None, 302, "", {},
                                                       "https://release-assets.githubusercontent.com/file"))

    def test_unversioned_or_nonwindows_status_never_fetches(self):
        with patch.object(update, "current_version", return_value=None), \
             patch.object(update, "windows_supported", return_value=True), \
             patch.object(update, "latest_release") as latest:
            self.assertFalse(update.Updater().status()["supported"])
            latest.assert_not_called()
        with patch.object(update, "current_version", return_value=CURRENT), \
             patch.object(update, "windows_supported", return_value=False), \
             patch.object(update, "latest_release") as latest:
            self.assertFalse(update.Updater().status()["supported"])
            latest.assert_not_called()


class SetupTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.TemporaryDirectory()
        self.addCleanup(self.root.cleanup)
        self.directory = Path(self.root.name) / "download"
        self.directory.mkdir()
        self.original = Path(self.root.name) / "installed.txt"
        self.original.write_text("unchanged", encoding="utf-8")
        self.candidate = update.select_release([release()], CURRENT)
        self.updater = update.Updater()
        for target, value in (("current_version", CURRENT), ("windows_supported", True),
                              ("latest_release", self.candidate)):
            handle = patch.object(update, target, return_value=value)
            handle.start()
            self.addCleanup(handle.stop)

    def fake_fetch(self, url, limit, destination=None):
        if url == self.candidate.checksum_url:
            return f"{SHA}  {update.SETUP}\n".encode("ascii")
        self.assertEqual(url, self.candidate.setup_url)
        destination.write(PAYLOAD)
        return SHA, len(PAYLOAD)

    def test_verified_setup_opens_only_exact_file_and_preserves_installation(self):
        process = Mock()
        process.poll.return_value = None
        with patch.object(update, "fetch", side_effect=self.fake_fetch), \
             patch.object(update.tempfile, "mkdtemp", return_value=str(self.directory)), \
             patch.object(update.subprocess, "Popen", return_value=process) as launch, \
             patch.object(update.threading, "Thread"):
            self.updater.open_setup(NEXT, SHA)
            launch.assert_called_once_with([str(self.directory / update.SETUP)], cwd=self.directory, shell=False)
            self.assertEqual((self.directory / update.SETUP).read_bytes(), PAYLOAD)
            self.assertEqual(self.original.read_text(), "unchanged")
            with self.assertRaises(update.UpdateError):
                self.updater.open_setup(NEXT, SHA)
            launch.assert_called_once()

    def test_mismatch_and_changed_release_do_not_launch(self):
        def wrong_fetch(url, limit, destination=None):
            if destination is None:
                return self.fake_fetch(url, limit)
            destination.write(b"wrong")
            return hashlib.sha256(b"wrong").hexdigest(), 5
        with patch.object(update, "fetch", side_effect=wrong_fetch), \
             patch.object(update.tempfile, "mkdtemp", return_value=str(self.directory)), \
             patch.object(update.subprocess, "Popen") as launch:
            with self.assertRaises(update.UpdateError):
                self.updater.open_setup(NEXT, "0" * 64)
            with self.assertRaises(update.UpdateError):
                self.updater.open_setup(CURRENT, SHA)
            with self.assertRaises(update.UpdateError):
                self.updater.open_setup(NEXT, SHA)
            launch.assert_not_called()
            self.assertFalse(self.directory.exists())
            self.assertEqual(self.original.read_text(), "unchanged")

    def test_missing_or_wrong_checksum_prevents_download(self):
        for value in (b"incorrect", b"0" * 64 + b"  Writer-Translator-Setup.exe\n"):
            with patch.object(update, "fetch", return_value=value) as fetch, \
                 patch.object(update.subprocess, "Popen") as launch:
                with self.assertRaises(update.UpdateError):
                    self.updater.open_setup(NEXT, SHA)
                fetch.assert_called_once_with(self.candidate.checksum_url, update.MAX_SUMS)
                launch.assert_not_called()


class UpdateHttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.httpd = server.Server(("127.0.0.1", 0), server.Handler)
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()
        cls.origin = f"http://127.0.0.1:{cls.httpd.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls.thread.join()

    def request(self, method, data=None, token=server.TOKEN, origin=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.httpd.server_port, timeout=5)
        try:
            headers = {"Content-Type": "application/json", "Origin": origin or self.origin,
                       "X-Session-Token": token}
            conn.request(method, "/api/update", json.dumps(data) if data is not None else None, headers)
            response = conn.getresponse()
            return response.status, json.loads(response.read())
        finally:
            conn.close()

    def test_check_and_install_authorization_and_no_arbitrary_path(self):
        approved = {"confirmed": True, "tag": NEXT, "digest": SHA}
        with patch.object(server.UPDATER, "status", return_value={"current": CURRENT, "latest": NEXT}) as check, \
             patch.object(server.UPDATER, "open_setup") as launch:
            self.assertEqual(self.request("GET", token="bad")[0], 403)
            check.assert_not_called()
            self.assertEqual(self.request("GET")[0], 200)
            self.assertEqual(self.request("POST", approved, origin="https://attacker.example")[0], 403)
            self.assertEqual(self.request("POST", approved, token="bad")[0], 403)
            for data in ({**approved, "confirmed": False}, {**approved, "url": "https://bad.example/x"},
                         {**approved, "tag": "../other"}, {**approved, "digest": "bad"}):
                self.assertEqual(self.request("POST", data)[0], 400)
            launch.assert_not_called()
            with server.BUSY:
                self.assertEqual(self.request("POST", approved)[0], 409)
            self.assertEqual(self.request("POST", approved), (200, {"opened": True}))
            launch.assert_called_once_with(NEXT, SHA)

    def test_failed_setup_keeps_server_available(self):
        with patch.object(server.UPDATER, "open_setup", side_effect=update.UpdateError("failed")), \
             patch.object(server.UPDATER, "status", return_value={"current": CURRENT}):
            self.assertEqual(self.request("POST", {"confirmed": True, "tag": NEXT, "digest": SHA})[0], 400)
            self.assertEqual(self.request("GET")[0], 200)
            self.assertFalse(server.BUSY.locked())


if __name__ == "__main__":
    unittest.main()
