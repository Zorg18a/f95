#!/usr/bin/env python3
"""Merge a plain ``{"english": "translation"}`` file into a language pack.

This is the safe way to add or update translations: unlike rebuilding the whole
pack from an ordered list, it cannot get out of sync with the source code.

Usage::

    python tools/merge_pack.py --lang ru new_strings.json
    python tools/merge_pack.py --lang ru --prune     # drop keys gone from source
"""

from __future__ import annotations

import argparse
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import build_pack  # noqa: E402
import extract_strings  # noqa: E402

ROOT = extract_strings.ROOT
LANG_DIR = extract_strings.LANG_DIR


def read_pack(language: str) -> dict[str, dict]:
    files: dict[str, dict] = {}
    directory = LANG_DIR / language
    for file in sorted(directory.glob("*.json")):
        if file.stem == "meta":
            continue
        data = json.loads(file.read_text(encoding="utf-8"))
        files[file.stem] = data.get("strings") or {}
    return files


def write_pack(language: str, files: dict[str, dict]) -> None:
    directory = LANG_DIR / language
    directory.mkdir(parents=True, exist_ok=True)
    for stem, strings in files.items():
        data = {"$comment": build_pack.GROUPS.get(stem, ""), "strings": strings}
        path = directory / f"{stem}.json"
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(f"wrote {path.relative_to(ROOT)} ({len(strings)} strings)")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--lang", default="ru")
    parser.add_argument("source", nargs="?", help="json file with a {english: translation} object")
    parser.add_argument("--prune", action="store_true", help="remove keys that no longer exist in the source")
    parser.add_argument("--force", action="store_true", help="overwrite existing keys too")
    args = parser.parse_args()

    files = read_pack(args.lang)
    entries = build_pack.sorted_entries()
    groups = {entry["text"]: entry["group"] for entry in entries}

    if args.source:
        new: dict = json.loads(pathlib.Path(args.source).read_text(encoding="utf-8"))
        added = 0
        for source, translation in new.items():
            if not isinstance(translation, (str, dict)) or not translation:
                continue
            group = groups.get(source, "extra")
            if group not in files:
                files[group] = {}
            existing = files[group].get(source)
            if existing and not args.force:
                continue
            files[group][source] = translation
            added += 1
            # A key must live in a single file
            for stem, strings in files.items():
                if stem != group and source in strings:
                    del strings[source]
        print(f"merged {added} strings")

    if args.prune:
        known = set(groups)
        removed = 0
        for stem, strings in files.items():
            for source in [key for key in strings if key not in known]:
                del strings[source]
                removed += 1
        print(f"pruned {removed} stale strings")

    write_pack(args.lang, files)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
