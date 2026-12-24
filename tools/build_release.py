#!/usr/bin/env python3
"""Build the downloadable archives for the russian localization.

Two archives are produced in ``release/`` (git-ignored, never committed):

``F95Checker-<version>-ru-patch-kit.zip``
    Everything needed to add russian to an already built official release:
    the localized modules, the translation pack, ``PATCH-RU.bat`` and the two
    patchers (python + powershell).  ~150 kB.

``F95Checker-<version>-ru-source.zip``
    The full source tree with ``RUN-RU.bat`` for running from source.

Usage::

    python tools/build_release.py
    python tools/build_release.py --verify   # also smoke test the archives
"""

from __future__ import annotations

import argparse
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
RELEASE = ROOT / "release"
ASSETS = ROOT / "tools" / "release"

PATCHED_MODULES = [
    "common/structs.py",
    "modules/api.py",
    "modules/callbacks.py",
    "modules/db.py",
    "modules/gui.py",
    "modules/i18n.py",
    "modules/notification_proc.py",
]

# Files that must use windows line endings inside the archives.
CRLF_SUFFIXES = {".bat", ".txt", ".ps1", ".md"}
BOM_SUFFIXES = {".txt"}


def version() -> str:
    match = re.search(r'^version\s*=\s*"([^"]+)"', (ROOT / "common" / "meta.py").read_text(encoding="utf-8"), re.M)
    return match.group(1) if match else "0.0.0"


def stage_file(source: pathlib.Path, destination: pathlib.Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    data = source.read_bytes()
    if destination.suffix.lower() in CRLF_SUFFIXES:
        data = data.removeprefix(b"\xef\xbb\xbf").replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
        if destination.suffix.lower() in BOM_SUFFIXES:
            data = b"\xef\xbb\xbf" + data
    destination.write_bytes(data)


def write_archive(root: pathlib.Path, target: pathlib.Path) -> None:
    if target.exists():
        target.unlink()
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(root.rglob("*")):
            if path.is_file():
                archive.write(path, path.relative_to(root).as_posix())
    size = target.stat().st_size / 1024
    print(f"wrote {target.relative_to(ROOT)} ({size:.0f} kB)")


def build_kit(build_version: str) -> pathlib.Path:
    name = f"F95Checker-{build_version}-ru-patch-kit"
    with tempfile.TemporaryDirectory() as temp:
        root = pathlib.Path(temp) / name
        for relative in PATCHED_MODULES:
            stage_file(ROOT / relative, root / relative)
        stage_file(ROOT / "tools" / "patch_frozen.py", root / "tools" / "patch_frozen.py")
        stage_file(ROOT / "tools" / "patch_frozen.ps1", root / "tools" / "patch_frozen.ps1")
        stage_file(ROOT / "docs" / "LOCALIZATION.ru.md", root / "docs" / "LOCALIZATION.ru.md")
        stage_file(ASSETS / "PATCH-RU.bat", root / "PATCH-RU.bat")
        stage_file(ASSETS / "README-RU-patch.txt", root / "README-RU.txt")
        for language in sorted((ROOT / "resources" / "languages").iterdir()):
            if not language.is_dir():
                continue
            for file in sorted(language.glob("*.json")):
                stage_file(file, root / "resources" / "languages" / language.name / file.name)
        target = RELEASE / f"{name}.zip"
        write_archive(pathlib.Path(temp), target)
        return target


def build_source(build_version: str) -> pathlib.Path:
    name = f"F95Checker-{build_version}-ru-source"
    with tempfile.TemporaryDirectory() as temp:
        root = pathlib.Path(temp) / name
        files = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split()
        for relative in files:
            source = ROOT / relative
            if source.is_file():
                stage_file(source, root / relative)
        stage_file(ASSETS / "RUN-RU.bat", root / "RUN-RU.bat")
        stage_file(ASSETS / "README-RU-source.txt", root / "README-RU.txt")
        target = RELEASE / f"{name}.zip"
        write_archive(pathlib.Path(temp), target)
        return target


def verify(kit: pathlib.Path, source: pathlib.Path) -> int:
    problems = 0
    with tempfile.TemporaryDirectory() as temp:
        workspace = pathlib.Path(temp)
        shutil.unpack_archive(str(source), str(workspace / "src"))
        source_root = next((workspace / "src").iterdir())
        result = subprocess.run(
            [sys.executable, "-m", "unittest", "discover", "-s", "tests"],
            cwd=source_root, capture_output=True, text=True,
        )
        if result.returncode:
            problems += 1
            print("source archive: tests failed\n" + result.stdout[-2000:] + result.stderr[-2000:])
        else:
            print("source archive: tests ok")
        check = subprocess.run(
            [sys.executable, "tools/build_pack.py", "--check", "--lang", "ru"],
            cwd=source_root, capture_output=True, text=True,
        )
        if check.returncode:
            problems += 1
            print("source archive: pack check failed\n" + check.stdout[-2000:])
        else:
            print("source archive: pack check ok")

        # Fake frozen build -> patch it with the kit -> import from the archive.
        import py_compile

        app = workspace / "app"
        (app / "lib").mkdir(parents=True)
        (app / "F95Checker.exe").write_bytes(b"MZ")
        staged = workspace / "pyc"
        modules = ["modules/gui.py", "modules/db.py", "modules/api.py", "modules/callbacks.py",
                   "modules/notification_proc.py", "common/structs.py", "common/meta.py", "main.py"]
        with zipfile.ZipFile(app / "lib" / "library.zip", "w", zipfile.ZIP_DEFLATED) as archive:
            for relative in modules:
                copy = staged / relative
                copy.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source_root / relative, copy)
                compiled = copy.with_suffix(".pyc")
                py_compile.compile(str(copy), cfile=str(compiled), doraise=True)
                archive.write(compiled, relative + "c")
        shutil.unpack_archive(str(kit), str(app))
        kit_root = next((app).glob(f"F95Checker-*-ru-patch-kit"))
        result = subprocess.run(
            [sys.executable, "tools/patch_frozen.py", "--target", str(app), "--apply", "--yes"],
            cwd=kit_root, capture_output=True, text=True,
        )
        if result.returncode:
            problems += 1
            print("patch kit: patcher failed\n" + result.stdout[-2000:] + result.stderr[-2000:])
            return problems
        probe = (
            "import sys\n"
            "sys.frozen = True\n"
            f"sys.executable = {str(app / 'F95Checker.exe')!r}\n"
            f"sys.path.insert(0, {str(app / 'lib' / 'library.zip')!r})\n"
            "from modules import i18n\n"
            "print(i18n.load('ru').translate('Settings'))\n"
        )
        result = subprocess.run([sys.executable, "-c", probe], cwd=str(app), capture_output=True, text=True)
        if result.returncode or "Настройки" not in result.stdout:
            problems += 1
            print("patch kit: patched build can not load the russian pack\n" + result.stdout + result.stderr)
        else:
            print("patch kit: patched build speaks russian")
    return problems


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--verify", action="store_true", help="smoke test the produced archives")
    args = parser.parse_args()

    build_version = version()
    RELEASE.mkdir(exist_ok=True)
    (RELEASE / ".gitignore").write_text("*.zip\n", encoding="utf-8")
    kit = build_kit(build_version)
    source = build_source(build_version)
    if args.verify:
        problems = verify(kit, source)
        if problems:
            print(f"\n{problems} problem(s) found", file=sys.stderr)
            return 1
        print("\nall archives verified")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
