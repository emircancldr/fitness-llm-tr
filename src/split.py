"""4.1 Veri dondurma: data/clean/filtered.jsonl (dedupe + postfilter) → data/final/{train,valid,test}.jsonl + MANIFEST.json

- train/valid: katmanlı ayrım (görev + kategori), valid oranı category_matrix.yaml `targets.valid_ratio` (0,08).
  Her örnek ayrı sentetik profil olduğundan profil sızıntısı yok; test seti zaten ayrı profillerle planlandı.
- Eğitim satırı biçimi (mlx-lm): {"messages": [...], "tools": [...]?}. Öğretmen notları, düşünme metni yok;
  araç argümanları nesne (Gemma 4 şablonu JSON metni kabul etmiyor).
- **İki satır bölme** (PROJECT_PLAN 8.8): araçlı T2 örneği → (a) sistem + kullanıcı → araç çağrısı turu hedef,
  (b) tam konuşma → son JSON hedef. mlx-lm yalnız son asistan mesajını eğitiyorsa araç çağrısı ancak böyle öğrenilir.
  Adım 5.1'de maskeleme doğrulanınca gerekirse `--one-row` ile kapatılır.
- test.jsonl: yalnız GİRDİ (öğrenci mesajları + araçlar + spec kimliği); cevaplar Faz 4/5'te modellerden toplanır.
  Soru üretilemeyen test T2 örnekleri atlanır ve raporlanır.
- MANIFEST.json: sürüm, dosya SHA-256, satır sayıları, dağılım, öğretmen/prompt sürümleri → docs/experiments.md.

Kullanım:
    uv run python src/split.py --version v1.0
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

CLEAN = ROOT / "data" / "clean" / "filtered.jsonl"
FINAL = ROOT / "data" / "final"
TEST_PLAN = ROOT / "data" / "test" / "test_plan.jsonl"
TEST_Q = ROOT / "data" / "test" / "questions.jsonl"


def read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def stratum(r: dict) -> str:
    return "T1" if r["task"] == "T1" else r["category"]


def train_rows(r: dict, two_rows: bool) -> list[dict]:
    t = r["train"]
    msgs = t["messages"]
    base = {"messages": msgs}
    if "tools" in t:
        base["tools"] = t["tools"]
    if not two_rows or r["task"] != "T2":
        return [base]
    idx = next((i for i, m in enumerate(msgs) if m["role"] == "assistant" and m.get("tool_calls")), None)
    if idx is None:          # araçsız cevap → tek satır
        return [base]
    first = {"messages": msgs[: idx + 1], "tools": t["tools"]}
    return [first, base]


def build_test(catalog) -> tuple[list[dict], list[str]]:
    from pilot import build_t2_prompt, prepare
    from tools_exec import load_tools
    tools = load_tools()
    plan = read_jsonl(TEST_PLAN)
    qs = {q["id"]: q["question"] for q in read_jsonl(TEST_Q)}
    rows, missing = [], []
    for s in plan:
        if s["task"] == "T2" and s["id"] not in qs:
            missing.append(s["id"])
            continue
        item = prepare([s], catalog)[0]
        row = {"id": s["id"], "task": s["task"], "category": s["category"], "profile_id": s["profile"]["profile_id"],
               "seed": s["seed"]}
        if s["task"] == "T2":
            item["question"] = qs[s["id"]]
            build_t2_prompt(item, catalog)
            row["messages"] = item["prompt"]["student_messages"]
            row["tools"] = tools
            row["question"] = qs[s["id"]]
        else:
            row["messages"] = item["prompt"]["student_messages"]
        rows.append(row)
    return rows, missing


def write_jsonl(path: Path, rows: list[dict]) -> None:
    with open(path, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def main() -> None:
    import yaml
    from skeleton import load_catalog
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--version", default="v1.0")
    ap.add_argument("--seed", type=int, default=2026)
    ap.add_argument("--one-row", action="store_true", help="araçlı T2'yi iki satıra bölme")
    ap.add_argument("--no-test", action="store_true")
    args = ap.parse_args()

    matrix = yaml.safe_load((ROOT / "spec" / "category_matrix.yaml").read_text(encoding="utf-8"))
    valid_ratio = matrix["targets"]["valid_ratio"]
    recs = read_jsonl(CLEAN)
    if not recs:
        raise SystemExit("data/clean/filtered.jsonl boş: önce src/dedupe.py ve src/postfilter.py")

    rng = random.Random(args.seed)
    groups = defaultdict(list)
    for r in recs:
        groups[stratum(r)].append(r)
    train, valid = [], []
    for g, rs in sorted(groups.items()):
        rs = sorted(rs, key=lambda r: r["id"])
        rng.shuffle(rs)
        n_val = round(len(rs) * valid_ratio)
        if len(rs) >= 4 and n_val == 0:
            n_val = 1
        valid += rs[:n_val]
        train += rs[n_val:]

    two = not args.one_row
    train_out = [row for r in train for row in train_rows(r, two)]
    valid_out = [row for r in valid for row in train_rows(r, two)]
    rng.shuffle(train_out)
    FINAL.mkdir(parents=True, exist_ok=True)
    write_jsonl(FINAL / "train.jsonl", train_out)
    write_jsonl(FINAL / "valid.jsonl", valid_out)
    meta = [{"id": r["id"], "split": "train" if r in train else "valid", "task": r["task"], "category": r["category"],
             "teacher": r["teacher"], "question_model": r.get("question_model"), "prompt_version": r["prompt_version"],
             "seed": r["seed"], "profile_id": r["profile_id"]} for r in train + valid]
    write_jsonl(FINAL / "metadata.jsonl", meta)

    files = ["train.jsonl", "valid.jsonl", "metadata.jsonl"]
    missing = []
    if not args.no_test:
        test_rows, missing = build_test(load_catalog())
        write_jsonl(FINAL / "test.jsonl", test_rows)
        files.append("test.jsonl")

    manifest = {
        "version": args.version, "created_at": dt.datetime.now().isoformat(timespec="seconds"), "seed": args.seed,
        "two_row_split": two, "valid_ratio": valid_ratio,
        "examples": {"train": len(train), "valid": len(valid)},
        "rows": {"train": len(train_out), "valid": len(valid_out)},
        "test_rows": None if args.no_test else len(read_jsonl(FINAL / "test.jsonl")),
        "test_missing_questions": missing,
        "by_stratum": dict(Counter(stratum(r) for r in recs)),
        "by_teacher": dict(Counter(r["teacher"] for r in recs)),
        "by_question_model": dict(Counter(r.get("question_model") for r in recs if r["task"] == "T2")),
        "prompt_versions": dict(Counter(r["prompt_version"] for r in recs)),
        "source": "data/clean/filtered.jsonl",
        "repaired": dict(Counter(x for r in recs for x in r.get("postfilter", {}).get("repaired", []))),
        "exclude_lists": {f.name: sha256(f) for f in sorted((ROOT / "data" / "clean").glob("exclude_*.txt"))},
        "sha256": {f: sha256(FINAL / f) for f in files},
    }
    (FINAL / "MANIFEST.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: manifest[k] for k in ("version", "examples", "rows", "test_rows", "by_teacher")}, ensure_ascii=False))
    if missing:
        print(f"Uyarı: {len(missing)} test T2 örneğinin sorusu yok (atlandı).")
    print(f"Yazıldı: {FINAL.relative_to(ROOT)}/ · SHA-256 MANIFEST.json içinde")


if __name__ == "__main__":
    main()
