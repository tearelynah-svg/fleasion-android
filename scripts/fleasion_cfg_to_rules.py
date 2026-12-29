#!/usr/bin/env python3
"""Convert Fleasion replacement config JSON into fl_rules.txt (ID swaps only).

Usage:
    python3 fleasion_cfg_to_rules.py CFG.json [CFG2.json ...] > ~/fl_rules.txt
    python3 fleasion_cfg_to_rules.py /path/to/configs_folder > ~/fl_rules.txt
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

# Fleasion treats 1..max(AssetType) numeric keys as asset-type IDs, not asset IDs.
TYPE_ID_MAX = 80


def as_int(value: object) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str) and (stripped := value.strip()).isdigit():
        return int(stripped)
    return None


def iter_rules(entries: list[object]):
    for entry in entries:
        if isinstance(entry, dict) and entry.get("type") == "group":
            children = entry.get("children", [])
            if isinstance(children, list):
                yield from iter_rules(children)
        else:
            yield entry


def cfg_files(arguments: list[str]) -> list[Path]:
    files: list[Path] = []
    for argument in arguments:
        path = Path(argument).expanduser()
        if path.is_dir():
            files.extend(sorted(path.glob("*.json")))
        else:
            files.append(path)
    return files


def main() -> None:
    if len(sys.argv) < 2:
        print(
            "usage: fleasion_cfg_to_rules.py CFG.json [CFG2.json ...] > fl_rules.txt",
            file=sys.stderr,
        )
        raise SystemExit(2)

    rules: dict[int, int] = {}
    skipped = {"local": 0, "cdn": 0, "remove": 0, "other": 0, "type_keys": 0, "disabled": 0}
    processed = 0

    for path in cfg_files(sys.argv[1:]):
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
        except Exception as error:
            print(f"# cannot read {path}: {error}", file=sys.stderr)
            continue
        processed += 1

        if isinstance(data, dict):
            entries = data.get("replacement_rules", [])
        elif isinstance(data, list):
            entries = data
        else:
            entries = []
        if not isinstance(entries, list):
            continue

        for rule in iter_rules(entries):
            if not isinstance(rule, dict):
                continue
            if rule.get("enabled", True) is False:
                skipped["disabled"] += 1
                continue

            mode = rule.get("mode", "id")
            if "remove" in rule and "mode" not in rule and rule.get("remove"):
                mode = "remove"
            if mode in ("local", "cdn", "remove"):
                skipped[mode] += 1
                continue
            if mode != "id":
                skipped["other"] += 1
                continue

            raw_target = rule.get("with_id")
            if raw_target is None:
                skipped["remove"] += 1
                continue
            target = as_int(raw_target)
            if target is None or target <= TYPE_ID_MAX:
                skipped["other"] += 1
                continue

            ids = rule.get("replace_ids", [])
            if not isinstance(ids, list):
                continue
            for value in ids:
                old = as_int(value)
                if old is None:
                    skipped["type_keys"] += 1
                    continue
                if old <= TYPE_ID_MAX:
                    continue
                rules[old] = target

    print(f"# Fleasion cfg -> fl_rules: {processed} file(s), {len(rules)} ID swap rule(s)")
    print(
        "# skipped: "
        f"local={skipped['local']} cdn={skipped['cdn']} remove={skipped['remove']} "
        f"type/other={skipped['type_keys'] + skipped['other']} disabled={skipped['disabled']}"
    )
    for old, new in rules.items():
        print(f"{old}:{new}")


if __name__ == "__main__":
    main()
