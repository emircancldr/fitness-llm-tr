"""3.5 Tekrar ayıklama: data/raw/samples.jsonl → data/clean/clean.jsonl (+ rapor)

Yerel çalışır (API yok). Adımlar:
1. Yalnız validator'dan geçen kayıtlar; aynı id birden çok kez geçtiyse en sonuncusu.
2. Birebir tekrar: normalleştirilmiş metin aynıysa (T2: kullanıcı mesajı + geçmiş; T1: rationale) ilk örnek kalır.
3. Yakın tekrar: kelime 3'lü parçalarının (shingle) Jaccard benzerliği eşiği aşıyorsa ilk örnek kalır.
   Karşılaştırma aynı görev + kategori içinde yapılır (farklı kategoride benzer metin sorun değil).
   T2 kullanıcı mesajı eşiği 0,6 · T2 cevap 0,75 · T1 gerekçe 0,7.
Atılan her örneğin nedeni ve benzediği örnek raporlanır (data/clean/dedupe_report.md).

Kullanım:
    uv run python src/dedupe.py                 # ayıkla + rapor
    uv run python src/dedupe.py --dry-run       # yalnız rapor
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw" / "samples.jsonl"
OUT_DIR = ROOT / "data" / "clean"
THRESH = {"t2_question": 0.6, "t2_reply": 0.75, "t1_rationale": 0.7}
# T1 prompt dosyası 6 Ara 21:57:09'da v2.1'e güncellendi; prompt her çağrıda dosyadan okunduğu için çalışan üretim
# yeni metni hemen kullandı ama etiket "v2" kaldı. İstek başlangıcı (created_at - total_s) bu andan sonraysa v2.1,
# bitişi önceyse v2, arada kalırsa (istek sürerken dosya değişti) "v2|v2.1" yazılır. Ham dosyaya dokunulmaz.
T1_V21_FROM = dt.datetime.fromisoformat("2026-12-06T21:57:09")


def fix_prompt_version(r: dict) -> None:
    if r["task"] != "T1" or r.get("prompt_version") != "teacher_program_v2":
        return
    end = dt.datetime.fromisoformat(r["created_at"])
    start = end - dt.timedelta(seconds=float(r.get("total_s") or 0))
    if start >= T1_V21_FROM:
        r["prompt_version"] = "teacher_program_v2.1"
    elif end >= T1_V21_FROM:
        r["prompt_version"] = "teacher_program_v2|v2.1"
TR_MAP = str.maketrans({"ı": "i", "ş": "s", "ğ": "g", "ü": "u", "ö": "o", "ç": "c", "İ": "i", "â": "a", "î": "i"})


def norm(text: str) -> str:
    t = unicodedata.normalize("NFKC", text or "").lower().translate(TR_MAP)
    t = re.sub(r"[^\w\s]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def shingles(text: str, n: int = 3) -> set[str]:
    w = norm(text).split()
    if len(w) < n:
        return {" ".join(w)} if w else set()
    return {" ".join(w[i:i + n]) for i in range(len(w) - n + 1)}


def jaccard(a: set, b: set) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def last_assistant(rec: dict) -> dict:
    try:
        return json.loads(rec["train"]["messages"][-1]["content"])
    except (KeyError, json.JSONDecodeError, TypeError):
        return {}


def keys_of(rec: dict) -> dict[str, str]:
    """Benzerlik için karşılaştırılan metinler."""
    out: dict[str, str] = {}
    if rec["task"] == "T1":
        out["t1_rationale"] = last_assistant(rec).get("rationale", "")
    else:
        q = rec.get("question") or {}
        hist = " ".join(h["content"] for h in q.get("history", []) if h.get("role") == "user")
        out["t2_question"] = (hist + " " + q.get("message", "")).strip()
        out["t2_reply"] = last_assistant(rec).get("reply", "")
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--input", default=str(RAW))
    args = ap.parse_args()

    latest: dict[str, dict] = {}
    n_raw = n_fail = 0
    for line in Path(args.input).read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            r = json.loads(line)
        except json.JSONDecodeError:
            continue
        n_raw += 1
        if not r.get("ok") or "train" not in r:
            n_fail += 1
            continue
        latest[r["id"]] = r
    recs = sorted(latest.values(), key=lambda r: r["created_at"])
    for r in recs:
        fix_prompt_version(r)

    kept, dropped = [], []
    seen_exact: dict[tuple, str] = {}
    pools: dict[tuple, list[tuple[str, dict[str, set]]]] = defaultdict(list)   # (görev, kategori) → [(id, shingles)]
    for r in recs:
        texts = keys_of(r)
        group = (r["task"], r["category"] if r["task"] == "T2" else "T1")
        reason = None
        for k, txt in texts.items():
            ek = (k, norm(txt))
            if ek[1] and ek in seen_exact:
                reason = (f"exact_{k}", seen_exact[ek], 1.0)
                break
        if not reason:
            sh = {k: shingles(t) for k, t in texts.items()}
            for other_id, other_sh in pools[group]:
                for k, s in sh.items():
                    sim = jaccard(s, other_sh.get(k, set()))
                    if sim >= THRESH[k]:
                        reason = (f"near_{k}", other_id, round(sim, 2))
                        break
                if reason:
                    break
        if reason:
            dropped.append({"id": r["id"], "category": r["category"], "teacher": r["teacher"], "reason": reason[0],
                            "similar_to": reason[1], "similarity": reason[2]})
            continue
        for k, txt in texts.items():
            if norm(txt):
                seen_exact[(k, norm(txt))] = r["id"]
        pools[group].append((r["id"], {k: shingles(t) for k, t in texts.items()}))
        r.setdefault("validation", {})["dedupe_ok"] = True
        kept.append(r)

    by = Counter((r["task"], r["category"].split(".")[0] if "." in r["category"] else r["task"]) for r in kept)
    teach = Counter(r["teacher"] for r in kept)
    report = ["# Tekrar ayıklama raporu", "",
              f"- Ham kayıt: {n_raw} · validator'dan geçmeyen deneme: {n_fail} · geçen benzersiz id: {len(recs)}",
              f"- Kalan: **{len(kept)}** · atılan (tekrar): {len(dropped)} "
              f"({dict(Counter(d['reason'] for d in dropped))})",
              f"- Görev dağılımı: {dict(by)}", f"- Öğretmen dağılımı: {dict(teach)}",
              f"- Prompt sürümleri: {dict(Counter(r['prompt_version'] for r in kept))}",
              f"- Eşikler (Jaccard, kelime 3'lü): {THRESH}", "", "## Atılanlar (ilk 50)", "",
              "| id | kategori | neden | benzediği | benzerlik |", "|---|---|---|---|---|"]
    report += [f"| {d['id']} | {d['category']} | {d['reason']} | {d['similar_to']} | {d['similarity']} |" for d in dropped[:50]]
    text = "\n".join(report) + "\n"
    print(text)
    if args.dry_run:
        return
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with open(OUT_DIR / "clean.jsonl", "w", encoding="utf-8") as f:
        for r in kept:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    with open(OUT_DIR / "dropped_dedupe.jsonl", "w", encoding="utf-8") as f:
        for d in dropped:
            f.write(json.dumps(d, ensure_ascii=False) + "\n")
    (OUT_DIR / "dedupe_report.md").write_text(text, encoding="utf-8")
    print(f"Yazıldı: {(OUT_DIR / 'clean.jsonl').relative_to(ROOT)}")


if __name__ == "__main__":
    main()
