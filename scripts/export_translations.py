#!/usr/bin/env python3
"""Build an empty translation CSV from an extracted dialogue JSON.

Does not call a translation provider and does not modify game files.
The filled CSVs in translations/ are the source of truth; this only
recreates a blank template if that work has been lost.
"""
import argparse
import csv
import json
import sys
from pathlib import Path

from paths import ROOT


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--input", type=Path, default=ROOT / "KG3Dialogue.json")
    ap.add_argument(
        "--output",
        type=Path,
        default=ROOT / "translations" / "dialogues.csv",
    )
    args = ap.parse_args()
    if not args.input.is_file():
        ap.error("Dialogue JSON not found. Extract it first.")
    filled = {
        (ROOT / "translations" / "dialogues_ptbr.csv").resolve(),
        (ROOT / "translations" / "interface_ptbr.csv").resolve(),
    }
    if args.output.resolve() in filled:
        ap.error("Refusing to overwrite an existing translated CSV.")
    with args.input.open(encoding="utf-8") as file:
        data = json.load(file)
    actors = {
        actor["id"]: next(
            (f["value"] for f in actor["fields"] if f["title"] == "Name"),
            "",
        )
        for actor in data["actors"]
    }
    rows = []
    for conversation in data["conversations"]:
        conversation_fields = {f["title"]: f["value"] for f in conversation["fields"]}
        conversation_name = conversation_fields.get("Title", "")
        for entry in conversation["dialogueEntries"]:
            fields = {f["title"]: f["value"] for f in entry["fields"]}
            actor_id = fields.get("Actor", "")
            actor_name = (
                actors.get(int(actor_id), "") if actor_id.isdigit() else ""
            )
            for source, target in (
                ("Dialogue Text", "ru"),
                ("Menu Text", "Menu Text ru"),
            ):
                text = fields.get(source, "")
                if not text.strip():
                    continue
                rows.append(
                    {
                        "conversation_id": conversation["id"],
                        "conversation_name": conversation_name,
                        "entry_id": entry["id"],
                        "actor": actor_name,
                        "field": source,
                        "target_field": target,
                        "en": text,
                        "pt_BR": "",
                    }
                )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(
            file,
            fieldnames=[
                "conversation_id",
                "conversation_name",
                "entry_id",
                "actor",
                "field",
                "target_field",
                "en",
                "pt_BR",
            ],
        )
        writer.writeheader()
        writer.writerows(rows)
    print(f"Exported: {len(rows)} texts")
    print(f"Conversations: {len(data['conversations'])}")
    print(f"Output: {args.output.resolve()}")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        sys.exit(f"Error: {exc}")
