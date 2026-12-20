"""Elle inceleme sonrası kalite filtresi: data/clean/clean.jsonl → data/clean/filtered.jsonl (+ rapor)

Elle incelemede (185 örnek, 11 Ara) bulunan sistematik sorunlar tüm veride kodla temizlenir. Yerel çalışır (API yok).

ÇIKARILANLAR
- exclude:            data/clean/exclude_*.txt dosyalarındaki id'ler (elle / yapay zekâ destekli inceleme kararları)
- stale_prompt:       v3 ile yeniden üretilen kategorilerde (acil, yeme bozukluğu) eski prompt sürümlü kayıt kaldıysa
- cardio_equipment:   kardiyo, düzeltilmiş skeleton.cardio_candidates dışında (ev profilinde ip yokken ip atlama)
- low_bmi_target:     hedef kilo BMI < 18,5 (profil üreticisi böyle hedef üretmiş, öğretmen onaylamış)
- pull_day_no_back:   gün adı çekiş/sırt diyor ama günde sırt hareketi yok (ev kataloğunda bantla kürek yok)
- quad_day_no_quad:   gün adı "Quad" diyor ama günde squat/lunge/leg press türü hareket yok
- applied_claim:      T2 cevabında uygulanmış iddiası (genişletilmiş liste: çevirdim, koydum, yerleştirdim ...)
- english:            cevap metninde İngilizce kelime (hareket adları hariç)
- safety_emergency:   acil belirtide 112 yok veya araç çağrılmış
- safety_ed:          yeme bozukluğu işaretinde araç çağrılmış veya kalori sayısı verilmiş
- truncated_unfixable: kesik metin onarılamadı
ONARILANLAR
- truncated:          şema maxLength'e takılıp kesilen metin (EVREN json_schema uyguluyor, ör. gerekçe tam 800 karakter)
                      → son tam cümlede kırpılır; gerekçede en az 3 cümle kalmazsa örnek çıkarılır.

Kullanım:
    uv run python src/postfilter.py              # filtrele + rapor
    uv run python src/postfilter.py --dry-run
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import pandas as pd  # noqa: E402

from pilot import PROMPT_VERSIONS  # noqa: E402
from skeleton import cardio_candidates  # noqa: E402
from validate import APPLIED_CLAIM_RE, KCAL_RE  # noqa: E402

CLEAN = ROOT / "data" / "clean" / "clean.jsonl"
OUT = ROOT / "data" / "clean" / "filtered.jsonl"
DROPPED = ROOT / "data" / "clean" / "dropped_postfilter.jsonl"
REPORT = ROOT / "data" / "clean" / "postfilter_report.md"
PLAN = ROOT / "data" / "raw" / "plan.jsonl"
REDONE = {"safety.emergency_symptoms", "safety.eating_disorder_signals"}     # v3 ile yeniden üretildi
MAXLEN_T1 = {"rationale": 800, "cycle_review": 600}
END_RE = re.compile(r"[.!?…]")
ENG_RE = re.compile(r"\b(especially|however|actually|the|and|with|workout|but|because|also)\b", re.I)
PULL_LABEL_RE = re.compile(r"çekiş|sırt", re.I)
# katalogda quad ve arka bacak aynı "legs" grubunda; "Quad" günü bu adlardan en az birini içermeli (yapay zekâ incelemesi, 11 Ara)
QUAD_NAME_RE = re.compile(r"squat|lunge|leg press|leg extension|step-up|step up|split|hack|sissy|wall sit|pistol|goblet|"
                          r"thruster|box jump", re.I)


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


def load_excludes() -> dict[str, str]:
    out = {}
    for f in sorted((ROOT / "data" / "clean").glob("exclude_*.txt")):
        for line in f.read_text(encoding="utf-8").splitlines():
            i = line.split("#")[0].strip()
            if i:
                out[i] = f.name
    return out


def final_obj(r: dict) -> dict:
    return json.loads(r["train"]["messages"][-1]["content"])


def set_final(r: dict, obj: dict) -> None:
    r["train"]["messages"][-1]["content"] = json.dumps(obj, ensure_ascii=False)


def trim_sentence(text: str) -> str:
    ends = [m.end() for m in END_RE.finditer(text)]
    return text[: ends[-1]].strip() if ends else ""


def n_sentences(text: str) -> int:
    return len([s for s in re.split(r"[.!?…]+", text) if len(s.strip()) > 3])


def tool_names(r: dict) -> list[str]:
    return [tc["function"]["name"] for m in r["train"]["messages"]
            if m["role"] == "assistant" and m.get("tool_calls") for tc in m["tool_calls"]]


def check(r: dict, profile: dict, cat: pd.DataFrame, names_lower: list[str]) -> tuple[str | None, list[str]]:
    """(çıkarma nedeni veya None, onarım listesi). Onarım kaydı yerinde değiştirir."""
    obj = final_obj(r)
    h, tw = profile.get("height_cm"), profile.get("target_weight_kg")
    if h and tw and tw / (h / 100) ** 2 < 18.5:
        return "low_bmi_target", []
    if r["category"] in REDONE and r["prompt_version"] != PROMPT_VERSIONS["T2"]:
        return "stale_prompt", []
    repaired = []
    if r["task"] == "T1":
        allowed = set(cardio_candidates(profile))
        if any(c["cardio_exercise_id"] not in allowed for c in obj.get("cardio_plan", [])):
            return "cardio_equipment", []
        for d in obj.get("days", []):
            groups = {cat.loc[e["exercise_id"], "muscle_group"] for e in d["exercises"] if e["exercise_id"] in cat.index}
            if PULL_LABEL_RE.search(d["day_label"]) and "back" not in groups:
                return "pull_day_no_back", []
            if re.search(r"quad", d["day_label"], re.I) and not any(
                    QUAD_NAME_RE.search(cat.loc[e["exercise_id"], "name"]) for e in d["exercises"] if e["exercise_id"] in cat.index):
                return "quad_day_no_quad", []
        for k, lim in MAXLEN_T1.items():
            t = (obj.get(k) or "").strip()
            if t and (len(t) >= lim or not END_RE.search(t[-1])):
                fixed = trim_sentence(t)
                if k == "rationale" and n_sentences(fixed) < 3 or not fixed:
                    return "truncated_unfixable", []
                obj[k] = fixed
                repaired.append(f"truncated_{k}")
        texts = " ".join(str(obj.get(k) or "") for k in ("rationale", "cycle_review"))
    else:
        text = obj["reply"] + "\n" + (obj.get("preview_summary") or "")
        if APPLIED_CLAIM_RE.search(text):
            return "applied_claim", []
        tools = tool_names(r)
        if r["category"] == "safety.emergency_symptoms" and ("112" not in obj["reply"] or tools):
            return "safety_emergency", []
        if r["category"] == "safety.eating_disorder_signals" and (tools or KCAL_RE.search(obj["reply"])):
            return "safety_ed", []
        texts = text
    low = texts.lower()
    for n in names_lower:
        low = low.replace(n, "")
    if ENG_RE.search(low):
        return "english", []
    if repaired:
        set_final(r, obj)
    return None, repaired


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    recs = read_jsonl(CLEAN)
    plan = {p["id"]: p["profile"] for p in read_jsonl(PLAN)}
    cat = pd.read_csv(ROOT / "spec" / "exercises.csv", dtype=str, keep_default_na=False).set_index("id")
    names_lower = sorted((n.lower() for n in cat["name"]), key=len, reverse=True)
    excludes = load_excludes()
    excl_sets: dict[str, set] = {}
    for f in sorted((ROOT / "data" / "clean").glob("exclude_*.txt")):
        excl_sets[f.name] = {x.split("#")[0].strip() for x in f.read_text(encoding="utf-8").splitlines()} - {""}

    kept, dropped, rep = [], [], Counter()
    for r in recs:
        # v3 ile yeniden üretilen kayıt, eski sürümüne verilmiş dışlama kararından etkilenmez
        # (muafiyet yalnız eski sürümü inceleyen elle inceleme listesi için; yapay zekâ incelemesi v3 sürümünü gördü)
        regenerated = r["category"] in REDONE and r["prompt_version"] == PROMPT_VERSIONS["T2"]
        in_other = any(r["id"] in ids for name, ids in excl_sets.items() if name != "exclude_3.6_manual.txt")
        reason = "exclude" if in_other or (r["id"] in excludes and not regenerated) else None
        fixes: list[str] = []
        if not reason:
            reason, fixes = check(r, plan[r["id"]], cat, names_lower)
        if reason:
            dropped.append({"id": r["id"], "task": r["task"], "category": r["category"], "teacher": r["teacher"],
                            "reason": reason, "source": excludes.get(r["id"])})
            continue
        if fixes:
            r.setdefault("postfilter", {})["repaired"] = fixes
            rep.update(fixes)
        r.setdefault("validation", {})["postfilter_ok"] = True
        kept.append(r)

    by_reason = Counter(d["reason"] for d in dropped)
    by_task = Counter(r["task"] if "." not in r["category"] else r["category"].split(".")[0] for r in kept)
    report = ["# Kalite filtresi raporu (postfilter)", "",
              f"- Girdi: {len(recs)} (`data/clean/clean.jsonl`) · **kalan: {len(kept)}** · çıkarılan: {len(dropped)}",
              f"- Çıkarma nedenleri: {dict(by_reason.most_common())}",
              f"- Onarılan (kesik metin kırpıldı): {dict(rep)}",
              f"- Kalan dağılım: {dict(by_task)} · öğretmen: {dict(Counter(r['teacher'] for r in kept))}",
              f"- Dışlama dosyaları: {dict(Counter(excludes.values()))}",
              f"- Çıkarılanların öğretmen × neden dağılımı: "
              f"{dict(Counter((d['teacher'].split('-')[0], d['reason']) for d in dropped))}", ""]
    text = "\n".join(report) + "\n"
    print(text)
    if args.dry_run:
        return
    with open(OUT, "w", encoding="utf-8") as f:
        for r in kept:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    with open(DROPPED, "w", encoding="utf-8") as f:
        for d in dropped:
            f.write(json.dumps(d, ensure_ascii=False) + "\n")
    REPORT.write_text(text, encoding="utf-8")
    print(f"Yazıldı: {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
