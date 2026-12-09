"""Secure, opt-in update checking and installer downloading for BDP BSS Macro."""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import tempfile
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from urllib.parse import urlsplit

from PySide6.QtCore import QThread, Signal


MAX_MANIFEST_BYTES = 2 * 1024 * 1024
MAX_INSTALLER_BYTES = 500 * 1024 * 1024
CHUNK_SIZE = 256 * 1024


def resource_path(relative_path: str) -> Path:
    bundle_dir = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return bundle_dir / relative_path


def read_update_config() -> dict:
    path = resource_path("update_config.json")
    try:
        with path.open("r", encoding="utf-8") as handle:
            data = json.load(handle)
    except FileNotFoundError:
        return {"manifest_url": ""}
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Could not read update_config.json: {exc}") from exc
    if not isinstance(data, dict):
        raise RuntimeError("update_config.json must contain a JSON object.")
    return data


def get_manifest_url() -> str:
    url = str(read_update_config().get("manifest_url", "")).strip()
    if not url or "YOUR_GITHUB_USERNAME" in url or "YOUR_REPOSITORY" in url:
        raise RuntimeError(
            "Updates are not configured yet. The project owner must set the "
            "manifest_url in update_config.json and rebuild the installer."
        )
    parsed = urlsplit(url)
    if parsed.scheme != "https" or parsed.hostname != "raw.githubusercontent.com":
        raise RuntimeError("The update manifest must be hosted on raw.githubusercontent.com over HTTPS.")
    expected_path = "/neckresorts-netizen/BDP_BSS_Macro/main/updates.json"
    if parsed.path.rstrip("/") != expected_path:
        raise RuntimeError("The update manifest URL does not point to this project's main/updates.json feed.")
    return url


def version_key(version: str) -> tuple:
    """Return a SemVer-like ordering key (including beta/alpha suffixes)."""
    match = re.match(
        r"^[vV]?(\d+)\.(\d+)\.(\d+)(?:-([0-9A-Za-z.-]+))?(?:\+[0-9A-Za-z.-]+)?$",
        version,
    )
    if not match:
        raise ValueError(f"Invalid version format: {version!r}. Expected X.Y.Z[-prerelease].")
    core = tuple(int(part) for part in match.groups()[:3])
    prerelease = match.group(4)
    if prerelease is None:
        return core + (1, ())  # A final release sorts after its prereleases.
    identifiers = tuple(
        (0, int(part)) if part.isdigit() else (1, part.lower())
        for part in prerelease.split(".")
    )
    return core + (0, identifiers)


def fetch_releases(manifest_url: str) -> list[dict]:
    request = Request(
        manifest_url,
        headers={"User-Agent": "BDP-BSS-Macro-Updater/1.0", "Accept": "application/json"},
    )
    try:
        with urlopen(request, timeout=8) as response:
            final_url = response.geturl()
            if not final_url.lower().startswith("https://"):
                raise RuntimeError("The update manifest redirected to a non-HTTPS address.")
            raw = response.read(MAX_MANIFEST_BYTES + 1)
    except (HTTPError, URLError, TimeoutError, OSError) as exc:
        raise RuntimeError(f"Could not contact the update server: {exc}") from exc

    if len(raw) > MAX_MANIFEST_BYTES:
        raise RuntimeError("The update manifest is unexpectedly large.")
    try:
        manifest = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RuntimeError("The update server returned invalid JSON.") from exc

    if not isinstance(manifest, dict) or not isinstance(manifest.get("releases"), list):
        raise RuntimeError("The update manifest must contain a 'releases' array.")

    releases = []
    for raw_release in manifest["releases"][:1000]:
        if not isinstance(raw_release, dict):
            continue
        version = str(raw_release.get("version", "")).strip()
        channel = str(raw_release.get("channel", "stable")).strip().lower()
        installer_url = str(raw_release.get("installer_url", "")).strip()
        notes = str(raw_release.get("notes", "No release notes provided.")).strip()
        sha256 = str(raw_release.get("sha256", "")).strip().lower()
        history_only = bool(raw_release.get("history_only", False))
        try:
            vkey = version_key(version)
        except ValueError:
            continue
        if channel not in ("stable", "beta"):
            continue
        if not history_only:
            parsed_installer = urlsplit(installer_url)
            if (
                parsed_installer.scheme != "https"
                or parsed_installer.hostname != "github.com"
                or "/releases/download/" not in parsed_installer.path
            ):
                continue
        releases.append({
            "version": version,
            "channel": channel,
            "installer_url": installer_url,
            "sha256": sha256,
            "sha256_valid": bool(re.fullmatch(r"[0-9a-f]{64}", sha256)) and not history_only,
            "history_only": history_only,
            "notes": notes[:12000],
            "_version_key": vkey,
        })

    releases.sort(key=lambda item: item["_version_key"], reverse=True)
    return releases


