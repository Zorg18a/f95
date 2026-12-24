#!/usr/bin/env python3
"""Build / verify a language pack for F95Checker.

The tool has two modes:

``python tools/build_pack.py --list --lang ru``
    Print every translatable string (grouped by pack file, numbered).  Use this
    when translating: write the russian values down in the same order and feed
    them back with ``--values``.

``python tools/build_pack.py --lang ru --values my_values.json``
    Turn an ordered list of translations into ``resources/languages/ru/*.json``.

``python tools/build_pack.py --lang ru --check``
    Validate an existing pack: unknown keys, placeholder mismatches, missing
    translations.

A value can be either a plain string, or - when the source string has a
placeholder that holds a number - an object with ``one`` / ``few`` / ``many``
plural forms (russian needs all three).
"""

from __future__ import annotations

import argparse
import json
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import extract_strings  # noqa: E402

ROOT = extract_strings.ROOT
LANG_DIR = extract_strings.LANG_DIR

# Source strings that are intentionally left in english: imgui ids, version
# dumps and technical separators.  They are reported as info, not as problems.
TECHNICAL_KEYS = {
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

# Keys that are correct but can not be found by the static extractor: they are
# assembled at runtime (icon glyph + label, ``x or "Never"``, i18n.trf arguments
# passed through a variable...).  ``--check`` reports them as informational
# instead of as unknown keys.
RUNTIME_ONLY_KEYS = {
    "Never",
    "{0} Changelog###changelog",
    "{0} Custom###custom",
    "{0} Description###description",
    "{0} Downloads###downloads",
    "{0} Notes###notes",
    "{0} Reviews###reviews",
    "{0} Tags###tags",
    "{0} Timeline###timeline",
}

# Extra strings that are not passed to imgui directly but still reach the
# screen (enum display names, tray menu, canvas text...).  They are translated
# explicitly in the code with ``i18n.tr()``.
EXTRA = [
    # --- statuses & other enum members --------------------------------------
    "Normal",
    "Completed",
    "OnHold",
    "Abandoned",
    "Unchecked",
    "Unknown",
    "Custom",
    "Disabled",
    "Invalid",
    "Selected",
    "Unset",
    "Idle",
    "Starting",
    "Playing",
    "Choose",
    "Archived",
    "Exe State",
    "Finished",
    "Installed",
    "Label",
    "Rating",
    "Score",
    "Status",
    "Tag",
    "Type",
    "Updated",
    "list",
    "grid",
    "kanban",
    # --- first tab label ----------------------------------------------------
    "{0} Default",
    "{0} New",
    # --- timeline events (common/structs.py TimelineEventType) --------------
    "Added",
    "Launched",
    "Changed name",
    "Changed status",
    "Changed version",
    "Changed developer",
    "Changed type",
    "Tags added",
    "Tags removed",
    "Score increased",
    "Score decreased",
    "Recheck expired",
    "Added to the library",
    "Launched {0}",
    "Finished {0}",
    "Installed {0}",
    'Name changed from "{0}" to "{1}"',
    'Status changed from "{0}" to "{1}"',
    'Version changed from "{0}" to "{1}"',
    'Developer changed from "{0}" to "{1}"',
    'Type changed from "{0}" to "{1}"',
    "Tags were added: {0}",
    "Tags were removed: {0}",
    "Forum score increased from {0} ({1}) to {2} ({3})",
    "Forum score decreased from {0} ({1}) to {2} ({3})",
    "Forcefully performed a full recheck because game has remained idle for {0} day(s)",
    # --- system tray (Qt) ---------------------------------------------------
    "Next Refresh: N/A",
    "Next Refresh: {0}",
    "Refresh Now!",
    "Pause Auto Refresh",
    "Toggle GUI",
    "Quit",
    # --- text drawn on the canvas (draw_list.add_text) ----------------------
    "Click to cancel!",
    "Last refresh: {0}",
    "Image missing!",
    "Invalid image!",
    "Unknown error",
    # --- window title / osd -------------------------------------------------
    "F95Checker {0}",
    # --- download and update progress ---------------------------------------
    "Login invalid",
    "Login canceled",
    "(1/3) Downloading {0}...",
    "(2/3) Extracting {0}...",
    "Done!",
    "Error!",
    "Received less data than expected ({0} != {1})",
    "Downloading {0} image{1}...",
    " · Downloading {0} image{1}...",
    "{0} Add",
    "{0} Add Exe",
    "{0} Added On",
    "{0} Alt + Left click\n",
    "{0} Archive",
    "{0} Clear Exes",
    "{0} Convert",
    "{0} Copy Link",
    "{0} Developer",
    "{0} Do nothing",
    "{0} Done",
    "{0} Finished",
    "{0} Finished Version",
    "{0} Forum Score",
    "{0} Full Recheck",
    "{0} ID",
    "{0} Import",
    "{0} Info",
    "{0} Installed",
    "{0} Installed Version",
    "{0} Last Launched",
    "{0} Last Updated",
    "{0} Link",
    "{0} Manual Sort",
    "{0} Mark game as installed",
    "{0} Middle click\n",
    "{0} More Info",
    "{0} Name",
    "{0} Notes",
    "{0} Open Folder",
    "{0} Open Thread",
    "{0} Play",
    "{0} Play Button",
    "{0} Playtime",
    "{0} Rating",
    "{0} Recheck",
    "{0} Shift + Left click\n",
    "{0} Solve captcha",
    "{0} Status (after name)",
    "{0} Status (own column)",
    "{0} Thread",
    "{0} Type",
    "{0} Unarchive",
    "{0} Use Copy button in Tags section\n",
    "{0} Use Dir",
    "{0} Use File",
    "{0} Use URI",
    "{0} Version",
    "{0}Direct: Plain download link, retrieved with automated integrated browser\n",
    "{0}Forum: Link internal to F95zone, no special processing\n",
    "{0}Masked: CAPTCHA protected link, unmasked with automated integrated browser\n",
    # --- strings added with the localization layer --------------------------
    "Language:",
    "Interface language. 'Auto' follows the language of your system. Translation packs are plain json files in resources/languages, see docs/LOCALIZATION.ru.md to make your own.",
    "Auto",
    "Paused",
    "Now",
    "N/A",
    "Cancel Refresh",
    "Unpause Auto Refresh",
    "Switch to GUI",
    "Switch to BG",
    "Select or drop image for {0}",
    "Select or drop executable for {0}",
    "Select or drop browser executable",
    "Select or drop bookmark file",
    "Select or drop shortcut file",
    "Select or drop default exe dir",
    "Select or drop downloads dir",
    "Unmask link{0}",
    "Retrieve link{0}",
    "You have {0} unread notifications!\n({1} alert{2} and {3} direct message{4})",
    "You have {0} unread alert{1}!",
    "You have {0} unread direct message{1}!",
    "Do you want to view them?",
    "Do you want to view it?",
    "Open in Browser",
    "View",
    "{0} Yes",
    "{0} No",
    "Duplicate games",
    "Added games",
    "Added:",
    "Duplicates:",
    "Fetching {0} full thread{1}...",
    "Validating {0} cached item{1}...",
    "Compressing images...",
    "Compressing {0} frames...",
    "Checking for updates...",
    "Waiting for F95zone ratelimit...",
    "Thread ID: ",
    "\nClick to copy!",
    "This game is archived!\nIn this state you won't receive update notifications for\nthis game and it will stay at the bottom of the list.\nMiddle click to remove it from the archive, alternatively\nuse the right click menu to do the same.",
    "Right click in More Info popup to add an image.",
    "Image error!",
    "Image file missing",
    "F95Checker: Solve Cloudflare Captcha",
    "F95Checker: Login to F95zone",
    "F95Checker: Login to GitHub",
    "{0} Ok",
    "{0} Open",
    "File picker",
    "Directory picker",
    "No items match your filter!",
    "This folder is empty!",
    "Cannot open this folder!",
    "Select a file!",
]

# Pack file layout: which source file / line ranges go to which json file.
GROUPS = {
    "interface": "Everything that is drawn in the main window",
    "settings": "The settings tab",
    "common": "Generic dialogs, file picker, notifications, about tab",
    "network": "F95zone / RPDL / GitHub requests and error messages",
    "extra": "Strings translated explicitly in code",
}

SETTINGS_RANGE = (4560, 5960)  # gui.py lines of the settings tab


def group_of(entry: dict) -> str:
    file = entry["file"]
    line = entry["line"]
    if file == "modules/gui.py":
        if SETTINGS_RANGE[0] <= line <= SETTINGS_RANGE[1]:
            return "settings"
        return "interface"
    if file in {"modules/api.py", "modules/rpdl.py", "modules/rpc_thread.py", "modules/db.py", "modules/callbacks.py"}:
        return "network"
    return "common"


def sorted_entries() -> list[dict]:
    entries: list[dict] = []
    for relative in extract_strings.SOURCE_FILES:
        file = ROOT / relative
        if file.is_file():
            entries.extend(extract_strings.collect(file))

    seen: dict[str, dict] = {}
    for entry in entries:
        text = entry["text"]
        if text in seen:
            continue
        seen[text] = entry

    ordered = sorted(seen.values(), key=lambda item: (item["file"], item["line"]))
    for text in EXTRA:
        if text not in seen:
            group = "extra"
            seen[text] = dict(text=text, file="tools/extra", line=len(seen), kind="extra", group=group)
            ordered.append(seen[text])
    for entry in ordered:
        entry.setdefault("group", group_of(entry))
    return ordered


PLACEHOLDER_RE = re.compile(r"\{(\d+)\}")


def check_placesholder(source: str, value: str) -> bool:
    """A translation may drop placeholders (english plural suffixes for example)
    but it must never introduce new ones."""
    return set(PLACEHOLDER_RE.findall(value)) <= set(PLACEHOLDER_RE.findall(source))


def list_strings(entries: list[dict]) -> None:
    groups = sorted(GROUPS)
    for group in groups:
        subset = [entry for entry in entries if entry["group"] == group]
        if not subset:
            continue
        print(f"## {group} - {GROUPS[group]}")
        for index, entry in enumerate(subset):
            print(f"{index}\t{entry['text']}")
        print()


def dump(entries: list[dict], directory: pathlib.Path) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    for group in sorted(GROUPS):
        subset = [entry for entry in entries if entry["group"] == group]
        if not subset:
            continue
        lines = [f"{index}\t{json.dumps(entry['text'], ensure_ascii=False)}" for index, entry in enumerate(subset)]
        (directory / f"{group}.keys.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
        values_path = directory / f"{group}.values.json"
        if values_path.is_file() and any(json.loads(values_path.read_text(encoding="utf-8"))):
            # Never clobber existing work: drop the file manually to start over.
            print(f"{group}: keeping existing {values_path.name}")
        else:
            values = ["" for _ in subset]
            values_path.write_text(
                json.dumps(values, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
            )
        print(f"{group}: {len(subset)} strings")


def load_values(directory: pathlib.Path) -> dict[str, list]:
    result: dict[str, list] = {}
    for group in sorted(GROUPS):
        path = directory / f"{group}.values.json"
        if path.is_file():
            result[group] = json.loads(path.read_text(encoding="utf-8"))
    return result


def build_group(subset: list[dict], values: list, group: str) -> dict[str, str] | None:
    strings: dict[str, str] = {}
    problems = 0
    if len(values) != len(subset):
        print(f"wrong number of values for group {group}: expected {len(subset)}, got {len(values)}", file=sys.stderr)
        return None
    for entry, value in zip(subset, values):
        source = entry["text"]
        if value in ("", None):
            continue
        if isinstance(value, dict):
            for form, text in value.items():
                if not check_placesholder(source, text):
                    print(f"placeholder mismatch in plural '{source}' [{form}]: {text!r}", file=sys.stderr)
                    problems += 1
            strings[source] = value
            continue
        if not check_placesholder(source, value):
            print(f"placeholder mismatch for '{source}': {value!r}", file=sys.stderr)
            problems += 1
        strings[source] = value
    if problems:
        return None
    return strings


def build(entries: list[dict], values: dict[str, list], language: str) -> int:
    output: dict[str, dict] = {}
    for group in sorted(GROUPS):
        subset = [entry for entry in entries if entry["group"] == group]
        if not subset or group not in values:
            continue
        strings = build_group(subset, values[group], group)
        if strings is None:
            print(f"{group}: not written due to errors", file=sys.stderr)
            return 1
        output[group] = strings
    if not output:
        print("no values given, nothing to do", file=sys.stderr)
        return 1

    target = LANG_DIR / language
    target.mkdir(parents=True, exist_ok=True)
    for group, strings in output.items():
        path = target / f"{group}.json"
        data = {"$comment": GROUPS[group], "strings": strings}
        if not strings:
            continue
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(f"wrote {path.relative_to(ROOT)} ({len(strings)} strings)")
    return 0


def check(entries: list[dict], language: str) -> int:
    pack = extract_strings.load_pack(LANG_DIR / language)
    known = {entry["text"] for entry in entries}
    problems = 0
    for key, value in pack.items():
        if key not in known:
            if key in RUNTIME_ONLY_KEYS:
                print(f"info: runtime-only key (assembled in code): {key!r}")
            else:
                print(f"unknown key (not found in the source): {key!r}")
                problems += 1
            continue
        if isinstance(value, dict):
            for form in ("one", "few", "many"):
                if form not in value:
                    print(f"plural '{key}' is missing the '{form}' form")
                    problems += 1
                    continue
                if not check_placesholder(key, value[form]):
                    print(f"placeholder mismatch in '{key}' [{form}]: {value[form]!r}")
                    problems += 1
        elif not check_placesholder(key, value):
            print(f"placeholder mismatch in '{key}': {value!r}")
            problems += 1
    missing = [entry for entry in entries if entry["text"] not in pack]
    untranslated = [entry for entry in missing if entry["text"] not in TECHNICAL_KEYS]
    for entry in missing:
        if entry["text"] in TECHNICAL_KEYS:
            print(f"info: technical string, stays english: {entry['text']!r}")
        else:
            print(f"missing: {entry['file']}:{entry['line']}: {entry['text']!r}")
    total = len(entries)
    covered = total - len(missing)
    percent = (covered / total * 100) if total else 100.0
    print()
    print(f"{covered}/{total} strings translated ({percent:.1f}%)")
    if untranslated:
        print(f"{len(untranslated)} string(s) still missing ({len(missing) - len(untranslated)} technical)")
    if problems or untranslated:
        return 1
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--lang", default="ru")
    parser.add_argument("--list", action="store_true", help="list the strings to translate")
    parser.add_argument("--values", help="directory with <group>.values.json files")
    parser.add_argument("--dump", help="write numbered key lists and empty value templates to this directory")
    parser.add_argument("--check", action="store_true", help="validate the existing pack")
    args = parser.parse_args()

    entries = sorted_entries()
    if args.list:
        list_strings(entries)
        return 0
    if args.dump:
        dump(entries, pathlib.Path(args.dump))
        return 0
    if args.values:
        return build(entries, load_values(pathlib.Path(args.values)), args.lang)
    if args.check:
        return check(entries, args.lang)
    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
