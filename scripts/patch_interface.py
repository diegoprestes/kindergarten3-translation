#!/usr/bin/env python3
"""Apply the PT-BR UI tables to a previously translated KG3 asset.
Uses UnityPy raw object access; no DLL typetree reconstruction is needed.
"""
import argparse
import csv
import hashlib
import struct
import re
import tempfile
from pathlib import Path
from paths import ROOT

ASSET = "sharedassets1.assets"
TABLES = {
    1014: "CreditsScene", 1015: "Deaths", 1016: "LabCodes",
    1017: "MissionMap", 1018: "Monstermon", 1019: "MonstermonLocations",
    1020: "MonstermonNames", 1021: "TimePeriods", 1022: "UITable",
    1023: "UnlockedItems",
}
DIALOGUE_ID = 990
GAME_DATA = Path.home() / (
    "Library/Application Support/Steam/steamapps/common/Kindergarten 3/"
    "Kindergarten3.app/Contents/Resources/Data"
)

class Reader:
    def __init__(self, blob):
        self.blob = blob
        self.pos = 28  # Verified MonoBehaviour header for these tables.

    def integer(self):
        value, = struct.unpack_from("<i", self.blob, self.pos)
        self.pos += 4
        return value

    def string(self):
        size = self.integer()
        start = self.pos
        end = start + size
        if size < 0 or end > len(self.blob):
            raise ValueError("Invalid serialized UTF-8 string length")
        value = self.blob[start:end].decode("utf-8")
        self.pos = (end + 3) & ~3
        return value

    def array(self, fn):
        count = self.integer()
        if count < 0 or count > 100000:
            raise ValueError("Invalid serialized array size")
        return [fn() for _ in range(count)]

def parse_table(raw):
    r = Reader(raw)
    name = r.string()
    languages = r.array(r.string)
    language_ids = r.array(r.integer)
    field_ids = r.array(r.integer)
    n = r.integer()
    if n != len(field_ids) or n < 0 or n > 100000:
        raise ValueError(f"{name}: inconsistent field count")
    records = []
    for _ in range(n):
        key = r.string()
        ids = r.array(r.integer)
        strings = r.array(r.string)
        if len(ids) != len(strings) or len(ids) != len(set(ids)):
            raise ValueError(f"{name}/{key}: inconsistent translation arrays")
        records.append({"key": key, "ids": ids, "strings": strings})
    if len(raw) - r.pos != 8:
        raise ValueError(f"{name}: unexpected trailing data size")
    if len(languages) != len(language_ids) or len(set(language_ids)) != len(language_ids):
        raise ValueError(f"{name}: inconsistent language list")
    if set(languages) != {"Default", "zh", "ru"}:
        raise ValueError(f"{name}: unexpected languages {languages}")
    if len({rec["key"] for rec in records}) != len(records):
        raise ValueError(f"{name}: duplicate records")
    return {"header": raw[:28], "name": name, "languages": languages,
            "language_ids": language_ids, "field_ids": field_ids,
            "records": records, "tail": raw[r.pos:]}

def pack_int(n):
    return struct.pack("<i", n)

def pack_string(s):
    b = s.encode("utf-8")
    return pack_int(len(b)) + b + b"\x00" * ((-len(b)) % 4)

def pack_array(items, fn):
    return pack_int(len(items)) + b"".join(fn(item) for item in items)

def encode_table(table):
    return b"".join((
        table["header"], pack_string(table["name"]),
        pack_array(table["languages"], pack_string),
        pack_array(table["language_ids"], pack_int),
        pack_array(table["field_ids"], pack_int),
        pack_int(len(table["records"])),
        b"".join(pack_string(rec["key"]) + pack_array(rec["ids"], pack_int)
                 + pack_array(rec["strings"], pack_string) for rec in table["records"]),
        table["tail"],
    ))

def digest(s):
    return hashlib.sha256(s.encode("utf-8")).hexdigest()

