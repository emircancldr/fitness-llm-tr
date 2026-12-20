"""Egzersiz kataloğunu (JSON) nötr başlıklı CSV'ye çevirir.

Kullanım:
    uv run python src/export_catalog.py KAYNAK.json spec/exercises.csv
"""
import argparse
import csv
import json
from pathlib import Path

COLUMNS = [
    "id", "name", "muscle_group", "secondary_muscles", "equipment",
    "is_compound", "category", "tracking_mode", "equipment_options",
    "search_terms_tr", "contraindicated_injuries",
]


def join_options(options: list[list[str]]) -> str:
    # [["barbell", "bench"], ["dumbbell"]] -> "barbell+bench|dumbbell"
    # [[]] (ekipman gerekmez) -> "none"
    return "|".join("+".join(opt) if opt else "none" for opt in options)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Kaynak katalog JSON")
    parser.add_argument("target", type=Path, help="Hedef CSV")
    args = parser.parse_args()

    exercises = json.loads(args.source.read_text(encoding="utf-8"))

    rows = []
    for ex in exercises:
        rows.append({
            "id": ex["id"],
            "name": ex["name"],
            "muscle_group": ex["muscleGroup"],
            "secondary_muscles": "|".join(ex.get("secondaryMuscles", [])),
            "equipment": ex["equipment"],
            "is_compound": str(ex["isCompound"]).lower(),
            "category": ex["category"],
            "tracking_mode": ex["trackingMode"],
            "equipment_options": join_options(ex["equipmentOptions"]),
            "search_terms_tr": "|".join(ex.get("searchTerms", [])),
            "contraindicated_injuries": "",  # src/contraindications.py kendi kurallarımızla doldurur
        })

    ids = [r["id"] for r in rows]
    assert len(ids) == len(set(ids)), "Tekrarlanan id var!"

    rows.sort(key=lambda r: (r["muscle_group"], r["id"]))
    args.target.parent.mkdir(parents=True, exist_ok=True)
    with args.target.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)

    print(f"{len(rows)} egzersiz -> {args.target}")


if __name__ == "__main__":
    main()