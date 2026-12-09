"""Add a verified GitHub Release installer to the public update manifest."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path
from urllib.parse import urlparse

VERSION_RE = re.compile(r"^\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?$")
HASH_RE = re.compile(r"^[0-9a-fA-F]{64}$")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--version", required=True)
    parser.add_argument("--channel", choices=("stable", "beta"), required=True)
    parser.add_argument("--installer-url", required=True)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--notes", default="See the GitHub release page for release notes.")
    parser.add_argument("--manifest", default="updates.json")
    args = parser.parse_args()

    version = args.version.removeprefix("v")
    inferred_channel = "beta" if re.search(r"(?i)(^|[-.])beta([.-]|$)", version) else "stable"
    if args.channel != inferred_channel:
        parser.error(f"--channel must be {inferred_channel} for version {version!r}")
    if not VERSION_RE.fullmatch(version):
        parser.error("--version must be SemVer-like: X.Y.Z[-prerelease]")
    if not HASH_RE.fullmatch(args.sha256):
        parser.error("--sha256 must contain exactly 64 hexadecimal characters")
    parsed = urlparse(args.installer_url)
    if parsed.scheme != "https" or parsed.hostname != "github.com" or "/releases/download/" not in parsed.path:
        parser.error("--installer-url must be a GitHub HTTPS release-asset URL")

    manifest_path = Path(args.manifest)
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    else:
        manifest = {"schema_version": 1, "releases": []}
    if not isinstance(manifest, dict) or not isinstance(manifest.get("releases"), list):
        raise ValueError("Update manifest must contain a releases array")

    release = {
        "version": version,
        "channel": args.channel,
        "installer_url": args.installer_url,
        "sha256": args.sha256.lower(),
        "notes": args.notes.strip()[:12000],
    }
    releases = [r for r in manifest["releases"] if not (isinstance(r, dict) and r.get("version") == version)]
    releases.append(release)
    manifest["schema_version"] = 1
    manifest["releases"] = releases
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Published {version} ({args.channel}) to {manifest_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
