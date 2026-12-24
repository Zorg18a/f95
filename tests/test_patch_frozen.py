#!/usr/bin/env python3
"""End to end test of ``tools/patch_frozen.py``.

It builds a *fake* cx_Freeze style build out of the original upstream source
(``.pyc`` files inside ``lib/library.zip``), patches it with this fork and then
imports the patched modules in a subprocess, with ``sys.frozen`` set, to make
sure the russian pack is found and used.

Run with::

    python -m unittest discover -s tests -v
"""

from __future__ import annotations

import json
import os
import pathlib
import py_compile
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile

ROOT = pathlib.Path(__file__).resolve().parent.parent

# A frozen build ships compiled modules; we emulate that by compiling ours.
FROZEN_MODULES = [
    "modules/gui.py",
    "modules/db.py",
    "modules/api.py",
    "modules/callbacks.py",
    "modules/notification_proc.py",
    "common/structs.py",
    "common/meta.py",
    "main.py",
]


class PatchFrozenTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.app = pathlib.Path(self.temp.name) / "F95Checker"
        (self.app / "lib").mkdir(parents=True)
        (self.app / "resources").mkdir()
        (self.app / "F95Checker.exe").write_bytes(b"MZ fake executable")

        source = pathlib.Path(self.temp.name) / "frozen_src"
        self.archive = self.app / "lib" / "library.zip"
        with zipfile.ZipFile(self.archive, "w", zipfile.ZIP_DEFLATED) as zf:
            for relative in FROZEN_MODULES:
                original = ROOT / relative
                if not original.is_file():
                    continue
                copied = source / relative
                copied.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(original, copied)
                compiled = copied.with_suffix(".pyc")
                py_compile.compile(str(copied), cfile=str(compiled), doraise=True)
                zf.write(compiled, relative + "c")

    def tearDown(self):
        self.temp.cleanup()

    def run_patcher(self, *args: str, answer: str = "y") -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(ROOT / "tools" / "patch_frozen.py"), "--target", str(self.app), *args],
            input=answer,
            capture_output=True,
            text=True,
        )

    def test_dry_run_changes_nothing(self):
        before = self.archive.read_bytes()
        result = self.run_patcher()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("dry run", result.stdout)
        self.assertEqual(self.archive.read_bytes(), before)

    def test_patch_and_restore(self):
        result = self.run_patcher("--apply")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

        with zipfile.ZipFile(self.archive) as zf:
            names = set(zf.namelist())
        self.assertIn("modules/i18n.py", names)
        self.assertIn("modules/gui.py", names)
        self.assertNotIn("modules/gui.pyc", names)
        self.assertTrue((self.app / "resources" / "languages" / "ru" / "extra.json").is_file())
        self.assertTrue((self.app / "lib" / "library.zip.pre-ru").is_file())

        # The patched build must be able to import the localization layer and
        # find the russian pack, just like the frozen app would.
        check = (
            "import sys, json\n"
            f"sys.frozen = True\n"
            f"sys.executable = {str(self.app / 'F95Checker.exe')!r}\n"
            f"sys.path.insert(0, {str(self.archive)!r})\n"
            "from modules import i18n\n"
            "pack = i18n.load('ru')\n"
            "print(json.dumps([pack.translate('Settings'), pack.translate('Total games count: 5')], ensure_ascii=False))\n"
        )
        environment = dict(os.environ)
        environment.pop("PYTHONPATH", None)
        run = subprocess.run([sys.executable, "-c", check], capture_output=True, text=True, cwd=str(self.app), env=environment)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(json.loads(run.stdout), ["Настройки", "Всего игр: 5"])

        restored = self.run_patcher("--restore")
        self.assertEqual(restored.returncode, 0, restored.stderr)
        with zipfile.ZipFile(self.archive) as zf:
            self.assertIn("modules/gui.pyc", set(zf.namelist()))
        self.assertFalse((self.app / "resources" / "languages").exists())


class PlanTest(unittest.TestCase):
    def test_missing_build_is_reported(self):
        with tempfile.TemporaryDirectory() as temp:
            result = subprocess.run(
                [sys.executable, str(ROOT / "tools" / "patch_frozen.py"), "--target", temp],
                capture_output=True,
                text=True,
            )
        self.assertEqual(result.returncode, 1)
        self.assertIn("could not find", result.stderr)


if __name__ == "__main__":
    unittest.main()
