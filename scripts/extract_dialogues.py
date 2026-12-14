#!/usr/bin/env python3
"""Extract the Kindergarten 3 dialogue database from the original backup.

Reads the backup asset by default. The installed game is already translated,
so extracting it would not reproduce the original database. Does not modify
the game or the backup.
"""
import argparse
import json
import sys
from pathlib import Path

from paths import ROOT

GAME_DATA = Path.home() / (
    "Library/Application Support/Steam/steamapps/common/Kindergarten 3/"
    "Kindergarten3.app/Contents/Resources/Data"
)
ASSET = "sharedassets1.assets"
OBJECT_ID = 990


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--game-data", type=Path, default=GAME_DATA)
    ap.add_argument("--source", type=Path, default=ROOT / "backup" / ASSET)
    ap.add_argument("--output", type=Path, default=ROOT / "KG3Dialogue.json")
    args = ap.parse_args()
    if not args.source.is_file():
        ap.error("Original dialogue asset not found. Pass --source.")
    protected = {
        args.source.resolve(),
        (args.game_data / ASSET).resolve(),
        (ROOT / "backup" / ASSET).resolve(),
        (ROOT / "patched" / ASSET).resolve(),
        (ROOT / "patched_ui" / ASSET).resolve(),
        (ROOT / "patched_static_fonts" / ASSET).resolve(),
    }
    if args.output.resolve() in protected:
        ap.error("Output must be a separate JSON file, not a game or patch asset.")
    import UnityPy
    from UnityPy.helpers.TypeTreeGenerator import TypeTreeGenerator

    env = UnityPy.load(
        str(args.game_data / "globalgamemanagers.assets"),
        str(args.source),
    )
    target = next(
        (
            obj
            for obj in env.objects
            if obj.assets_file.name == ASSET and obj.path_id == OBJECT_ID
        ),
        None,
    )
    if target is None:
        raise RuntimeError("Dialogue object 990 was not found. Check --source.")
    unity_version = target.assets_file.unity_version
    print(f"Unity version: {unity_version}")
    print(f"Database size: {target.byte_size:,} bytes")
    generator = TypeTreeGenerator(unity_version)
    managed_dir = args.game_data / "Managed"
    for dll in sorted(managed_dir.glob("*.dll")):
        try:
            generator.load_dll(dll.read_bytes())
            print(f"Loaded: {dll.name}")
        except Exception as error:
            print(f"Failed to load {dll.name}: {error}", file=sys.stderr)
    env.typetree_generator = generator
    print("Extracting dialogue database...")
    data = target.read_typetree()
    if data.get("m_Name") != "KG3Dialogue":
        raise RuntimeError("Unexpected dialogue database.")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False, indent=2)
    print(f"Exported to: {args.output.resolve()}")
    print(f"JSON size: {args.output.stat().st_size:,} bytes")
    print("\nRoot fields:")
    for key, value in data.items():
        if isinstance(value, list):
            print(f"{key}: {len(value)} entries")
        else:
            print(f"{key}: {type(value).__name__}")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        sys.exit(f"Error: {exc}")
