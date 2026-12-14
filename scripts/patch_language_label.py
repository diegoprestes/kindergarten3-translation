#!/usr/bin/env python3
"""Optional: relabel the Russian option on the title screen without changing locale ID."""
import argparse
import hashlib
import tempfile
from pathlib import Path
from patch_interface import GAME_DATA
from paths import ROOT

def main():
    import UnityPy
    from UnityPy.helpers.TypeTreeGenerator import TypeTreeGenerator
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--game-data", type=Path, default=GAME_DATA)
    p.add_argument("--source", type=Path, default=ROOT / "backup" / "level1",
                   help="Original level1. Defaults to backup/level1.")
    p.add_argument("--output", type=Path, default=ROOT / "patched_ui" / "level1")
    args = p.parse_args()
    source = args.source
    if args.output.resolve() in {source.resolve(), (args.game_data / "level1").resolve(),
                                 (ROOT / "backup" / "level1").resolve()}:
        p.error("Output cannot overwrite the source, installed game or backup.")
    env = UnityPy.load(str(args.game_data / "globalgamemanagers.assets"), str(source))
    objects = {o.path_id: o for o in env.objects if o.assets_file.name == "level1"}
    target = objects.get(3321)
    if target is None or target.type.name != "MonoBehaviour":
        raise RuntimeError("Language-label object not found.")
    generator = TypeTreeGenerator(target.assets_file.unity_version)
    for dll in sorted((args.game_data / "Managed").glob("*.dll")):
        try:
            generator.load_dll(dll.read_bytes())
        except Exception as error:
            print(f"Warning: {dll.name}: {error}")
    env.typetree_generator = generator
    data = target.read_typetree()
    if data.get("m_text") != "Русский":
        raise RuntimeError("The expected original label was not found; no patch generated.")
    expected = {i: hashlib.sha256(o.get_raw_data()).digest()
                for i, o in objects.items() if i != target.path_id}
    data["m_text"] = "Português"
    target.save_typetree(data)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=args.output.parent) as directory:
        path = Path(directory) / "level1"
        path.write_bytes(target.assets_file.save())
        check = UnityPy.load(str(args.game_data / "globalgamemanagers.assets"), str(path))
        check.typetree_generator = generator
        objs = {o.path_id: o for o in check.objects if o.assets_file.name == "level1"}
        if {i: hashlib.sha256(o.get_raw_data()).digest() for i, o in objs.items()
                if i != target.path_id} != expected:
            raise RuntimeError("Unexpected changes to unrelated objects.")
        if objs[target.path_id].read_typetree() != data:
            raise RuntimeError("Language label verification failed.")
        path.replace(args.output)
    print(f"Patch: {args.output.resolve()}")
    print("Russian locale ID remains unchanged. No game files were modified.")

if __name__ == "__main__":
    main()
