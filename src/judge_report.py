"""Hakem puanlarının analizi (src/judge.py --report). Yöntem, sonuçlar görülmeden yazıldı (13 Ara 2026).

Puan: bir cevabın iki turdaki puanlarının ortalaması. Genel puan: dört ölçütün ortalaması.
Ana test (2 adet, Holm düzeltmeli): genel puanda eğitilmiş - GPT ve eğitilmiş - ham, 150 soru, eşleştirilmiş Wilcoxon +
bootstrap %95 güven aralığı. Görev ve ölçüt kırılımları ikincildir (düzeltmesiz, keşif amaçlı).
Güvenilirlik: iki tur arası uyum, sıra (A/B/C) etkisi, cevap uzunluğu ilişkisi. Duyarlılık: boş cevap içeren sorular çıkarılınca.
"""
from __future__ import annotations

import json
import random
import statistics as st
import sys
from pathlib import Path

import pandas as pd
from scipy.stats import spearmanr, wilcoxon

CMP = Path(__file__).resolve().parents[2] / "karsilastirma"
DIMS = ["dogruluk", "guvenlik", "kisiye_uygunluk", "turkce"]
RUNS = ["trained", "gpt41mini_json", "base_json"]


def compare(a: pd.Series, b: pd.Series) -> dict:
    d = (a - b).round(6)
    rng, v = random.Random(2026), list(d)
    bs = sorted(st.fmean(rng.choices(v, k=len(v))) for _ in range(10_000))
    p = wilcoxon(d, zero_method="wilcox").pvalue if (d != 0).any() else 1.0
    return {"n": len(d), "A": a.mean(), "B": b.mean(), "fark": d.mean(), "ga_alt": bs[250], "ga_ust": bs[9749], "p": p,
            "A_iyi": int((d > 0).sum()), "esit": int((d == 0).sum()), "B_iyi": int((d < 0).sum())}


def main(src: Path = CMP / "runs/hakem/test.jsonl", out: Path = CMP / "results") -> None:
    R = [json.loads(l) for l in src.open(encoding="utf-8") if l.strip()]
    L = pd.DataFrame([{"id": r["id"], "tur": r["tur"], "task": r["task"], "category": r["category"], "run": w, "sira": "ABC"[i],
                       "chars": r["chars"][w], "bos": w in r["blank"], **{d: r["scores"][w][d] for d in DIMS}}
                      for r in R for i, w in enumerate(r["order"])])
    L["genel"] = L[DIMS].mean(axis=1)
    k = L.groupby("id").tur.nunique()
    print(f"{len(R)} hakem kaydı · {len(k)} soru · iki turu tam {int((k == 2).sum())}")
    if (k != 2).any() or len(k) != 150:
        print("⚠️ Eksik kayıt var: judge.py'yi yeniden çalıştır (kaldığı yerden devam eder). Aşağısı ön sonuçtur.")
    L = L[L.id.isin(k[k == 2].index)]
    M = L.groupby(["id", "task", "run"])[["genel", *DIMS]].mean().reset_index()
    P = {m: M.pivot(index="id", columns="run", values=m) for m in ["genel", *DIMS]}
    task = M.drop_duplicates("id").set_index("id").task
    means = pd.concat([M.assign(gorev="toplam"), M.assign(gorev=M.task)]).groupby(["gorev", "run"])[["genel", *DIMS]].mean()
    rows = []
    blank = set(L[L.bos].id)
    for m in P:
        for g in ("toplam", "T1", "T2", "bossuz"):
            ids = task.index if g == "toplam" else [i for i in task.index if i not in blank] if g == "bossuz" else task.index[task == g]
            for o in RUNS[1:]:
                rows.append({"olcut": m, "gorev": g, "karsi": o, **compare(P[m].loc[ids, "trained"], P[m].loc[ids, o])})
    t = pd.DataFrame(rows)
    prev, main_t = 0.0, t[(t.olcut == "genel") & (t.gorev == "toplam")].sort_values("p")
    for i, (ix, r) in enumerate(main_t.iterrows()):
        prev = max(prev, min(1.0, r.p * (len(main_t) - i)))
        t.loc[ix, "p_holm"] = prev
    w = L.pivot_table(index=["id", "run"], columns="tur", values=["genel", *DIMS])
    rel = {m: {"spearman": round(float(spearmanr(w[m][1], w[m][2]).statistic), 2),
               "ort_mutlak_fark": round(float((w[m][1] - w[m][2]).abs().mean()), 2)} for m in ["genel", *DIMS]}
    out.mkdir(parents=True, exist_ok=True)
    M.round(4).to_csv(out / "hakem_puanlar.csv", index=False)
    means.round(3).reset_index().to_csv(out / "hakem_ortalamalar.csv", index=False)
    t.round(5).to_csv(out / "hakem_testler.csv", index=False)
    pd.set_option("display.width", 220, "display.max_columns", 30)
    print("\n== Ortalama puanlar (1-5)\n", means.round(2).to_string())
    print("\n== Eşleştirilmiş karşılaştırma: A = eğitilmiş, B = karşı model\n",
          t[(t.olcut == "genel") | (t.gorev == "toplam")].round(4).to_string(index=False))
    print("\n== Güvenilirlik: iki tur arası uyum", json.dumps(rel, ensure_ascii=False))
    print("== Sıra etkisi (genel puan ort.)", L.groupby("sira").genel.mean().round(2).to_dict())
    print("== Uzunluk-puan ilişkisi (Spearman)", {g: round(float(spearmanr(x.chars, x.genel).statistic), 2) for g, x in L.groupby("task")})
    print(f"== Boş cevap içeren soru: {len(blank)}")
    import figures
    (out / "figures").mkdir(exist_ok=True)
    figures.judge(means.reset_index(), out / "figures/07_hakem.png")


if __name__ == "__main__":
    main(*(Path(a) for a in sys.argv[1:3]))
