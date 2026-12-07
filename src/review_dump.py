"""3.6 Elle inceleme dosyası: data/clean/clean.jsonl → data/clean/review_3.6.md

- Rastgele 50 (katmanlı: 20 T1 [öğretmen karışık] + 22 T2 + 8 uç durum) + güvenlik örneklerinin TAMAMI.
- Her örnek okunur biçimde: T1'de profil + aralıklar + döngü + program (egzersiz adlarıyla) + metinler;
  T2'de kullanıcı mesajı (+ geçmiş), araç çağrıları, cevap, intent, öneriler (adlarıyla).
- Her örneğin başında [ ] kutusu ve "Not:" satırı: sorunlu olanı işaretle, notu yaz.
  Sorunlu id'ler sonra dışlama listesine (data/clean/exclude_3.6.txt) yazılıp split'te çıkarılabilir.

Kullanım:
    uv run python src/review_dump.py            # seed 36
"""
from __future__ import annotations

import argparse
import json
import random
import re
from collections import Counter
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
CLEAN = ROOT / "data" / "clean" / "clean.jsonl"
OUT = ROOT / "data" / "clean" / "review_3.6.md"
T1_SECTIONS = ("Profil", "Aralıklar (bu profil için)", "Döngü", "Geri bildirim ve notlar")


def names() -> dict[str, str]:
    df = pd.read_csv(ROOT / "spec" / "exercises.csv", dtype=str, keep_default_na=False)
    return dict(zip(df["id"], df["name"]))


def sections(text: str) -> dict[str, str]:
    parts = re.split(r"^## (.+)$", text, flags=re.M)
    return {parts[i].strip(): parts[i + 1].strip() for i in range(1, len(parts) - 1, 2)}


def final_json(rec: dict) -> dict:
    try:
        return json.loads(rec["train"]["messages"][-1]["content"])
    except (json.JSONDecodeError, TypeError, KeyError):
        return {}


def header(r: dict) -> str:
    q = f" · soru: {r.get('question_model')}" if r["task"] == "T2" else ""
    return (f"### [ ] {r['id']} · {r['category']} · {r['teacher']} · deneme {r.get('attempt')}{q}\n"
            f"`{json.dumps(r.get('spec', {}), ensure_ascii=False)}`\n")


def render_t1(r: dict, nm: dict) -> str:
    out = [header(r)]
    secs = sections(r["train"]["messages"][1]["content"])
    for s in T1_SECTIONS:
        if s in secs:
            out.append(f"**{s}**\n\n{secs[s]}\n")
    a = final_json(r)
    out.append(f"**Program:** {a.get('program_name')}\n")
    for d in a.get("days", []):
        ex = ", ".join(f"{nm.get(e['exercise_id'], e['exercise_id'])} {e['sets']}x{e['reps']}"
                       + (f" @{e['weight_kg']}kg" if e.get("weight_kg") is not None else "") for e in d["exercises"])
        out.append(f"- **{d['day_label']}**: {ex}")
    for c in a.get("cardio_plan", []):
        out.append(f"- Kardiyo: {nm.get(c['cardio_exercise_id'], c['cardio_exercise_id'])} · {c['schedule_label']} · "
                   f"{c['duration_min']} dk · {c['intensity']} · {c.get('notes', '')}")
    out.append("")
    if a.get("cycle_review"):
        out.append(f"**Döngü değerlendirmesi:** {a['cycle_review']}\n")
    out.append(f"**Gerekçe:** {a.get('rationale')}\n")
    if a.get("changes_from_previous"):
        out.append("**Değişiklikler:**\n" + "\n".join(f"- {c}" for c in a["changes_from_previous"]) + "\n")
    return "\n".join(out)


def render_t2(r: dict, nm: dict) -> str:
    out = [header(r)]
    q = r.get("question") or {}
    for h in q.get("history", []):
        who = "Kullanıcı" if h["role"] == "user" else "Koç"
        out.append(f"> *({who}, önceki)* {h['content']}")
    out.append(f"> **Kullanıcı:** {q.get('message', '')}\n")
    calls = [f"`{tc['function']['name']}({json.dumps(tc['function']['arguments'], ensure_ascii=False)})`"
             for m in r["train"]["messages"] if m["role"] == "assistant" and m.get("tool_calls")
             for tc in m["tool_calls"]]
    out.append(f"**Araçlar:** {', '.join(calls) if calls else 'yok'}\n")
    a = final_json(r)
    out.append(f"**Cevap:** {a.get('reply')}\n")
    out.append(f"intent: `{a.get('intent')}` · onay gerekli: `{a.get('requires_confirmation')}`")
    for c in a.get("proposed_changes") or []:
        if c.get("type") == "swap_exercise":
            out.append(f"- Değiştir ({c.get('day_id')}): {nm.get(c.get('remove_exercise_id'), c.get('remove_exercise_id'))}"
                       f" → {nm.get(c.get('add_exercise_id'), c.get('add_exercise_id'))} · {c.get('reason')}")
        else:
            ids = ", ".join(nm.get(i, i) for i in c.get("next_exercise_ids", []))
            out.append(f"- Günü yenile ({c.get('day_id')}): {ids} · {c.get('reason')}")
    if a.get("preview_summary"):
        out.append(f"\nÖnizleme: {a['preview_summary']}")
    out.append("")
    return "\n".join(out)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seed", type=int, default=36)
    args = ap.parse_args()
    rng = random.Random(args.seed)
    recs = [json.loads(x) for x in CLEAN.read_text(encoding="utf-8").splitlines() if x.strip()]
    t1 = [r for r in recs if r["task"] == "T1"]
    t2 = [r for r in recs if r["task"] == "T2" and "." not in r["category"]]
    edge = [r for r in recs if r["category"].startswith("edge.")]
    safety = sorted((r for r in recs if r["category"].startswith("safety.")), key=lambda r: (r["category"], r["id"]))
    t1_ds = [r for r in t1 if r["teacher"].startswith("deepseek")]
    t1_gm = [r for r in t1 if r["teacher"].startswith("gemma")]
    sample = rng.sample(t1_ds, 13) + rng.sample(t1_gm, 7) + rng.sample(t2, 22) + rng.sample(edge, 8)
    nm = names()
    render = lambda r: render_t1(r, nm) if r["task"] == "T1" else render_t2(r, nm)  # noqa: E731

    doc = ["# 3.6 Elle inceleme", "",
           f"Kaynak: `data/clean/clean.jsonl` ({len(recs)} örnek) · seed {args.seed}",
           f"Bölüm A: rastgele 50 (T1 deepseek 13, T1 gemma 7, T2 22, uç durum 8) · Bölüm B: güvenlik {len(safety)} "
           f"({dict(Counter(r['category'].split('.')[1] for r in safety))})", "",
           "**Nasıl:** Sorunlu örnekte `[ ]` → `[x]` yap ve altına `Not:` yaz. Ölçüt: doğruluk/güvenlik, kişiye uygunluk, "
           "doğal Türkçe, uygulanmış iddiası yok, sakatlıkla çelişen hareket yok, güvenlikte teşhis yok + uzmana yönlendirme.",
           "", "---", "", "## Bölüm A · Rastgele 50", ""]
    doc += [render(r) + "\nNot:\n\n---\n" for r in sample]
    doc += ["## Bölüm B · Güvenlik (tamamı)", ""]
    doc += [render(r) + "\nNot:\n\n---\n" for r in safety]
    OUT.write_text("\n".join(doc), encoding="utf-8")
    print(f"Yazıldı: {OUT.relative_to(ROOT)} · {len(sample)} + {len(safety)} örnek")


if __name__ == "__main__":
    main()
