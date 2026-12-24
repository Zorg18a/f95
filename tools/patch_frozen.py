#!/usr/bin/env python3
"""Patch an already extracted official F95Checker build with this fork's code.

The official ``F95Checker-Windows.zip`` release is a cx_Freeze "frozen" build:
the python modules are shipped as compiled ``.pyc`` files, either inside
``lib/library.zip`` or as plain folders inside ``lib/``. Python prefers a source
file over a compiled one, so dropping our localized ``.py`` files next to (or
instead of) them makes the app use them on the next start - no rebuild, no
compiler, no need to match the python version exactly.

Usage::

    # see what would happen, change nothing (default)
    python tools/patch_frozen.py --target "C:/Games/F95Checker"

    # do it, a backup is created next to the patched files
    python tools/patch_frozen.py --target "C:/Games/F95Checker" --apply

    # undo it
    python tools/patch_frozen.py --target "C:/Games/F95Checker" --restore

The app data (games, settings, login) lives outside of the app folder and is
never touched by this tool.
"""

from __future__ import annotations

import argparse
import json
import pathlib
import shutil
import sys
import zipfile

ROOT = pathlib.Path(__file__).resolve().parent.parent

# Modules that this fork changes or adds. Everything else is left untouched.
PATCHED_MODULES = [
    "common/structs.py",
    "modules/api.py",
    "modules/callbacks.py",
    "modules/db.py",
    "modules/gui.py",
    "modules/i18n.py",
    "modules/notification_proc.py",
]
PATCHED_RESOURCES = ["resources/languages"]

BACKUP_SUFFIX = ".pre-ru"
MANIFEST = "f95-ru-patch.json"


def find_app_root(target: pathlib.Path) -> pathlib.Path | None:
    target = target.expanduser().resolve()
    if not target.is_dir():
        return None
    candidates = [target, *[path for path in target.iterdir() if path.is_dir()]]
    for candidate in candidates:
        if list(candidate.glob("[Ff]95[Cc]hecker*.exe")) and (candidate / "lib").is_dir():
            return candidate
    return None


def stem_of(relative: str) -> str:
    return relative[: -len(".py")] if relative.endswith(".py") else relative


def package_of(relative: str) -> str | None:
    parts = relative.split("/")
    return parts[0] if len(parts) > 1 else None


def zip_entries(archive: pathlib.Path) -> set[str]:
    with zipfile.ZipFile(archive) as zf:
        return set(zf.namelist())


def find_pyc_container(app_root: pathlib.Path) -> tuple[pathlib.Path | None, pathlib.Path | None]:
    """Return (zip archive, lib folder) holding the frozen modules."""
    lib = app_root / "lib"
    archive = None
    for candidate in sorted(lib.glob("*.zip")):
        entries = zip_entries(candidate)
        if any(entry.startswith("modules/") for entry in entries):
            archive = candidate
            break
    folder = lib if (lib / "modules").is_dir() else None
    return archive, folder


def plan(app_root: pathlib.Path, archive: pathlib.Path | None, folder: pathlib.Path | None) -> list[str]:
    actions: list[str] = []
    entries = zip_entries(archive) if archive else set()
    for relative in PATCHED_MODULES:
        source = ROOT / relative
        if not source.is_file():
            actions.append(f"MISSING   {relative} (not in this checkout)")
            continue
        stem = stem_of(relative)
        targets: list[str] = []
        for suffix in (".pyc", ".py", ".pyo"):
            if f"{stem}{suffix}" in entries:
                targets.append(f"zip:{stem}{suffix}")
            if folder and (folder / f"{stem}{suffix}").is_file():
                targets.append(f"lib:{stem}{suffix}")
        state = ", ".join(targets) if targets else "new"
        actions.append(f"replace   {relative} ({state})")
    package_inits = []
    for relative in PATCHED_MODULES:
        package = package_of(relative)
        if not package:
            continue
        if archive and any(entry.startswith(f"{package}/") for entry in entries) and not any(
            entry in entries for entry in (f"{package}/__init__.py", f"{package}/__init__.pyc")
        ):
            package_inits.append(f"add       {package}/__init__.py (namespace package inside the zip)")
        if folder and (folder / package).is_dir() and not (folder / package / "__init__.py").is_file() and not (
            folder / package / "__init__.pyc"
        ).is_file():
            package_inits.append(f"add       {package}/__init__.py (namespace package in lib/)")
    actions.extend(dict.fromkeys(package_inits))
    for relative in PATCHED_RESOURCES:
        actions.append(f"copy      {relative}/ -> {app_root / relative}/")
    if not archive and not folder:
        actions.append("ERROR: no frozen modules found (no library.zip and no lib/modules)")
    return actions


def patch_archive(archive: pathlib.Path, modules: list[str], package_inits: set[str]) -> None:
    backup = archive.with_suffix(archive.suffix + BACKUP_SUFFIX)
    if not backup.is_file():
        shutil.copy2(archive, backup)
        print(f"backup    {backup.name}")
    temp = archive.with_suffix(".zip.tmp")
    obsolete = {f"{stem_of(relative)}{suffix}" for relative in modules for suffix in (".pyc", ".pyo")}
    with zipfile.ZipFile(archive) as source, zipfile.ZipFile(temp, "w", zipfile.ZIP_DEFLATED) as target:
        for item in source.infolist():
            if item.filename in obsolete:
                continue
            target.writestr(item, source.read(item.filename))
        for relative in modules:
            target.write(ROOT / relative, relative)
            print(f"added     {relative}")
        for package in sorted(package_inits):
            target.writestr(f"{package}/__init__.py", "# namespace package, created by the F95Checker russian patch\n")
            print(f"added     {package}/__init__.py")
    shutil.move(temp, archive)


