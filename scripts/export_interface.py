#!/usr/bin/env python3
"""Export the original English UI tables to a CSV for patch_interface.py.

Reads the backup asset, not the installed game. Writes a separate file with
an empty pt_BR column. Never modifies translations/interface_ptbr.csv.
"""
import argparse
import csv
import sys
from pathlib import Path

from paths import ROOT
from patch_interface import ASSET, GAME_DATA, TABLES, digest, encode_table, parse_table

COLUMNS = ("table", "key", "en_sha256", "pt_BR")
REFERENCE = ROOT / "translations" / "interface_ptbr.csv"


def english_rows(source):
    import UnityPy

    env = UnityPy.load(str(source))
    objects = {obj.path_id: obj for obj in env.objects if obj.assets_file.name == ASSET}
    missing = [name for path_id, name in TABLES.items() if path_id not in objects]
    if missing:
        raise RuntimeError("Missing interface tables: " + ", ".join(missing))
    rows = []
    for path_id, name in TABLES.items():
        obj = objects[path_id]
        if obj.type.name != "MonoBehaviour":
            raise ValueError(f"Unexpected object type for {name}")
        raw = obj.get_raw_data()
        table = parse_table(raw)
        if table["name"] != name:
            raise ValueError(f"Expected {name}; got {table['name']}")
        if encode_table(table) != raw:
            raise ValueError(f"{name}: binary round-trip differs")
        en_id = table["language_ids"][table["languages"].index("Default")]
        for record in table["records"]:
            text = record["strings"][record["ids"].index(en_id)]
            rows.append({
                "table": name,
                "key": record["key"],
                "en_sha256": digest(text),
                "pt_BR": "",
            })
    return rows


def read_reference(path):
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None or tuple(reader.fieldnames) != COLUMNS:
            raise ValueError(f"Reference CSV columns differ: {path}")
        return list(reader)


def compare(rows, reference):
    exported = {(row["table"], row["key"]): row["en_sha256"] for row in rows}
    existing = {(row["table"], row["key"]): row["en_sha256"] for row in reference}
    if len(exported) != len(rows) or len(existing) != len(reference):
        raise ValueError("Duplicate table/key in the exported or reference CSV")
    problems = []
    if set(exported) != set(existing):
        problems.append(
            f"keys differ: {len(set(exported) - set(existing))} extra, "
            f"{len(set(existing) - set(exported))} missing"
        )
    hash_mismatch = sorted(key for key in set(exported) & set(existing) if exported[key] != existing[key])
    if hash_mismatch:
        shown = ", ".join(f"{table}/{key}" for table, key in hash_mismatch[:8])
        problems.append(f"{len(hash_mismatch)} hash mismatches, including {shown}")
    tables = {table for table, _key in exported}
    if tables != set(TABLES.values()):
        problems.append("exported tables are not the expected ten")
    return problems


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=ROOT / "backup" / ASSET)
    parser.add_argument("--output", type=Path, default=ROOT / "translations" / "interface_source.csv")
    parser.add_argument("--reference", type=Path, default=REFERENCE)
    parser.add_argument("--game-data", type=Path, default=GAME_DATA)
    args = parser.parse_args()
    if not args.source.is_file():
        parser.error("Original interface asset not found. Pass --source.")
    protected = {
        args.reference.resolve(),
        REFERENCE.resolve(),
        (args.game_data / ASSET).resolve(),
        (ROOT / "backup" / ASSET).resolve(),
        (ROOT / "patched" / ASSET).resolve(),
        (ROOT / "patched_ui" / ASSET).resolve(),
        (ROOT / "patched_static_fonts" / ASSET).resolve(),
    }
    if args.output.resolve() in protected or args.output.resolve() == args.source.resolve():
        parser.error("Refusing to overwrite the translated CSV, backup, patches, or the game.")
    rows = english_rows(args.source)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    print(f"Exported {len(rows)} interface rows")
    print(f"Output: {args.output.resolve()}")
    if not args.reference.is_file():
        print("No reference CSV found; hashes were not compared.")
        return
    problems = compare(rows, read_reference(args.reference))
    if problems:
        raise RuntimeError("Reference check failed: " + "; ".join(problems))
    print(f"Matched {len(rows)} keys and English hashes in {args.reference.name}.")
    print("The translated CSV was not modified.")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        sys.exit(f"Error: {exc}")
