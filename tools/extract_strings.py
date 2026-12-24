#!/usr/bin/env python3
"""Extract translatable user interface strings from the F95Checker source code.

The app is built on ImGui and draws **every** piece of interface text through a
handful of ``imgui.*`` calls, plus a few project specific helpers
(``msgbox.msgbox``, ``utils.popup``, ``utils.notify``...).  Instead of touching
thousands of call sites we intercept those calls at runtime (see
``modules/i18n.py``) and look the english source text up in a language pack.
This script produces the list of english source strings that such a pack has to
cover.

Usage::

    python tools/extract_strings.py            # human readable report
    python tools/extract_strings.py --json     # machine readable dump
    python tools/extract_strings.py --missing  # only literals not yet translated
"""

from __future__ import annotations

import argparse
import ast
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
LANG_DIR = ROOT / "resources" / "languages"

# Files that contain interface text.
SOURCE_FILES = [
    "modules/gui.py",
    "modules/msgbox.py",
    "modules/utils.py",
    "modules/db.py",
    "modules/api.py",
    "modules/callbacks.py",
    "modules/rpdl.py",
    "modules/webview.py",
    "modules/wine.py",
    "modules/notification_proc.py",
    "modules/rpc_thread.py",
    "common/structs.py",
    "common/parser.py",
    "external/filepicker.py",
    "main.py",
]

# imgui functions whose arguments are natively displayed text.
# name -> tuple of positional indexes that hold visible text
TEXT_FUNCS: dict[str, tuple[int, ...]] = {
    # Plain text
    "text": (0,),
    "text_unformatted": (0,),
    "text_wrapped": (0,),
    "text_disabled": (0,),
    "text_colored": (0,),
    "text_colored_unformatted": (0,),
    "bullet_text": (0,),
    "label_text": (0,),
    "set_tooltip": (0,),
    # Widgets with labels
    "button": (0,),
    "small_button": (0,),
    "invisible_button": (0,),
    "arrow_button": (0,),
    "selectable": (0,),
    "checkbox": (0,),
    "radio_button": (0,),
    "combo": (0,),
    "begin_combo": (0, 1),
    "input_text": (0,),
    "input_text_with_hint": (0, 1),
    "input_text_multiline": (0,),
    "drag_int": (0,),
    "drag_float": (0,),
    "slider_int": (0,),
    "slider_float": (0,),
    "tree_node": (0,),
    "collapsing_header": (0,),
    "begin": (0,),
    "begin_child": (0,),
    "begin_menu": (0,),
    "begin_popup": (0,),
    "begin_popup_modal": (0,),
    "menu_item": (0,),
    "table_setup_column": (0,),
    "table_header": (0,),
    "listbox": (0,),
    "begin_tab_item": (0,),
    "tab_item_button": (0,),
    "progress_bar": (2,),
}

# Project helpers that take (title, message, ...) or similar.
HELPER_FUNCS: dict[str, tuple[int, ...]] = {
    "msgbox": (0, 1),
    "draw_settings_label": (0, 1),
    "draw_settings_section": (0,),
    "draw_hover_text": (0,),
    "add_text": (3,),
    "push_popup": (1, 2),
    "popup": (0,),
    "notify": (0, 1),
    "Exc": (0, 1),
    "show_error": (0, 1),
}

# Explicit translation calls: the first argument is the english source text.
TRANSLATE_FUNCS: dict[str, tuple[int, ...]] = {
    "tr": (0,),
    "trf": (0,),
    "tr_pos": (0,),
}

# Strings that are never interface text.
IGNORED_EXACT = {
    "",
    " ",
    "###",
    "\n",
    "##",
    "N/A",
    "\t",
}

IGNORED_RE = [
    re.compile(r"^[.#\w-]*###"),          # pure imgui ids ("###more_info")
    re.compile(r"^%[-+ 0#]*[\d.]*[a-zA-Z]"),  # printf format specifiers
    re.compile(r"^#[0-9a-fA-F]{3,8}$"),   # colors
    re.compile(r"^https?://"),            # urls
    re.compile(r"^[\W\d_]+$"),            # no letters at all
    re.compile(r"^[a-z0-9_]+$"),          # identifiers / setting keys
    re.compile(r"^[a-z]+(_[a-z0-9]+)+$"),
]

# Extra ids / internal strings that are passed as labels but must stay english:
# they double as identifiers, file filters, css snippets, etc.
IDENT_LIKE_RE = re.compile(r"^[A-Za-z0-9_./*\\ -]{0,40}$")


