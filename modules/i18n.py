"""Interface localization for F95Checker.

How it works
------------

The whole interface is drawn with ImGui, and every piece of text ends up in one
of a handful of ``imgui.*`` calls. Instead of scattering translation calls over
ten thousand lines of GUI code, this module wraps those functions once and
looks up the english source string in a language pack at draw time.

As a result:

* Translations are applied *at render time*, so switching language takes effect
  immediately, without restarting the app.
* Any string that is not in the pack simply stays in english, so a partial
  translation never breaks the interface.
* Strings composed from several variables (``f"{count} updates"``) are matched
  too: packs may contain templates such as ``"{0} updates"``.

Language packs live in ``resources/languages/<code>/`` as one or more ``.json``
files with a ``"strings"`` object. A value is either the translation, or - when
the source string contains a number - an object with plural forms
(``{"one": ..., "few": ..., "many": ...}``), which russian needs.

See ``docs/LOCALIZATION.ru.md`` for the full guide.
"""

from __future__ import annotations

import itertools
import json
import os
import pathlib
import re
import typing

AUTO = "auto"
DEFAULT_CODE = "en"

# Display names for languages, used when a pack does not ship its own metadata.
NATIVE_NAMES = {
    "en": "English",
    "ru": "Русский",
    "uk": "Українська",
    "be": "Беларуская",
    "de": "Deutsch",
    "es": "Español",
    "fr": "Français",
    "it": "Italiano",
    "pl": "Polski",
    "pt": "Português",
    "tr": "Türkçe",
    "zh": "中文",
    "ja": "日本語",
    "ko": "한국어",
}

PLACEHOLDER_RE = re.compile(r"\{(\d+)\}")
PLURAL_FORMS = ("one", "few", "many")


# --- plural rules -----------------------------------------------------------

def plural_category_ru(number: float) -> str:
    value = abs(int(number))
    if value % 10 == 1 and value % 100 != 11:
        return "one"
    if 2 <= value % 10 <= 4 and not 12 <= value % 100 <= 14:
        return "few"
    return "many"


def plural_category_uk(number: float) -> str:
    value = abs(int(number))
    if value % 10 == 1 and value % 100 != 11:
        return "one"
    if 2 <= value % 10 <= 4 and not 12 <= value % 100 <= 14:
        return "few"
    return "many"


def plural_category_en(number: float) -> str:
    value = abs(int(number))
    if value == 1:
        return "one"
    return "many"


PLURAL_RULES: dict[str, typing.Callable[[float], str]] = {
    "ru": plural_category_ru,
    "uk": plural_category_uk,
    "be": plural_category_ru,
}


def plural_rule(code: str) -> typing.Callable[[float], str]:
    return PLURAL_RULES.get(code, plural_category_en)


# --- helpers ----------------------------------------------------------------

def _languages_path() -> pathlib.Path:
    """Where the language packs live (works both from source and frozen)."""
    try:
        from common import meta
        base = meta.self_path
    except Exception:  # pragma: no cover - only when meta is unavailable
        base = pathlib.Path(__file__).resolve().parent.parent
    return base / "resources" / "languages"


def _as_number(value: typing.Any) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        stripped = value.strip().replace("\u00a0", "").replace(" ", "")
        if stripped.isdigit():
            try:
                return float(stripped)
            except ValueError:
                return None
    return None


class Template:
    """A source string with placeholders, matched against runtime text."""

    __slots__ = ("source", "pattern", "translation", "group_names", "dynamic_start")

    def __init__(self, source: str, translation: str | dict[str, str], index: int):
        self.source = source
        self.translation = translation
        self.group_names: list[str] = []
        pieces: list[str] = []
        last = 0
        for match in PLACEHOLDER_RE.finditer(source):
            pieces.append(re.escape(source[last:match.start()]))
            group = f"t{index}_{match.group(1)}"
            self.group_names.append(group)
            pieces.append(f"(?P<{group}>.*?)")
            last = match.end()
        pieces.append(re.escape(source[last:]))
        self.pattern = re.compile("".join(pieces), re.DOTALL)
        self.dynamic_start = bool(PLACEHOLDER_RE.match(source))

    def render(self, text: str, code: str) -> str | None:
        match = self.pattern.fullmatch(text)
        if match is None:
            return None
        values = {name.split("_")[-1]: value for name, value in match.groupdict().items()}
        translation = self.translation
        if isinstance(translation, dict):
            number = _as_number(values.get("0"))
            category = plural_rule(code)(number if number is not None else 1)
            translation = translation.get(category) or translation.get("many") or next(iter(translation.values()))
        return PLACEHOLDER_RE.sub(lambda found: values.get(found.group(1), found.group(0)), translation)