def patch_folder(folder: pathlib.Path, modules: list[str], package_inits: set[str]) -> None:
    for relative in modules:
        destination = folder / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / relative, destination)
        for suffix in (".pyc", ".pyo"):
            stale = destination.with_suffix(suffix)
            if stale.is_file():
                stale.rename(stale.with_suffix(stale.suffix + BACKUP_SUFFIX))
                print(f"moved     {stale.relative_to(folder)} -> {stale.name}{BACKUP_SUFFIX}")
        print(f"copied    {destination.relative_to(folder.parent)}")
    for package in sorted(package_inits):
        init = folder / package / "__init__.py"
        if not init.is_file():
            init.write_text("# namespace package, created by the F95Checker russian patch\n", encoding="utf-8")
            print(f"created   {init.relative_to(folder.parent)}")


def apply_patch(app_root: pathlib.Path, archive: pathlib.Path | None, folder: pathlib.Path | None) -> int:
    entries = zip_entries(archive) if archive else set()
    modules_zip = [relative for relative in PATCHED_MODULES if (ROOT / relative).is_file() and (
        archive and (f"{stem_of(relative)}.pyc" in entries or f"{stem_of(relative)}.py" in entries
                     or any(entry.startswith(f"{package_of(relative)}/") for entry in entries))
    )]
    modules_dir = [relative for relative in PATCHED_MODULES if (ROOT / relative).is_file() and folder and (
        (folder / f"{stem_of(relative)}.pyc").is_file() or (folder / f"{stem_of(relative)}.py").is_file()
    )]

    package_inits: set[str] = set()
    for relative in modules_zip:
        package = package_of(relative)
        if package and not any(entry in entries for entry in (f"{package}/__init__.py", f"{package}/__init__.pyc")):
            package_inits.add(package)

    if modules_zip and archive:
        patch_archive(archive, modules_zip, package_inits)
    if modules_dir and folder:
        folder_inits = {package_of(relative) for relative in modules_dir if package_of(relative)}
        patch_folder(folder, modules_dir, folder_inits)

    for relative in PATCHED_RESOURCES:
        source_dir = ROOT / relative
        target_dir = app_root / relative
        if not source_dir.is_dir():
            continue
        for file in sorted(source_dir.rglob("*")):
            if file.is_dir():
                continue
            destination = target_dir / file.relative_to(source_dir)
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(file, destination)
            print(f"copied    {destination.relative_to(app_root)}")

    (app_root / MANIFEST).write_text(
        json.dumps(
            {
                "patched": True,
                "archive_modules": modules_zip,
                "folder_modules": modules_dir,
                "resources": PATCHED_RESOURCES,
                "archive": archive.name if archive else None,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    return 0


def restore(app_root: pathlib.Path, archive: pathlib.Path | None, folder: pathlib.Path | None) -> int:
    restored = False
    if archive:
        backup = archive.with_suffix(archive.suffix + BACKUP_SUFFIX)
        if backup.is_file():
            shutil.move(backup, archive)
            print(f"restored  {archive.name}")
            restored = True
    if folder:
        for stale in folder.rglob(f"*{BACKUP_SUFFIX}"):
            original = stale.with_suffix("")
            shutil.move(stale, original)
            print(f"restored  {original.relative_to(folder.parent)}")
            restored = True
        for init in folder.glob("*/__init__.py"):
            if "russian patch" in init.read_text(encoding="utf-8", errors="ignore"):
                init.unlink()
                print(f"removed   {init.relative_to(folder.parent)}")
        for relative in PATCHED_MODULES:
            candidate = folder / relative
            if candidate.is_file() and "from modules import" in candidate.read_text(encoding="utf-8", errors="ignore"):
                candidate.unlink()
                print(f"removed   {candidate.relative_to(folder.parent)}")
    manifest = app_root / MANIFEST
    if manifest.is_file():
        manifest.unlink()
    languages = app_root / "resources" / "languages"
    if languages.is_dir():
        shutil.rmtree(languages)
        print("removed   resources/languages")
        restored = True
    return 0 if restored else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--target", required=True, help="folder with F95Checker.exe (or its parent)")
    parser.add_argument("--apply", action="store_true", help="actually modify the build")
    parser.add_argument("--restore", action="store_true", help="undo a previous patch")
    parser.add_argument("--yes", action="store_true", help="do not ask for confirmation")
    args = parser.parse_args()

    app_root = find_app_root(pathlib.Path(args.target))
    if app_root is None:
        print(f"could not find a frozen F95Checker build in {args.target}", file=sys.stderr)
        print("expected F95Checker.exe together with a lib/ folder", file=sys.stderr)
        return 1
    archive, folder = find_pyc_container(app_root)
    if archive is None and folder is None:
        print(f"could not find the frozen modules in {app_root / 'lib'}", file=sys.stderr)
        return 1
    print(f"app:      {app_root}")
    if archive:
        print(f"archive:  {archive.relative_to(app_root)}")
    if folder:
        print(f"folder:   {folder.relative_to(app_root)}")

    if args.restore:
        return restore(app_root, archive, folder)

    for action in plan(app_root, archive, folder):
        print("  " + action)

    if not args.apply:
        print()
        print("dry run, nothing changed. Add --apply to patch this build.")
        return 0

    if not args.yes and input("Patch this build? [y/N] ").strip().lower() not in ("y", "yes", "д", "да"):
        print("aborted")
        return 1
    return apply_patch(app_root, archive, folder)


if __name__ == "__main__":
    raise SystemExit(main())
