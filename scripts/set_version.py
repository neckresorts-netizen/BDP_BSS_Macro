"""Set the application version from a release tag before a Windows build."""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SEMVER = re.compile(r"^\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?$")


def main() -> int:
    if len(sys.argv) != 2:
        print("Usage: python scripts/set_version.py X.Y.Z[-prerelease]")
        return 2
    version = sys.argv[1].removeprefix("v")
    if not SEMVER.fullmatch(version):
        print(f"Invalid version: {version!r}")
        return 2

    core = version.split("-", 1)[0]
    numbers = tuple(int(part) for part in core.split("."))
    version_info = ROOT / "version_info.py"
    source = version_info.read_text(encoding="utf-8")
    source, count = re.subn(r'^VERSION\s*=\s*"[^"]+"', f'VERSION = "{version}"', source, count=1, flags=re.M)
    if count != 1:
        raise RuntimeError("Could not locate VERSION in version_info.py")
    version_info.write_text(source, encoding="utf-8")

    file_version = ", ".join(str(n) for n in numbers) + (", 0" if len(numbers) == 3 else "")
    # PyInstaller's version resource requires four integer components.
    file_version = ", ".join(str(n) for n in numbers) + ", 0"
    text = f'''VSVersionInfo(\n  ffi=FixedFileInfo(\n    filevers=({file_version}),\n    prodvers=({file_version}),\n    mask=0x3F,\n    flags=0x0,\n    OS=0x40004,\n    fileType=0x1,\n    subtype=0x0,\n    date=(0, 0)\n  ),\n  kids=[\n    StringFileInfo([\n      StringTable(\n        '040904B0',\n        [StringStruct('CompanyName', 'Big_eyes101'),\n         StringStruct('FileDescription', 'BDP BSS Macro'),\n         StringStruct('FileVersion', '{version}'),\n         StringStruct('InternalName', 'BDP BSS Macro'),\n         StringStruct('OriginalFilename', 'BDP BSS Macro.exe'),\n         StringStruct('ProductName', 'BDP BSS Macro'),\n         StringStruct('ProductVersion', '{version}')]\n      )\n    ]),\n    VarFileInfo([VarStruct('Translation', [1033, 1200])])\n  ]\n)\n'''
    (ROOT / "version_info.txt").write_text(text, encoding="utf-8")
    print(f"Set application version to {version}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
