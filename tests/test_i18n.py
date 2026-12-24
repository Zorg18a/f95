#!/usr/bin/env python3
"""Tests for the localization layer (``modules/i18n.py``) and the russian pack.

Run with::

    python -m unittest discover -s tests -v
"""

from __future__ import annotations

import json
import pathlib
import sys
import time
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

from modules import i18n  # noqa: E402
import build_pack  # noqa: E402
import extract_strings  # noqa: E402

LANG_DIR = ROOT / "resources" / "languages"
TECHNICAL_KEYS = {
    # imgui ids and version dumps that must stay in english
    "{0}###{1}_finished",
    "{0}###{1}_installed",
    "{0}###move_tab_-1",
    "F95Checker",
    "Python {0}.{1}.{2}",
    "OpenGL {0}.{1},  Py {2}",
    "GLFW {0},  Py {1}",
    "ImGui {0},  Py {1}",
    "Qt {0},  Py {1}",
    "{0} ({1})###tab_-1",
    "{0} {1} ({2})###tab_{3}",
    "{0}###label_sort_{1}",
    "{0}CustomNone",
    "\nDonor DDL:\n",
}


class PluralTest(unittest.TestCase):
    def test_russian_categories(self):
        cases = {1: "one", 21: "one", 101: "one", 2: "few", 4: "few", 23: "few", 0: "many", 5: "many", 11: "many", 12: "many", 111: "many"}
        for number, expected in cases.items():
            self.assertEqual(i18n.plural_category_ru(number), expected, number)

    def test_tr_plural(self):
        forms = {"one": "{0} игра", "few": "{0} игры", "many": "{0} игр"}
        language = i18n.Language("ru")
        language.add("{0} games", forms)
        language.finalize()
        self.assertEqual(language.translate("1 games"), "1 игра")
        self.assertEqual(language.translate("3 games"), "3 игры")
        self.assertEqual(language.translate("11 games"), "11 игр")


class TranslateTest(unittest.TestCase):
    def setUp(self):
        self.language = i18n.load("ru")

    def test_plain_strings(self):
        self.assertEqual(self.language.translate("Settings"), "Настройки")
        self.assertEqual(self.language.translate("Installed:"), "Установлено:")

    def test_unknown_strings_pass_through(self):
        for text in ("Some random game name", "", "F95zone", "Ren'Py"):
            self.assertEqual(self.language.translate(text), text)

    def test_templates(self):
        self.assertEqual(self.language.translate("Selected games: 7"), "Выбрано игр: 7")
        self.assertEqual(self.language.translate("Total games count: 42"), "Всего игр: 42")
        self.assertEqual(self.language.translate("\ue000 Play"), "\ue000 Играть")

    def test_plural_templates(self):
        self.assertEqual(self.language.translate("You have 1 unread alerts!"), "У вас 1 непрочитанное оповещение!")
        self.assertEqual(self.language.translate("You have 3 unread alerts!"), "У вас 3 непрочитанных оповещения!")
        self.assertEqual(self.language.translate("You have 12 unread alerts!"), "У вас 12 непрочитанных оповещений!")

    def test_labels_keep_imgui_ids(self):
        self.assertEqual(self.language.translate_label("Settings"), "Настройки##Settings")
        self.assertEqual(self.language.translate_label("Finished###tab_-1"), "Завершено###tab_-1")
        self.assertEqual(self.language.translate_label("###popup_123"), "###popup_123")
        # Untranslated labels stay exactly as they are
        self.assertEqual(self.language.translate_label("Some Game"), "Some Game")

    def test_placeholder_inside_first_word(self):
        # "Thread{0} not found" -> the plural "s" is a second placeholder that
        # russian does not need; both the singular and plural forms must match.
        self.assertEqual(self.language.translate("Thread not found"), "Тема не найдена")
        self.assertEqual(self.language.translate("Threads not found"), "Тема не найдена")

    def test_icon_labels_keep_the_glyph(self):
        # Tab labels are built as ``icons.x + " Changelog###changelog"``
        self.assertEqual(
            self.language.translate("\ue0d7 Changelog###changelog"),
            "\ue0d7 Журнал изменений###changelog",
        )

    def test_singular_and_plural_titles(self):
        self.assertEqual(self.language.translate("Remove game"), "Удалить игру")
        self.assertEqual(self.language.translate("Remove games"), "Удалить игры")

    def test_cache_returns_same_result(self):
        first = self.language.translate("Settings")
        second = self.language.translate("Settings")
        self.assertIs(first, second)


class FormatTest(unittest.TestCase):
    def test_trf(self):
        i18n.set_language("ru")
        message = i18n.trf("{0} new game{1} been added to your library.\nMake sure to refresh to grab all the game details.", 1, "")
        self.assertIn("добавлена 1 новая игра", message)
        self.assertNotIn("{0}", message)

    def test_trf_plural(self):
        i18n.set_language("ru")
        for number, word in ((1, "элемент"), (3, "элемента"), (9, "элементов")):
            message = i18n.trf("{0} item{1} in your library {2} received updates!", number, "", "")
            self.assertIn(word, message, message)

    def test_tr_pos(self):
        i18n.set_language("ru")
        template = i18n.tr_pos('Status changed from "{}" to "{}"')
        self.assertEqual(template.format("Old", "New"), "Статус изменён с «Old» на «New»")


