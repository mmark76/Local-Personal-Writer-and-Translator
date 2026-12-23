"""Verify an official Writer release before opening its existing Windows setup.

No updater action closes the browser, replaces files or selects an install folder.
The setup refuses an existing Writer-Translator folder.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import http.client
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

REPO = "https://github.com/mmark76/Local-Personal-Writer-and-Translator"
RELEASES = "https://api.github.com/repos/mmark76/Local-Personal-Writer-and-Translator/releases?per_page=50"
SETUP = "Writer-Translator-Setup.exe"
SUMS = "SHA256SUMS.txt"
VERSION_FILE = Path(__file__).with_name("VERSION")
VERSION = re.compile(r"v(0|[1-9][0-9]{0,8})\.(0|[1-9][0-9]{0,8})\.(0|[1-9][0-9]{0,8})(?:-alpha\.(0|[1-9][0-9]{0,8}))?")
DIGEST = re.compile(r"sha256:([a-f0-9]{64})")
MAX_SETUP = 32 * 1024 * 1024
MAX_SUMS = 4096
MAX_METADATA = 2 * 1024 * 1024


class UpdateError(Exception):
    pass


def version_key(tag: str) -> tuple[int, ...]:
    match = VERSION.fullmatch(tag) if isinstance(tag, str) else None
    if not match:
        raise UpdateError("Μη έγκυρη έκδοση ενημέρωσης.")
    major, minor, patch, alpha = match.groups()
    return int(major), int(minor), int(patch), int(alpha is None), int(alpha or 0)


def current_version() -> str | None:
    try:
        version = VERSION_FILE.read_text(encoding="ascii").strip()
        version_key(version)
        return version
    except (OSError, UnicodeError, UpdateError):
        return None


@dataclass(frozen=True)
class Release:
    tag: str
    setup_url: str
    checksum_url: str
    digest: str
    size: int


def official_url(tag: str, name: str) -> str:
    version_key(tag)
    if name not in {SETUP, SUMS}:
        raise UpdateError("Μη έγκυρο πακέτο ενημέρωσης.")
    return f"{REPO}/releases/download/{tag}/{name}"


def asset_for(assets, tag: str, name: str, max_size: int):
    if not isinstance(assets, list):
        raise UpdateError("Η νέα έκδοση δεν διαθέτει επαληθεύσιμο εγκαταστάτη.")
    matches = [a for a in assets if isinstance(a, dict) and a.get("name") == name]
    if len(matches) != 1:
        raise UpdateError("Η νέα έκδοση δεν διαθέτει επαληθεύσιμο εγκαταστάτη.")
    asset = matches[0]
    size = asset.get("size")
    if (asset.get("state") != "uploaded" or asset.get("browser_download_url") != official_url(tag, name)
            or type(size) is not int or not 0 < size <= max_size):
        raise UpdateError("Η νέα έκδοση δεν διαθέτει επαληθεύσιμο εγκαταστάτη.")
    return asset


def select_release(payload, current: str) -> Release | None:
    """Alpha builds accept later alphas or stable; stable builds only later stable."""
    key = version_key(current)
    if not isinstance(payload, list) or len(payload) > 50:
        raise UpdateError("Δεν ήταν δυνατός ο έλεγχος ενημερώσεων.")
    candidates = []
    for item in payload:
        if not isinstance(item, dict) or item.get("draft") is not False or not item.get("published_at"):
            continue
        tag = item.get("tag_name")
        try:
            candidate = version_key(tag)
        except UpdateError:
            continue
        if item.get("prerelease") is not (candidate[3] == 0):
            continue
        if (key[3] and not candidate[3]) or candidate <= key:
            continue
        candidates.append((candidate, item))
    if not candidates:
        return None
    highest = max(candidate for candidate, _ in candidates)
    matches = [item for candidate, item in candidates if candidate == highest]
    if len(matches) != 1:
        raise UpdateError("Η νέα έκδοση δεν διαθέτει επαληθεύσιμο εγκαταστάτη.")
    item = matches[0]
    tag = item["tag_name"]
    setup = asset_for(item.get("assets"), tag, SETUP, MAX_SETUP)
    checksum = asset_for(item.get("assets"), tag, SUMS, MAX_SUMS)
    digest = DIGEST.fullmatch(setup.get("digest") or "") if isinstance(setup.get("digest"), str) else None
    if not digest:
        raise UpdateError("Η νέα έκδοση δεν διαθέτει επαληθεύσιμο εγκαταστάτη.")
    return Release(tag, setup["browser_download_url"], checksum["browser_download_url"], digest[1], setup["size"])


class ReleaseRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        target = urlsplit(newurl)
        if (not req.full_url.startswith(REPO + "/releases/download/") or target.scheme != "https"
                or target.netloc not in {"release-assets.githubusercontent.com", "objects.githubusercontent.com"}):
            raise UpdateError("Μη επιτρεπόμενη ανακατεύθυνση ενημέρωσης.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(url: str, limit: int, destination=None) -> bytes | tuple[str, int]:
    if url != RELEASES and not any(
        url.startswith(REPO + "/releases/download/") and url.endswith("/" + name) for name in (SETUP, SUMS)
    ):
        raise UpdateError("Μη έγκυρη διεύθυνση ενημέρωσης.")
    request = Request(url, headers={"User-Agent": "Local-Writer-Updater", "Accept": "application/vnd.github+json" if url == RELEASES else "application/octet-stream"})
    # No environment proxies, cookies or credentials.
    opener = build_opener(ProxyHandler({}), ReleaseRedirect())
    try:
        with opener.open(request, timeout=15) as response:
            digest = hashlib.sha256()
            total = 0
            deadline = time.monotonic() + 120
            buffer = bytearray() if destination is None else None
            while chunk := response.read(64 * 1024):
                total += len(chunk)
                if total > limit or time.monotonic() > deadline:
                    raise UpdateError("Η λήψη ενημέρωσης ξεπέρασε τα όρια.")
                digest.update(chunk)
                if destination is None:
                    buffer.extend(chunk)
                else:
                    destination.write(chunk)
            return bytes(buffer) if destination is None else (digest.hexdigest(), total)
    except (OSError, http.client.HTTPException, ValueError):
        raise UpdateError("Δεν ήταν δυνατή η επικοινωνία με τις επίσημες εκδόσεις.") from None


def latest_release(current: str) -> Release | None:
    try:
        payload = json.loads(fetch(RELEASES, MAX_METADATA))
    except (ValueError, UnicodeError):
        raise UpdateError("Δεν ήταν δυνατός ο έλεγχος ενημερώσεων.") from None
    return select_release(payload, current)


def verify_checksum(release: Release) -> None:
    try:
        text = fetch(release.checksum_url, MAX_SUMS).decode("ascii")
    except UnicodeError:
        raise UpdateError("Η επαλήθευση SHA-256 απέτυχε.") from None
    match = re.fullmatch(r"([a-f0-9]{64})[ \t]+\*?Writer-Translator-Setup\.exe\s*", text, flags=re.ASCII)
    if not match or match[1] != release.digest:
        raise UpdateError("Η επαλήθευση SHA-256 απέτυχε.")


def windows_supported() -> bool:
    return sys.platform == "win32"


class Updater:
    def __init__(self):
        self._installer = None

    def setup_running(self) -> bool:
        return self._installer is not None and self._installer.poll() is None

    def status(self) -> dict:
        current = current_version()
        supported = windows_supported() and current is not None
        release = latest_release(current) if supported else None
        return {"current": current, "supported": supported, "latest": release.tag if release else None,
                "digest": release.digest if release else None, "setupRunning": self.setup_running()}

    def open_setup(self, tag: str, digest: str):
        if not windows_supported() or current_version() is None:
            raise UpdateError("Η ενημέρωση είναι διαθέσιμη μόνο σε έκδοση Windows.")
        if self.setup_running():
            raise UpdateError("Ο εγκαταστάτης ενημέρωσης είναι ήδη ανοιχτός.")
        current = current_version()
        if version_key(tag) <= version_key(current):
            raise UpdateError("Μόνο νεότερη έκδοση μπορεί να εγκατασταθεί.")
        release = latest_release(current)
        if not release or release.tag != tag or release.digest != digest:
            raise UpdateError("Η διαθέσιμη έκδοση άλλαξε. Έλεγξε ξανά για ενημερώσεις.")
        verify_checksum(release)
        directory = Path(tempfile.mkdtemp(prefix="WriterUpdate-"))
        installer = directory / SETUP
        try:
            with installer.open("xb") as file:
                actual, size = fetch(release.setup_url, min(MAX_SETUP, release.size), file)
            if actual != release.digest or size != release.size:
                raise UpdateError("Η επαλήθευση SHA-256 απέτυχε.")
            # The official unsigned installer presents its existing setup UI.
            # No shell, verification-only switches, or elevation request.
            self._installer = subprocess.Popen([str(installer)], cwd=directory, shell=False)
        except (OSError, UpdateError):
            shutil.rmtree(directory, ignore_errors=True)
            raise
        def cleanup(process, path):
            process.wait()
            shutil.rmtree(path, ignore_errors=True)
        threading.Thread(target=cleanup, args=(self._installer, directory), daemon=True).start()