class UpdateCheckWorker(QThread):
    completed = Signal(object)
    failed = Signal(str)

    def run(self):
        try:
            releases = fetch_releases(get_manifest_url())
            if not self.isInterruptionRequested():
                self.completed.emit(releases)
        except Exception as exc:
            if not self.isInterruptionRequested():
                self.failed.emit(str(exc))


class InstallerDownloadWorker(QThread):
    progress = Signal(int)
    completed = Signal(str)
    failed = Signal(str)

    def __init__(self, release: dict, parent=None):
        super().__init__(parent)
        self.release = release

    def run(self):
        partial_path = None
        try:
            release = self.release
            expected_hash = str(release.get("sha256", "")).lower()
            if not re.fullmatch(r"[0-9a-f]{64}", expected_hash):
                raise RuntimeError("This release has no valid SHA-256 checksum. Installation was blocked.")

            url = str(release.get("installer_url", ""))
            parsed_url = urlsplit(url)
            if (
                parsed_url.scheme != "https"
                or parsed_url.hostname != "github.com"
                or "/releases/download/" not in parsed_url.path
            ):
                raise RuntimeError("The installer must be a GitHub HTTPS release asset URL.")

            safe_version = re.sub(r"[^0-9A-Za-z.-]", "_", str(release.get("version", "unknown")))
            destination = Path(tempfile.gettempdir()) / f"BDP_BSS_Macro_Setup_{safe_version}.exe"
            partial_path = destination.with_suffix(destination.suffix + ".download")

            request = Request(url, headers={"User-Agent": "BDP-BSS-Macro-Updater/1.0"})
            digest = hashlib.sha256()
            downloaded = 0
            with urlopen(request, timeout=8) as response, partial_path.open("wb") as output:
                final_url = response.geturl()
                final_host = urlsplit(final_url).hostname or ""
                if not final_url.lower().startswith("https://") or not (
                    final_host == "github.com" or final_host.endswith(".githubusercontent.com")
                ):
                    raise RuntimeError("The installer redirected outside GitHub's HTTPS download hosts.")
                content_length = response.headers.get("Content-Length")
                expected_size = int(content_length) if content_length and content_length.isdigit() else None
                if expected_size and expected_size > MAX_INSTALLER_BYTES:
                    raise RuntimeError("The installer is larger than the 500 MB safety limit.")

                while True:
                    if self.isInterruptionRequested():
                        raise RuntimeError("The update download was cancelled because the app is closing.")
                    chunk = response.read(CHUNK_SIZE)
                    if not chunk:
                        break
                    downloaded += len(chunk)
                    if downloaded > MAX_INSTALLER_BYTES:
                        raise RuntimeError("The installer is larger than the 500 MB safety limit.")
                    output.write(chunk)
                    digest.update(chunk)
                    if expected_size:
                        self.progress.emit(min(99, int(downloaded * 100 / expected_size)))

            if digest.hexdigest().lower() != expected_hash:
                raise RuntimeError("The installer checksum did not match the release manifest. The file was rejected.")
            os.replace(partial_path, destination)
            self.progress.emit(100)
            self.completed.emit(str(destination))
        except Exception as exc:
            if partial_path:
                try:
                    partial_path.unlink(missing_ok=True)
                except OSError:
                    pass
            if not self.isInterruptionRequested():
                self.failed.emit(str(exc))
