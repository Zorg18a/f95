#!/usr/bin/env python3
"""The bundled fonts must be able to draw russian text.

``refresh_fonts()`` merges the UI font (Karla, latin only) with
``NotoSans-Regular`` and renders with the range ``0x1 - 0xfffd``, so every
cyrillic character has to exist in Noto Sans.  This test guards against
replacing the bundled font with one that silently drops cyrillic.
"""

from __future__ import annotations

import pathlib
import unittest

try:  # pragma: no cover - optional dependency
    from fontTools.ttLib import TTFont
except ImportError:  # pragma: no cover
    TTFont = None

ROOT = pathlib.Path(__file__).resolve().parent.parent
FONTS = ROOT / "resources" / "fonts"
FALLBACK_FONT = "NotoSans-Regular.27.02.2014.ttf"
MONOSPACE_FONT = "MesloLGS-Regular.1.2.ttf"
CYRILLIC = [chr(code) for code in range(0x410, 0x450)] + ["Ё", "ё"]


@unittest.skipIf(TTFont is None, "fonttools is not installed")
class FontCoverageTest(unittest.TestCase):
    def coverage(self, name: str) -> set[int]:
        path = FONTS / name
        self.assertTrue(path.is_file(), f"{name} is missing from resources/fonts")
        font = TTFont(str(path), fontNumber=0, lazy=True)
        try:
            return set(font.getBestCmap())
        finally:
            font.close()

    def test_fallback_font_has_cyrillic(self):
        cmap = self.coverage(FALLBACK_FONT)
        missing = [char for char in CYRILLIC if ord(char) not in cmap]
        self.assertEqual(missing, [], f"{FALLBACK_FONT} is missing cyrillic glyphs")

    def test_monospace_font_has_cyrillic(self):
        cmap = self.coverage(MONOSPACE_FONT)
        missing = [char for char in CYRILLIC if ord(char) not in cmap]
        self.assertEqual(missing, [], f"{MONOSPACE_FONT} is missing cyrillic glyphs")

    def test_font_range_covers_cyrillic(self):
        # refresh_fonts() uses GlyphRanges([0x1, 0xfffd, 0])
        gui = (ROOT / "modules" / "gui.py").read_text(encoding="utf-8")
        self.assertIn("noto_range  = imgui.core.GlyphRanges([0x1,            0xfffd,         0])", gui)


if __name__ == "__main__":
    unittest.main()
