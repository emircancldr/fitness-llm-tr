"""Kardiyo kataloğunu (TypeScript dizi) nötr başlıklı CSV'ye çevirir.

Kaynak dosyadaki her obje `id`, `name`, `modality`, `equipment`, `tags` alanlarıyla okunur.
Açıklama metinleri alınmaz. `contraindicated_injuries` aşağıdaki kendi kurallarımızla doldurulur.

Kullanım:
    uv run python src/export_cardio.py KAYNAK.ts spec/cardio.csv
"""
import argparse
import csv
import re
from pathlib import Path

COLUMNS = ["id", "name_tr", "modality", "equipment", "impact", "tags", "contraindicated_injuries"]

# Darbe seviyesi ve sakatlık kuralları (muhafazakâr, antrenörle gözden geçirilecek)
HIGH_IMPACT_MODALITIES = {"running", "jump_rope", "stairs"}
CONTRAINDICATIONS = {
    "running": ["knee"],
    "jump_rope": ["knee"],
    "stairs": ["knee"],
    "rowing": ["lower_back"],
}

OBJECT_RE = re.compile(r"\{(.*?)\}", re.S)


def field(block: str, name: str) -> str:
    match = re.search(rf'{name}:\s*"([^"]*)"', block)
    return match.group(1) if match else ""


def tags(block: str) -> list[str]:
    match = re.search(r"tags:\s*\[([^\]]*)\]", block)
    return re.findall(r'"([^"]+)"', match.group(1)) if match else []


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("target", type=Path)
    args = parser.parse_args()

    text = args.source.read_text(encoding="utf-8")
    array = text[text.index("CARDIO_EXERCISES"):text.index("]\n\nexport")]

    rows = []
    for block in OBJECT_RE.findall(array):
        modality = field(block, "modality")
        rows.append({
            "id": field(block, "id"),
            "name_tr": field(block, "name"),
            "modality": modality,
            "equipment": field(block, "equipment"),
            "impact": "high" if modality in HIGH_IMPACT_MODALITIES else "low",
            "tags": "|".join(tags(block)),
            "contraindicated_injuries": "|".join(CONTRAINDICATIONS.get(modality, [])),
        })

    ids = [r["id"] for r in rows]
    assert all(ids) and len(ids) == len(set(ids)), "Eksik veya tekrarlanan id var!"

    with args.target.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)

    print(f"{len(rows)} kardiyo -> {args.target}")


if __name__ == "__main__":
    main()