def load_translations(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    idx = {}
    for row in rows:
        key = (row["table"], row["key"])
        if key in idx:
            raise ValueError(f"Duplicate translation: {key}")
        if not row["pt_BR"].strip():
            raise ValueError(f"Empty translation: {key}")
        idx[key] = row
    return idx

def patch_table(raw, name, translations):
    table = parse_table(raw)
    if table["name"] != name:
        raise ValueError(f"Expected {name}; got {table['name']}")
    # Critical: demonstrate that parsing the clean object did not lose any bytes.
    if encode_table(table) != raw:
        raise ValueError(f"{name}: binary round-trip differs; refusing to modify")
    en_id = table["language_ids"][table["languages"].index("Default")]
    ru_id = table["language_ids"][table["languages"].index("ru")]
    keys = {(name, r["key"]) for r in table["records"]}
    if keys != {k for k in translations if k[0] == name}:
        raise ValueError(f"{name}: translation keys do not match the game")
    for record in table["records"]:
        row = translations[(name, record["key"])]
        en_index = record["ids"].index(en_id)
        ru_index = record["ids"].index(ru_id)
        if digest(record["strings"][en_index]) != row["en_sha256"]:
            raise ValueError(f"{name}/{record['key']}: original text changed")
        token_pattern = r"<[^<>]*>|\[[^\[\]]*\]|\{[^{}]*\}"
        if re.findall(token_pattern, record["strings"][en_index]) != re.findall(token_pattern, row["pt_BR"]):
            raise ValueError(f"{name}/{record['key']}: formatting markers changed")
        record["strings"][ru_index] = row["pt_BR"]
    result = encode_table(table)
    if parse_table(result) != table:
        raise ValueError(f"{name}: patched table verification failed")
    return result, len(table["records"])

def main():
    import UnityPy
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source", type=Path, default=ROOT / "patched" / ASSET,
                   help="Existing patch with all Portuguese dialogues. NOT the original backup.")
    p.add_argument("--translations", type=Path, default=ROOT / "translations" / "interface_ptbr.csv")
    p.add_argument("--output", type=Path, default=ROOT / "patched_ui" / ASSET)
    p.add_argument("--game-data", type=Path, default=GAME_DATA)
    args = p.parse_args()
    if not args.source.is_file():
        p.error("Dialogue patch not found. Provide it with --source.")
    if args.source.resolve() in {(args.game_data / ASSET).resolve(),
                                  (ROOT / "backup" / ASSET).resolve()}:
        p.error("Copy the already patched game asset to patched/ first; do not use the original backup.")
    protected = {args.source.resolve(), (args.game_data / ASSET).resolve(),
                 (ROOT / "backup" / ASSET).resolve()}
    if args.output.resolve() in protected:
        p.error("Output must be separate from source, game, and backup.")
    translations = load_translations(args.translations)
    if {k[0] for k in translations} != set(TABLES.values()):
        p.error("The translation directory does not contain exactly the ten tables.")
    env = UnityPy.load(str(args.source))
    objects = {obj.path_id: obj for obj in env.objects if obj.assets_file.name == ASSET}
    if not set(TABLES).issubset(objects) or DIALOGUE_ID not in objects:
        raise RuntimeError("Expected object IDs not found. Check source and game version.")
    # Check all other objects after writing, including the dialogue database.
    expected = {i: hashlib.sha256(o.get_raw_data()).digest()
                for i, o in objects.items()}
    dialogue = objects[DIALOGUE_ID].get_raw_data()
    if "Gosma verde. Gosma verde.".encode("utf-8") not in dialogue:
        raise RuntimeError("Source does not look like the existing PT-BR dialogue patch.")
    total = 0
    for i, name in TABLES.items():
        obj = objects[i]
        if obj.type.name != "MonoBehaviour":
            raise ValueError(f"Unexpected object type for {name}")
        raw, count = patch_table(obj.get_raw_data(), name, translations)
        expected[i] = hashlib.sha256(raw).digest()
        obj.set_raw_data(raw)
        total += count
        print(f"{name}: {count} translated entries")
    if total != len(translations):
        raise ValueError("Translation count mismatch")
    asset = objects[DIALOGUE_ID].assets_file
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=args.output.parent) as tmp:
        target = Path(tmp) / ASSET
        target.write_bytes(asset.save())
        verify = UnityPy.load(str(target))
        actual = {obj.path_id: hashlib.sha256(obj.get_raw_data()).digest()
                  for obj in verify.objects if obj.assets_file.name == ASSET}
        if actual != expected:
            raise RuntimeError("Serialized asset verification failed; output discarded.")
        target.replace(args.output)
    print(f"\nVerified {len(expected)} objects, including unchanged PT-BR dialogues.")
    print(f"Total: {total} interface translations")
    print(f"Patch: {args.output.resolve()}")
    print("Original backup, dialogue patch and installed game were NOT modified.")

if __name__ == "__main__":
    main()