class Language:
    """One language pack (or the built-in english fallback)."""

    def __init__(self, code: str, name: str = None, native_name: str = None, authors: list[str] = None):
        self.code = code
        self.name = name or code
        self.native_name = native_name or NATIVE_NAMES.get(code, self.name)
        self.authors: list[str] = authors or []
        self.sources: dict[str, str | dict[str, str]] = {}
        self.strings: dict[str, str] = {}
        self.templates: dict[str, list[Template]] = {}
        self.generic_templates: list[Template] = []
        self.cache: dict[str, str] = {}

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<Language {self.code} ({len(self.strings)} strings)>"

    def add(self, source: str, translation: str | dict[str, str]) -> None:
        if not isinstance(source, str) or not source:
            return
        if isinstance(translation, dict):
            translation = {form: translation[form] for form in PLURAL_FORMS if form in translation}
            if not translation:
                return
        elif not isinstance(translation, str) or not translation:
            return
        self.sources[source] = translation
        if PLACEHOLDER_RE.search(source):
            template = Template(source, translation, len(self.generic_templates))
            head = source.split("{", 1)[0]
            if template.dynamic_start or " " not in head:
                # Either the string starts with a value, or a value sits inside
                # the first word ("Thread{0} not found"): the first word of the
                # incoming text is not a reliable lookup key for these.
                self.generic_templates.append(template)
            else:
                first_word = head.split(maxsplit=1)[0].lower()
                self.templates.setdefault(first_word, []).append(template)
        else:
            self.strings[source] = translation  # type: ignore[assignment]
        self.cache.clear()

    def finalize(self) -> None:
        # Longest literal prefix first: more specific templates win.
        self.generic_templates.sort(key=lambda template: len(template.source), reverse=True)
        for bucket in self.templates.values():
            bucket.sort(key=lambda template: len(template.source), reverse=True)

    def translate(self, text: str) -> str:
        if not isinstance(text, str) or not text:
            return text
        try:
            return self.cache[text]
        except KeyError:
            pass
        result = self.strings.get(text)
        if result is None:
            result = text
            candidates = self.generic_templates
            first_word = text.split(maxsplit=1)[0].lower() if text else ""
            buckets = (self.templates.get(first_word), candidates)
            for bucket in buckets:
                if not bucket:
                    continue
                for template in bucket:
                    rendered = template.render(text, self.code)
                    if rendered is not None:
                        result = rendered
                        break
                if result != text:
                    break
        self.cache[text] = result
        return result

    def translate_label(self, label: str) -> str:
        """Translate an ImGui widget label, keeping its id stable."""
        if not label:
            return label
        visible, separator, identifier = label.partition("##")
        if separator:
            translated = self.translate(visible) if visible else visible
            return f"{translated}##{identifier}"
        translated = self.translate(label)
        if translated == label:
            return label
        # Keep the id derived from the english source, so that ImGui ini files,
        # popup ids and widget states survive switching languages.
        return f"{translated}##{label}"


# --- module state -----------------------------------------------------------

english = Language("en", "English", "English")
_current: Language = english
_installed = False
_packs: dict[str, Language] = {}


