"""Verify the frozen Windows distribution, then write a single portable ZIP."""

import hashlib
import json
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BUNDLE = ROOT / "dist" / "DropDeskXP"
EXE = BUNDLE / "DropDeskXP.exe"
OUT = ROOT / "release"


def smoke_test():
    report = OUT / "self-test.json"
    if sys.platform == "win32":
        subprocess.run([str(EXE), "--self-test", str(report)], check=True, timeout=180, cwd=BUNDLE)
    elif len(sys.argv) == 3 and sys.argv[1] == "--wine":
        subprocess.run(
            [sys.argv[2], str(EXE), "--self-test", "Z:" + str(report).replace("/", "\\")],
            check=True,
            timeout=180,
            cwd=BUNDLE,
        )
    else:
        raise SystemExit("Use build.ps1 on Windows x64")
    result = json.loads(report.read_text(encoding="utf-8"))
    if not (
        result["ok"]
        and result["platform"] == "win32"
        and result["frozen"]
        and result["matches"] == 1
        and result["gain"] == 480
        and result["left"] == 0
        and result["weekly_from_replay"] == 0
    ):
        raise SystemExit("Unexpected self-test result")
    return result


def write_archive(version):
    dest = OUT / f"DropDeskXP-{version}-Windows-x64.zip"
    with zipfile.ZipFile(dest, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for path in sorted(BUNDLE.rglob("*")):
            if not path.is_file():
                continue
            if path.suffix.lower() in (
                ".sqlite",
                ".sqlite3",
                ".db",
                ".log",
                ".key",
                ".vdf",
                ".mafile",
            ) or path.name.lower() in ("state.json", "panel.lock"):
                raise RuntimeError(f"Unwanted local file in bundle: {path.name}")
            z.write(path, path.relative_to(BUNDLE.parent))
        for path in [
            ROOT / "README.md",
            ROOT / "START.txt",
            ROOT / "requirements.txt",
            *sorted((ROOT / "docs").glob("*")),
        ]:
            if path.is_file():
                z.write(path, Path(BUNDLE.name) / path.relative_to(ROOT))
    with zipfile.ZipFile(dest) as z:
        if z.testzip() is not None:
            raise RuntimeError("Bad ZIP CRC")
        for file in (
            "DropDeskXP.exe",
            "START.txt",
            "README.md",
            "_internal/assets/tessdata/rus.traineddata",
            "_internal/assets/tessdata/eng.traineddata",
            "_internal/PySide6/plugins/platforms/qwindows.dll",
        ):
            if z.getinfo(f"DropDeskXP/{file}").file_size == 0:
                raise RuntimeError(f"Empty {file}")
    if sys.platform == "win32":
        with tempfile.TemporaryDirectory(prefix="Проверка XP ") as folder:
            with zipfile.ZipFile(dest) as z:
                z.extractall(folder)
            portable = Path(folder) / "DropDeskXP" / "DropDeskXP.exe"
            report = OUT / "portable-check.json"
            subprocess.run([str(portable), "--self-test", str(report)], check=True, timeout=180, cwd=ROOT)
            if not json.loads(report.read_text(encoding="utf-8"))["ok"]:
                raise RuntimeError("Portable launch failed")
    with dest.open("rb") as file:
        sha = hashlib.file_digest(file, "sha256").hexdigest()
    dest.with_suffix(".zip.sha256").write_text(f"{sha}  {dest.name}\n", encoding="ascii")
    print(dest.name, sha)


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    data = smoke_test()
    write_archive(data["version"])