class PackTest(unittest.TestCase):
    def test_every_pack_loads(self):
        for directory in sorted(path for path in LANG_DIR.iterdir() if path.is_dir()):
            pack = i18n.load(directory.name)
            self.assertIsNot(pack, i18n.english, directory)
            self.assertTrue(pack.strings, directory)

    def test_no_empty_translations(self):
        for file in sorted((LANG_DIR / "ru").glob("*.json")):
            if file.stem == "meta":
                continue
            data = json.loads(file.read_text(encoding="utf-8"))
            for source, translation in data["strings"].items():
                self.assertTrue(translation, f"{file.name}: {source!r} is empty")
                if isinstance(translation, dict):
                    self.assertTrue(any(translation.values()), f"{file.name}: {source!r}")

    def test_placeholders_are_preserved(self):
        import re

        placeholder = re.compile(r"\{(\d+)\}")
        for file in sorted((LANG_DIR / "ru").glob("*.json")):
            if file.stem == "meta":
                continue
            data = json.loads(file.read_text(encoding="utf-8"))
            for source, translation in data["strings"].items():
                values = [translation] if isinstance(translation, str) else list(translation.values())
                for value in values:
                    self.assertLessEqual(
                        set(placeholder.findall(value)),
                        set(placeholder.findall(source)),
                        f"{file.name}: {source!r} -> {value!r}",
                    )

    def test_coverage(self):
        entries = build_pack.sorted_entries()
        pack = extract_strings.load_pack(LANG_DIR / "ru")
        missing = [entry["text"] for entry in entries if entry["text"] not in pack and entry["text"] not in TECHNICAL_KEYS]
        self.assertLessEqual(len(missing), 5, missing)

    def test_russian_is_actually_russian(self):
        pack = i18n.load("ru")
        for source in ("Settings", "Refresh!", "Installed:", "Unknown", "Never"):
            translation = pack.translate(source)
            self.assertNotEqual(translation, source)
            self.assertRegex(translation, r"[А-Яа-яЁё]")


class InstallTest(unittest.TestCase):
    """The imgui wrapper must translate arguments without breaking signatures."""

    def setUp(self):
        calls = []

        def make(name, result=None):
            def function(*args, **kwargs):
                calls.append((name, args, kwargs))
                return result

            function.__name__ = name
            return function

        class DrawList:
            def __init__(self):
                self.texts = []

            def add_text(self, pos, col, text, *args, **kwargs):
                self.texts.append(text)

        draw_list = DrawList()
        fake = mock.MagicMock()
        for name in ("text", "text_disabled", "text_colored", "button", "small_button", "selectable", "checkbox",
                     "combo", "begin_combo", "input_text", "input_text_with_hint", "tree_node", "begin",
                     "begin_popup_modal", "menu_item", "progress_bar", "calc_text_size", "set_tooltip"):
            setattr(fake, name, make(name))
        fake.get_window_draw_list = make("get_window_draw_list", draw_list)
        fake.get_foreground_draw_list = make("get_foreground_draw_list", draw_list)
        self.fake = fake
        self.calls = calls
        self.draw_list = draw_list
        i18n.set_language("ru")
        i18n._installed = False
        i18n.install(fake)

    def tearDown(self):
        i18n._installed = False
        i18n.set_language("en")

    def test_text_is_translated(self):
        self.fake.text("Installed:")
        self.assertEqual(self.calls[-1][1][0], "Установлено:")

    def test_label_keeps_id(self):
        self.fake.button("Refresh!")
        self.assertEqual(self.calls[-1][1][0], "Обновить!##Refresh!")
        self.fake.checkbox("###setting_key", True)
        self.assertEqual(self.calls[-1][1][0], "###setting_key")

    def test_input_value_is_not_translated(self):
        self.fake.input_text("###notes", "Settings")
        self.assertEqual(self.calls[-1][1][1], "Settings")

    def test_combo_items_are_translated(self):
        self.fake.combo("###lang", 0, ["Settings", "Refresh!"])
        self.assertEqual(self.calls[-1][1][2], ["Настройки", "Обновить!"])

    def test_draw_list_text_is_translated(self):
        draw_list = self.fake.get_window_draw_list()
        draw_list.add_text((0, 0), 0, "Click to cancel!")
        self.assertEqual(self.draw_list.texts[-1], "Нажмите, чтобы отменить!")

    def test_install_is_idempotent(self):
        function = self.fake.text
        i18n.install(self.fake)
        self.assertIs(self.fake.text, function)


class DetectionTest(unittest.TestCase):
    def test_environment_detection(self):
        with mock.patch.dict("os.environ", {"LC_ALL": "", "LANG": "ru_RU.UTF-8", "LANGUAGE": ""}, clear=False):
            with mock.patch("os.name", "posix"):
                self.assertEqual(i18n.detect_system_language(), "ru")

    def test_unknown_language_falls_back_to_english(self):
        with mock.patch.dict("os.environ", {"LANG": "de_DE.UTF-8", "LC_ALL": "", "LANGUAGE": ""}, clear=False):
            with mock.patch("os.name", "posix"):
                self.assertEqual(i18n.detect_system_language(), "en")

    def test_auto_uses_detection(self):
        with mock.patch.dict("os.environ", {"LANG": "ru_RU.UTF-8", "LC_ALL": "", "LANGUAGE": ""}, clear=False):
            with mock.patch("os.name", "posix"):
                self.assertEqual(i18n.setup("").code, "ru")
        i18n.set_language("en")


class PerformanceTest(unittest.TestCase):
    def test_translation_is_cheap(self):
        language = i18n.load("ru")
        samples = ["Settings", "Installed:", "Some unknown game name", "Total games count: 12"] * 250
        start = time.perf_counter()
        for sample in samples:
            language.translate(sample)
        elapsed = time.perf_counter() - start
        self.assertLess(elapsed, 0.5, f"{elapsed:.3f}s for {len(samples)} lookups")


if __name__ == "__main__":
    unittest.main()
