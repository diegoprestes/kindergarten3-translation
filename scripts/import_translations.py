#!/usr/bin/env python3
"""Build a Kindergarten 3 PT-BR patch from the clean local backup and a CSV."""
import argparse
import csv
import hashlib
from pathlib import Path
import sys
import tempfile
from paths import ROOT
from translate_dialogues import read_csv, key

DATA = (Path.home() / "Library/Application Support/Steam/steamapps/common"
        / "Kindergarten 3/Kindergarten3.app/Contents/Resources/Data")
ASSET = "sharedassets1.assets"
OBJECT_ID = 990

def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--csv", type=Path, default=ROOT / "translations" / "dialogues_ptbr.csv")
    ap.add_argument("--game-data", type=Path, default=DATA)
    ap.add_argument("--backup", type=Path, default=ROOT / "backup" / ASSET)
    ap.add_argument("--output-dir", type=Path, default=ROOT / "patched")
    ap.add_argument("--allow-partial", action="store_true")
    args = ap.parse_args()
    _, rows = read_csv(args.csv)
    empty = sum(not r["pt_BR"].strip() for r in rows)
    if empty and not args.allow_partial:
        ap.error(f"{empty} rows remain untranslated. Use --allow-partial only for tests.")
    if not args.backup.is_file():
        ap.error("Original backup not found; do not use a previously patched asset.")
    output = args.output_dir / ASSET
    if output.resolve() in {args.backup.resolve(), (args.game_data / ASSET).resolve()}:
        ap.error("The output must be separate from the game file and original backup.")
    if args.backup.resolve() == (args.game_data / ASSET).resolve():
        ap.error("Backup must be a separate file.")
    import UnityPy
    from UnityPy.helpers.TypeTreeGenerator import TypeTreeGenerator
    env = UnityPy.load(str(args.game_data / "globalgamemanagers.assets"), str(args.backup))
    target = next((obj for obj in env.objects
                   if obj.assets_file.name == ASSET and obj.path_id == OBJECT_ID), None)
    if target is None:
        raise RuntimeError("KG3Dialogue object not found; the game version might differ.")
    generator = TypeTreeGenerator(target.assets_file.unity_version)
    for dll in sorted((args.game_data / "Managed").glob("*.dll")):
        try:
            generator.load_dll(dll.read_bytes())
        except Exception as e:
            print(f"Warning: {dll.name}: {e}", file=sys.stderr)
    env.typetree_generator = generator
    data = target.read_typetree()
    if data.get("m_Name") != "KG3Dialogue":
        raise RuntimeError("Unexpected dialogue database.")
    # Index every supported source field; require exact match to the CSV.
    lookup = {}
    for conv in data["conversations"]:
        for entry in conv["dialogueEntries"]:
            fields = {f["title"]: f for f in entry["fields"]}
            for source, dest in (("Dialogue Text", "ru"), ("Menu Text", "Menu Text ru")):
                if not fields.get(source, {}).get("value", "").strip():
                    continue
                k = (str(conv["id"]), str(entry["id"]), dest)
                if k in lookup or dest not in fields:
                    raise RuntimeError(f"Missing or duplicate localization field: {k}")
                lookup[k] = (fields[source]["value"], fields[dest])
    if set(lookup) != {key(r) for r in rows}:
        raise RuntimeError("CSV does not match the original database IDs. Game may have updated.")
    for row in rows:
        source, field = lookup[key(row)]
        if source != row["en"]:
            raise RuntimeError(f"Source changed in database: {key(row)}")
    updated = 0
    for row in rows:
        if not row["pt_BR"].strip():
            continue
        lookup[key(row)][1]["value"] = row["pt_BR"]
        updated += 1
    if not updated:
        raise RuntimeError("No translations to import")
    target.save_typetree(data)
    output.parent.mkdir(parents=True, exist_ok=True)
    blob = target.assets_file.save()
    # Verify the modified object after reserialization, before exposing the file.
    with tempfile.TemporaryDirectory(dir=output.parent, prefix="verify-") as directory:
        tmp = Path(directory) / ASSET
        tmp.write_bytes(blob)
        verify_env = UnityPy.load(str(args.game_data / "globalgamemanagers.assets"), str(tmp))
        verify_env.typetree_generator = generator
        check = next((obj for obj in verify_env.objects
                      if obj.path_id == OBJECT_ID and obj.type.name == "MonoBehaviour"
                      and obj.assets_file.name == ASSET), None)
        if check is None:
            raise RuntimeError("Could not reopen serialized dialogue object.")
        if check.read_typetree() != data:
            raise RuntimeError("Reopened database differs from the expected values.")
        tmp.replace(output)
    print(f"Updated {updated}/{len(rows)} texts")
    print(f"Patch: {output.resolve()} ({len(blob):,} bytes)")
    print("SHA-256:", hashlib.sha256(blob).hexdigest())
    print("Original game and backup untouched. Test in the Russian language.")

if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        sys.exit(f"Error: {exc}")