def _read_pack(directory: pathlib.Path) -> Language | None:
    meta: dict = {}
    sources: list[pathlib.Path] = []
    for file in sorted(directory.glob("*.json")):
        if file.stem == "meta":
            try:
                meta = json.loads(file.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                meta = {}
            continue
        sources.append(file)
    if not sources:
        return None
    language = Language(
        code=meta.get("code") or directory.name,
        name=meta.get("name"),
        native_name=meta.get("native_name"),
        authors=meta.get("authors"),
    )
    for file in sources:
        try:
            data = json.loads(file.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise RuntimeError(f"Broken language file {file.name}: {exc}") from exc
        for source, translation in (data.get("strings") or {}).items():
            language.add(source, translation)
    language.finalize()
    return language


def load(code: str = None) -> Language:
    """Load (and cache) a language pack, falling back to english."""
    code = (code or DEFAULT_CODE).lower()
    if code in ("", AUTO, DEFAULT_CODE, "en"):
        return english
    if code not in _packs:
        directory = _languages_path() / code
        pack = _read_pack(directory) if directory.is_dir() else None
        _packs[code] = pack or english
    return _packs[code]


def available() -> list[Language]:
    """All usable languages, english first, sorted by native name."""
    result = [english]
    root = _languages_path()
    if root.is_dir():
        for directory in sorted(path for path in root.iterdir() if path.is_dir()):
            pack = load(directory.name)
            if pack is not english:
                result.append(pack)
    return result


def detect_system_language() -> str:
    """Guess the language of the operating system."""
    codes: list[str] = []
    for variable in ("F95CHECKER_LANG", "LANGUAGE", "LC_ALL", "LC_MESSAGES", "LANG"):
        value = os.environ.get(variable)
        if value:
            codes.extend(part for part in re.split(r"[:.]", value) if part)
    codes = [code for code in codes if code not in ("C", "POSIX")]
    if os.name == "nt":
        try:
            import ctypes
            import locale

            langid = ctypes.windll.kernel32.GetUserDefaultUILanguage()
            tag = locale.windows_locale.get(langid)
            if tag:
                codes.insert(0, tag)
        except Exception:  # pragma: no cover - non windows or restricted
            pass
    if not codes:
        try:
            import locale

            tag = locale.getlocale()[0]
        except Exception:  # pragma: no cover - broken locale config
            tag = None
        if tag:
            codes.insert(0, tag)
    for code in codes:
        normalized = re.split(r"[_\-@]", code.strip())[0].lower()
        if normalized == DEFAULT_CODE:
            return normalized
        if (_languages_path() / normalized).is_dir():
            return normalized
    return DEFAULT_CODE


# --- public api -------------------------------------------------------------

def current() -> Language:
    return _current


def code() -> str:
    return _current.code


def name_for(code_: str) -> str:
    if code_ in ("", AUTO):
        return "Auto"
    return load(code_).native_name


def set_language(code_: str) -> Language:
    """Switch the interface language. Empty / ``auto`` follows the system."""
    global _current
    if code_ in ("", AUTO, None):
        code_ = detect_system_language()
    _current = load(code_)
    return _current


def setup(setting: str = "") -> Language:
    """Initialise from a settings value (``auto`` by default)."""
    return set_language(setting or AUTO)


def tr(text: str) -> str:
    """Translate a plain string (display text, tooltip, message...)."""
    return _current.translate(text)


def trl(label: str) -> str:
    """Translate a widget label, preserving its ImGui id."""
    return _current.translate_label(label)


def trf(template: str, *args) -> str:
    """Translate a template, choosing the plural form from the first argument."""
    spec = _current.sources.get(template)
    if spec is None:
        return template.format(*args)
    if isinstance(spec, dict):
        number = _as_number(args[0]) if args else None
        category = plural_rule(_current.code)(number if number is not None else 1)
        text = spec.get(category) or spec.get("many") or next(iter(spec.values()))
    else:
        text = spec
    try:
        return text.format(*args)
    except (IndexError, KeyError):
        return text


def tr_pos(template: str) -> str:
    """Translate a ``str.format`` template that uses positional ``{}`` fields."""
    counter = itertools.count()

    def replace(match: re.Match) -> str:
        return "{%d}" % next(counter)

    return tr(re.sub(r"\{\}", replace, template))


def tr_plural(number: float, forms: dict[str, str]) -> str:
    """Pick the right plural form for a number, standalone helper."""
    category = plural_rule(_current.code)(number)
    return forms.get(category) or forms.get("many") or next(iter(forms.values()))


# Backwards friendly aliases
_ = tr


def format_error(exc: BaseException) -> str:  # pragma: no cover - used by tests
    return tr(str(exc))


# --- ImGui integration ------------------------------------------------------

# imgui function -> positional indexes of arguments holding visible text.
# ``"label"`` functions keep their ImGui id, ``"text"`` ones are plain display
# strings (they may not contain ``##`` ids).
TEXT_FUNCS: dict[str, tuple[str, tuple[int, ...]]] = {
    "text": ("text", (0,)),
    "text_unformatted": ("text", (0,)),
    "text_wrapped": ("text", (0,)),
    "text_disabled": ("text", (0,)),
    "text_colored": ("text", (0,)),
    "text_colored_unformatted": ("text", (0,)),
    "bullet_text": ("text", (0,)),
    "label_text": ("text", (0,)),
    "set_tooltip": ("text", (0,)),
    "calc_text_size": ("text", (0,)),
    "button": ("label", (0,)),
    "small_button": ("label", (0,)),
    "invisible_button": ("label", (0,)),
    "arrow_button": ("label", (0,)),
    "selectable": ("label", (0,)),
    "checkbox": ("label", (0,)),
    "radio_button": ("label", (0,)),
    "combo": ("label", (0,)),
    "begin_combo": ("label", (0, 1)),
    "input_text": ("label", (0,)),
    "input_text_with_hint": ("label", (0, 1)),
    "input_text_multiline": ("label", (0,)),
    "drag_int": ("label", (0,)),
    "drag_float": ("label", (0,)),
    "slider_int": ("label", (0,)),
    "slider_float": ("label", (0,)),
    "tree_node": ("label", (0,)),
    "collapsing_header": ("label", (0,)),
    "begin": ("label", (0,)),
    "begin_child": ("label", (0,)),
    "begin_menu": ("label", (0,)),
    "begin_popup": ("label", (0,)),
    "begin_popup_modal": ("label", (0,)),
    "menu_item": ("label", (0,)),
    "table_setup_column": ("label", (0,)),
    "table_header": ("label", (0,)),
    "listbox": ("label", (0,)),
    "begin_tab_item": ("label", (0,)),
    "tab_item_button": ("label", (0,)),
    "progress_bar": ("text", (2,)),
}

# Keyword arguments that may carry the visible text of the calls above.
TEXT_KEYWORDS = ("label", "text", "title", "msg", "message", "hint", "overlay", "name", "str_id", "footer")
# Functions where a ``items`` list is displayed (and must be translated too).
LIST_ARG_FUNCS = {"combo", "listbox"}


def _wrap(kind: str, indexes: tuple[int, ...], function: typing.Callable, lists: bool = False) -> typing.Callable:
    translate = trl if kind == "label" else tr

    def wrapper(*args, **kwargs):
        if args:
            values = list(args)
            for index in indexes:
                if index < len(values) and isinstance(values[index], str):
                    values[index] = translate(values[index])
            if lists and len(values) > 2 and isinstance(values[2], (list, tuple)):
                values[2] = [tr(item) if isinstance(item, str) else item for item in values[2]]
            args = tuple(values)
        if kwargs:
            kwargs = dict(kwargs)
            for keyword in TEXT_KEYWORDS:
                value = kwargs.get(keyword)
                if isinstance(value, str):
                    kwargs[keyword] = translate(value)
            if lists and isinstance(kwargs.get("items"), (list, tuple)):
                kwargs["items"] = [tr(item) if isinstance(item, str) else item for item in kwargs["items"]]
        return function(*args, **kwargs)

    wrapper.__name__ = getattr(function, "__name__", "wrapper")
    wrapper.__doc__ = getattr(function, "__doc__", None)
    wrapper.__wrapped__ = function  # type: ignore[attr-defined]
    return wrapper


class _DrawListProxy:
    """Translates text passed to ``add_text`` on an ImGui draw list."""

    __slots__ = ("_list",)

    def __init__(self, draw_list):
        self._list = draw_list

    def __getattr__(self, item):
        return getattr(self._list, item)

    def add_text(self, pos, col, text, *args, **kwargs):
        if isinstance(text, str):
            text = tr(text)
        elif isinstance(pos, str):  # possible signature mixups
            pos = tr(pos)
        return self._list.add_text(pos, col, text, *args, **kwargs)


def install(imgui=None) -> None:
    """Wrap imgui functions so that everything drawn is translated."""
    global _installed
    if _installed:
        return
    if imgui is None:
        import imgui  # noqa: F401
    for function_name, (kind, indexes) in TEXT_FUNCS.items():
        function = getattr(imgui, function_name, None)
        if function is None:
            continue
        setattr(imgui, function_name, _wrap(kind, indexes, function, lists=function_name in LIST_ARG_FUNCS))
    for function_name in ("get_window_draw_list", "get_foreground_draw_list", "get_background_draw_list"):
        function = getattr(imgui, function_name, None)
        if function is None:
            continue
        setattr(imgui, function_name, _wrap_draw_list_getter(function))
    _installed = True


def _wrap_draw_list_getter(function: typing.Callable) -> typing.Callable:
    def wrapper(*args, **kwargs):
        return _DrawListProxy(function(*args, **kwargs))

    wrapper.__name__ = getattr(function, "__name__", "wrapper")
    wrapper.__wrapped__ = function  # type: ignore[attr-defined]
    return wrapper


def uninstall_free_check() -> bool:  # pragma: no cover - helper for tests
    return _installed
