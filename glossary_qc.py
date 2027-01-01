"""Offline glossary comparison and validation. Python 3.10+; no dependencies."""
from __future__ import annotations

import argparse
import csv
from dataclasses import asdict, dataclass
import json
from pathlib import Path
import sys
import unicodedata
from collections import defaultdict
from typing import Iterable

CATEGORIES = (
    "Person", "Place", "Title", "Animal", "Plant", "Item",
    "Technique", "Group", "Other",
)
CATEGORY_MAP = {name.casefold(): name for name in CATEGORIES}
REQUIRED = {"original", "english", "category"}
FIELDS = REQUIRED | {"notes"}


class InputError(ValueError):
    """Malformed or unsupported glossary data."""


def normalize(value: str) -> str:
    """Normalize canonical Unicode equivalents and surrounding/repeated whitespace."""
    return " ".join(unicodedata.normalize("NFC", value).split())


@dataclass(frozen=True)
class Entry:
    original: str
    english: str
    category: str
    notes: str = ""

    @property
    def key(self) -> tuple[str, str]:
        # Case-sensitive source terms; category distinguishes intentionally different senses.
        return self.original, self.category


def parse_entry(raw: dict, location: str) -> Entry:
    if not isinstance(raw, dict):
        raise InputError(f"{location}: expected an object/row")
    fields: dict[str, str] = {}
    for raw_key, raw_value in raw.items():
        if not isinstance(raw_key, str):
            raise InputError(f"{location}: unexpected extra CSV value or invalid field")
        key = raw_key.strip().casefold()
        if key in fields:
            raise InputError(f"{location}: duplicate field {key!r}")
        if key not in FIELDS:
            raise InputError(f"{location}: unsupported field {raw_key!r}")
        if not isinstance(raw_value, str):
            raise InputError(f"{location}: {key!r} must be a string")
        fields[key] = unicodedata.normalize("NFC", raw_value).strip()
    if missing := REQUIRED - fields.keys():
        raise InputError(f"{location}: missing fields: {', '.join(sorted(missing))}")
    for key in REQUIRED:
        fields[key] = normalize(fields[key])
        if not fields[key]:
            raise InputError(f"{location}: {key!r} cannot be blank")
    category = CATEGORY_MAP.get(fields["category"].casefold())
    if category is None:
        raise InputError(f"{location}: invalid category {fields['category']!r}")
    return Entry(fields["original"], fields["english"], category, fields.get("notes", ""))


def _unique_json_object(pairs: list[tuple[str, object]]) -> dict:
    value: dict[str, object] = {}
    for key, item in pairs:
        if key in value:
            raise InputError(f"duplicate JSON key {key!r}")
        value[key] = item
    return value


def load_glossary(path: Path) -> list[Entry]:
    extension = path.suffix.lower()
    try:
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            if extension == ".csv":
                reader = csv.DictReader(handle, strict=True)
                if reader.fieldnames is None:
                    raise InputError(f"{path}: empty CSV; expected a header")
                names = [name.strip().casefold() for name in reader.fieldnames]
                if len(names) != len(set(names)):
                    raise InputError(f"{path}: duplicate CSV header names")
                if missing := REQUIRED - set(names):
                    raise InputError(f"{path}: missing CSV columns: {', '.join(sorted(missing))}")
                if unknown := set(names) - FIELDS:
                    raise InputError(f"{path}: unsupported CSV columns: {', '.join(sorted(unknown))}")
                return [parse_entry(row, f"{path}: row {reader.line_num}") for row in reader]
            if extension == ".json":
                data = json.load(handle, object_pairs_hook=_unique_json_object)
                if not isinstance(data, list):
                    raise InputError(f"{path}: expected a JSON array")
                return [parse_entry(row, f"{path}: item {i}") for i, row in enumerate(data, 1)]
            raise InputError(f"{path}: use a .csv or .json file")
    except (OSError, UnicodeError, csv.Error, json.JSONDecodeError) as exc:
        raise InputError(f"{path}: {exc}") from exc


def group_entries(entries: Iterable[Entry]) -> dict[tuple[str, str], list[Entry]]:
    groups: dict[tuple[str, str], list[Entry]] = defaultdict(list)
    for entry in entries:
        groups[entry.key].append(entry)
    return dict(groups)


def key_json(key: tuple[str, str]) -> dict[str, str]:
    return {"original": key[0], "category": key[1]}


def _distinct(entries: list[Entry]) -> list[Entry]:
    return list(dict.fromkeys(entries))