class TemplateBuilder(ast.NodeVisitor):
    """Turn a literal (or an f-string) into a translation template."""

    def __init__(self) -> None:
        self.parts: list[str] = []
        self.args: list[str] = []
        self.dynamic = False

    def visit_Constant(self, node: ast.Constant) -> None:  # noqa: N802
        if isinstance(node.value, str):
            self.parts.append(node.value)
        else:  # pragma: no cover - numbers in f-strings
            self._add_dynamic(node)

    def visit_JoinedStr(self, node: ast.JoinedStr) -> None:  # noqa: N802
        for value in node.values:
            if isinstance(value, ast.Constant) and isinstance(value.value, str):
                self.parts.append(value.value)
            else:
                self._add_dynamic(value)

    def visit_FormattedValue(self, node: ast.FormattedValue) -> None:  # noqa: N802
        self._add_dynamic(node)

    def _add_dynamic(self, node: ast.AST) -> None:
        index = len(self.args)
        self.args.append(ast.unparse(node))
        self.parts.append("{%d}" % index)
        self.dynamic = True

    @property
    def template(self) -> str:
        return "".join(self.parts)


def template_of(node: ast.AST) -> str | None:
    builder = TemplateBuilder()
    builder.visit(node)
    template = builder.template
    if not template:
        return None
    return template


def is_translatable(text: str) -> bool:
    if text in IGNORED_EXACT:
        return False
    if len(text) > 400:
        return False
    for pattern in IGNORED_RE:
        if pattern.match(text):
            return False
    # Must contain at least one letter
    if not any(char.isalpha() for char in text):
        return False
    return True


def collect(path: pathlib.Path) -> list[dict]:
    source = path.read_text(encoding="utf-8")
    tree = ast.parse(source)
    found: list[dict] = []

    def add(node: ast.AST, kind: str, call: ast.AST) -> None:
        # Conditional literals ("a" if cond else "b") hold one string per branch.
        if isinstance(node, ast.IfExp):
            add(node.body, kind, call)
            add(node.orelse, kind, call)
            return
        # Only literals and f-strings can be matched against a language pack;
        # anything more complex is translated explicitly in the code instead.
        if not isinstance(node, (ast.Constant, ast.JoinedStr)):
            return
        template = template_of(node)
        if template is None or not is_translatable(template):
            return
        found.append(
            dict(
                text=template,
                file=str(path.relative_to(ROOT)).replace("\\", "/"),
                line=getattr(call, "lineno", 0),
                kind=kind,
            )
        )

    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        name = None
        if isinstance(func, ast.Attribute):
            name = func.attr
            module = ast.unparse(func.value)
            if module.endswith("imgui") or module == "im":
                indexes = TEXT_FUNCS.get(name)
            elif module.endswith("i18n"):
                indexes = TRANSLATE_FUNCS.get(name)
            elif module.endswith(("utils", "msgbox", "notification_proc", "api")):
                indexes = HELPER_FUNCS.get(name)
            else:
                indexes = None
        elif isinstance(func, ast.Name):
            name = func.id
            indexes = HELPER_FUNCS.get(name) or TEXT_FUNCS.get(name)
        else:
            indexes = None
        if not indexes:
            continue
        for index in indexes:
            if len(node.args) > index:
                add(node.args[index], name, node)
            for keyword in node.keywords:
                if keyword.arg in {"label", "text", "title", "msg", "message", "hint", "overlay", "name"}:
                    add(keyword.value, name, node)
    return found


def load_pack(path: pathlib.Path) -> dict[str, str]:
    strings: dict[str, str] = {}
    if not path.is_dir():
        return strings
    for file in sorted(path.glob("*.json")):
        try:
            data = json.loads(file.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            continue
        for section in ("strings", "plurals"):
            strings.update(data.get(section) or {})
    return strings


def main() -> int:
    argument_parser = argparse.ArgumentParser(description=__doc__)
    argument_parser.add_argument("--json", action="store_true", help="machine readable output")
    argument_parser.add_argument("--missing", action="store_true", help="only untranslated strings")
    argument_parser.add_argument("--lang", default="ru", help="language pack to compare against")
    args = argument_parser.parse_args()

    entries: list[dict] = []
    for relative in SOURCE_FILES:
        file = ROOT / relative
        if file.is_file():
            entries.extend(collect(file))

    pack = load_pack(LANG_DIR / args.lang)
    seen: dict[str, dict] = {}
    for entry in entries:
        key = entry["text"]
        if args.missing and key in pack:
            continue
        if key in seen:
            seen[key]["count"] += 1
            continue
        entry["count"] = 1
        seen[key] = entry

    unique = sorted(seen.values(), key=lambda item: (item["file"], item["line"]))

    if args.json:
        json.dump(unique, sys.stdout, ensure_ascii=False, indent=2)
        sys.stdout.write("\n")
        return 0

    total = sum(item["count"] for item in unique)
    translated = sum(1 for item in unique if item["text"] in pack)
    print(f"{len(unique)} unique ui strings, {total} call sites")
    if not args.missing:
        print(f"{translated}/{len(unique)} covered by the '{args.lang}' pack")
    print()
    for item in unique:
        marker = " " if item["text"] in pack else "+"
        print(f"{marker} {item['file']}:{item['line']}: {item['text']!r}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