def validate(entries: list[Entry]) -> dict:
    """Report repeated keys, distinguish exact duplicates from ambiguous conflicting entries."""
    groups = group_entries(entries)
    issues = []
    categories: dict[str, set[str]] = defaultdict(set)
    for key, group in sorted(groups.items()):
        categories[key[0]].add(key[1])
        if len(group) < 2:
            continue
        distinct = _distinct(group)
        issues.append({
            "type": "DUPLICATE" if len(distinct) == 1 else "CONFLICT",
            "key": key_json(key),
            "occurrences": len(group),
            "entries": [asdict(entry) for entry in distinct],
            "reason": "Repeated identical entry" if len(distinct) == 1
                      else "Same source term and category have different translations or notes",
        })
    # Different categories may be intentional; this is an informational ambiguity.
    ambiguities = [
        {"original": original, "categories": sorted(cats)}
        for original, cats in sorted(categories.items()) if len(cats) > 1
    ]
    return {
        "schema_version": 1,
        "entries": len(entries),
        "unique_keys": len(groups),
        "issues": issues,
        "cross_category_terms": ambiguities,
    }


def compare(master: list[Entry], incoming: list[Entry]) -> dict:
    """Create an advisory patch; never change the master.

    An English spelling/translation change requires review (CONFLICT). Notes can
    be proposed as UPDATED, but a blank incoming note does not erase a master note.
    """
    master_groups, incoming_groups = group_entries(master), group_entries(incoming)
    patch = []
    unchanged = 0
    for key in sorted(master_groups.keys() | incoming_groups.keys()):
        old_rows, new_rows = master_groups.get(key, []), incoming_groups.get(key, [])
        old, new = _distinct(old_rows), _distinct(new_rows)
        # Report conflicting master entries even if not present in incoming.
        if len(old) > 1 or len(new) > 1:
            patch.append({
                "status": "CONFLICT", "key": key_json(key),
                "reason": "Ambiguous repeated key in master or incoming glossary",
                "master_candidates": [asdict(entry) for entry in old],
                "incoming_candidates": [asdict(entry) for entry in new],
            })
            continue
        if not new:
            continue
        after = new[0]
        if not old:
            patch.append({
                "status": "NEW", "key": key_json(key),
                "reason": "Source term and category not present in master",
                "proposed": asdict(after),
            })
            continue
        before = old[0]
        if before.english != after.english:
            patch.append({
                "status": "CONFLICT", "key": key_json(key),
                "reason": "Incoming English term differs; human review required",
                "master_candidates": [asdict(before)],
                "incoming_candidates": [asdict(after)],
            })
        elif after.notes and after.notes != before.notes:
            patch.append({
                "status": "UPDATED", "key": key_json(key),
                "reason": "Incoming non-blank notes differ; review before applying",
                "before": asdict(before), "proposed": asdict(after),
            })
        else:
            unchanged += 1
    counts = {kind: sum(row["status"] == kind for row in patch)
              for kind in ("NEW", "UPDATED", "CONFLICT")}
    return {
        "schema_version": 1,
        "summary": {**counts, "UNCHANGED": unchanged,
                    "MASTER_ONLY": len(master_groups.keys() - incoming_groups.keys())},
        "patch": patch,
        "master_validation": validate(master),
        "incoming_validation": validate(incoming),
    }


def write_report(report: dict, output: Path | None) -> None:
    content = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if output is None:
        # Override platform-dependent console encodings where possible.
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8")
        sys.stdout.write(content)
        return
    # Exclusive mode protects existing output, input files, and the master.
    with output.open("x", encoding="utf-8", newline="\n") as handle:
        handle.write(content)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    check = sub.add_parser("validate", help="find duplicates/conflicts within a glossary")
    check.add_argument("glossary", type=Path)
    check.add_argument("-o", "--output", type=Path, help="new JSON report (default stdout)")
    diff = sub.add_parser("compare", help="create a NEW/UPDATED/CONFLICT patch report")
    diff.add_argument("master", type=Path)
    diff.add_argument("incoming", type=Path)
    diff.add_argument("-o", "--output", type=Path, help="new JSON report (default stdout)")
    args = parser.parse_args(argv)
    try:
        if args.command == "validate":
            report = validate(load_glossary(args.glossary))
            status = 1 if report["issues"] else 0
        else:
            report = compare(load_glossary(args.master), load_glossary(args.incoming))
            status = 1 if report["summary"]["CONFLICT"] else 0
        write_report(report, args.output)
        return status
    except (InputError, OSError, UnicodeError) as exc:
        print(f"glossary-qc: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
