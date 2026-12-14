"""Faz 8.4: TTS-40 seslerini Whisper ile yazıya döker ve okunması gereken metinle karşılaştırır (WER/CER).

Protokol (14 Ara 2026, yazıya dökülen metinler görülmeden yazıldı):
  - Whisper large-v3, dil Türkçe, sıcaklık 0, ipucu metni yok, önceki cümleye bakmaz. Bütün sistemler aynı ayarla dinlenir.
  - Beklenen metin, yazılı metnin söylenişidir. İki taraf da aynı canon() fonksiyonundan geçer: sayılar yazıya çevrilir, egzersiz adları tek
    yazıma iner, kabul edilen okunuşlar eşitlenir (aşağıdaki FOLDS). Bir okunuş kabul ediliyorsa her sistemde kabul edilir:
      62,5 = "altmış iki buçuk" = "altmış iki virgül beş"     kg = "kilogram" = "kilo"     kcal = "kilokalori" = "kalori"
      3x12 = "üç set on iki tekrar" = "üç çarpı on iki" = "üçe on iki"     1RM = "bir tekrar maksimum" = harf harf okunuş
      RPE = "zorlanma derecesi" = harf harf okunuş (İngilizce veya Türkçe)     RIR = harf harf okunuş     8-12 = "sekiz (ila) on iki"
  - Bitişik/ayrı yazım farkı hata değildir (puş ap = puşap).
  - Hata üç gruba ayrılır: Türkçe kelimeler, sayı ve birimler, egzersiz adları. Ad grubunda Whisper'ın kendi yanılması da vardır, bu yüzden
    adlar ve kritik ifadeler ayrıca kulakla denetlenir. Whisper'ın akıllıca düzelttiği yanlış okumalar burada görünmez, onu da kulak yakalar.

Kullanım: uv run python tts/eval_tts.py              # eksik sesleri dinler, sonra puanlar (kaldığı yerden devam eder)
          uv run python tts/eval_tts.py --puanla     # yalnız puanlar
Çıktı: ../karsilastirma/tts/whisper.jsonl, ../karsilastirma/tts/wer.json, ../karsilastirma/tts/wer_farklar.txt (metinler özel, yayımlanmaz)
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sys
import time
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

import numpy as np
from normalize import load_lexicon, prepare
from synth import OUT, ROOT, SETS, read_jsonl
from yazgi_tts.frontend import normalize as spoken

WHISPER = "mlx-community/whisper-large-v3-mlx"
SYSTEMS = [("A", "alloy"), ("B", "female-01"), ("C", "female-01"), ("B", "male-04"), ("C", "male-04")]
CLASSES = ("türkçe", "sayı", "ad")
NUMBER = "sıfır bir iki üç dört beş altı yedi sekiz dokuz on yirmi otuz kırk elli altmış yetmiş seksen doksan yüz bin".split()
UNIT = {"set", "tekrar", "kilo", "kalori", "dakika", "saniye", "yüzde", "buçuk", "saat"}
W = f"(?:{'|'.join(NUMBER)})"
WS = rf"{W}(?: {W})*"
FOLDS = [
    (r"\bkilo(?:gram)?(?!kal|met|gram)\w*", "kilo"), (r"\bkilokalori", "kalori"),
    (r"\bbir ?tekrar ?maksimum\w*|\bbir ?(?:re ?me|ar ?em|er ?em|r ?m)\b\w*", "1rm"),
    (r"\bzorlanma derecesi\w*|\b(?:ar ?pi ?[iy]+|[re]+ ?pe ?e|r ?p ?e)\b", "rpe"),
    (r"\b(?:ar ?ay ?ar|[re]+ ?[ıi] ?[re]+|r ?i ?r)\b", "rir"),
    (rf"\b({W}) (?:virgül|nokta) beş\b(?! (?:yüz|bin))", r"\1 buçuk"), (rf"\b({W}) nokta (?={W}\b)", r"\1 "), (rf"\b({W}) (?:ila|ile|tire) (?={W}\b)", r"\1 "),
    (r"\bdörde\b", "dörte"), (rf"\b(bir|iki|üç|dört|beş)(?:y?[ea]) (?={W}\b)", r"\1 çarpı "),
    (rf"\b({WS}) (?:çarpı|x|iks|kere|kez) ({WS})\b(?: tekrar\b)?", r"\1 set \2 tekrar"),
]


@lru_cache
def english_spacing() -> tuple[frozenset[str], dict[str, str]]:
    """Katalogdaki tek kelimeler (pulldown) ve yan yana geçen kelime çiftleri (pushup → push up): yalnız boşluk farkını gidermek için."""
    pairs, table = {}, load_lexicon()
    for r in csv.DictReader((ROOT / "spec" / "exercises.csv").open(encoding="utf-8")):
        words = re.findall(r"[a-z]+", r["name"].lower())
        pairs |= {a + b: f"{a} {b}" for a, b in zip(words, words[1:]) if len(a + b) > 4}
    singles = {k for k in (*table["word"], *table["name_word"]) if len(k) > 5}
    return frozenset(singles), {k: v for k, v in pairs.items() if k not in singles}


def fix_spacing(text: str) -> str:
    singles, pairs = english_spacing()
    for k in ("RPE", "RIR"):                                      # RPE9'da, RP-E9, R.I.R. 2 → kısaltma ayrı, sayı ayrı
        text = re.sub(r"\b" + r"[-. ]?".join(k) + r"(?:[-.](?=\s|\d)|\b|(?=\d))\s*(?=\d)?", f"{k} ", text)
    text = re.sub(r"[A-Za-z]+", lambda m: pairs.get(m[0].lower(), m[0]), text)
    return re.sub(r"\b([A-Za-z]+)[ -](?=([A-Za-z]+))", lambda m: m[1] if (m[1] + m[2]).lower() in singles else m[0], text)


def canon(text: str) -> list[str]:
    t = spoken(prepare(fix_spacing(text))).replace("I", "ı").replace("İ", "i").lower()
    t = t.translate(str.maketrans("âîû", "aiu", "'’̇"))
    t = " ".join(re.sub(r"[^\w\s]|_", " ", t).split())
    for pattern, to in FOLDS:
        t = re.sub(pattern, to, t)
    return t.split()


def align(ref: list[str], hyp: list[str]) -> list[tuple[str, list[int], list[int]]]:
    """Kelime hizalaması: en az hata. Yan yana kelimelerin birleşimi aynıysa (puş ap / puşap) hata sayılmaz."""
    n, m = len(ref), len(hyp)
    cost = np.full((n + 1, m + 1), np.inf)
    back: dict[tuple[int, int], tuple[int, int, str]] = {}
    cost[0, 0] = 0
    for i in range(n + 1):
        for j in range(m + 1):
            options = []
            if i and j:
                same = ref[i - 1] == hyp[j - 1]
                options.append((cost[i - 1, j - 1] + (not same), 1, 1, "=" if same else "değişti"))
            for a in range(1, 4):
                for b in range(1, 4):
                    if a != b and i >= a and j >= b and "".join(ref[i - a:i]) == "".join(hyp[j - b:j]):
                        options.append((cost[i - a, j - b], a, b, "="))
            if i:
                options.append((cost[i - 1, j] + 1, 1, 0, "eksik"))
            if j:
                options.append((cost[i, j - 1] + 1, 0, 1, "fazla"))
            if options:
                best = min(options, key=lambda o: o[0])
                cost[i, j] = best[0]
                back[i, j] = best[1:]
    ops, i, j = [], n, m
    while i or j:
        a, b, op = back[i, j]
        ops.append((op, list(range(i - a, i)), list(range(j - b, j))))
        i, j = i - a, j - b
    return ops[::-1]


def edit_distance(a: str, b: str) -> int:
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        prev, row[0] = row[0], i
        for j, y in enumerate(b, 1):
            prev, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, prev + (x != y))
    return row[-1]


@lru_cache
def name_readings() -> frozenset[str]:
    return frozenset(canon_word for reading in load_lexicon()["word"].values() for canon_word in reading.split()) - {"hak"}      # hack → "hak", Türkçede başka kelime


def classes(ref: list[str], names: tuple[str, ...]) -> list[str]:
    out = ["türkçe"] * len(ref)
    for i, w in enumerate(ref):
        if w in NUMBER[2:] or w in ("1rm", "rpe", "rir"):
            out[i] = "sayı"
    for _ in range(2):                                            # sayıya komşu birimler ve "bir"
        for i, w in enumerate(ref):
            if w in UNIT | {"bir"} and "sayı" in out[max(0, i - 1):i + 2] and (w != "bir" or i + 1 < len(ref) and ref[i + 1] in NUMBER + ["1rm"]):
                out[i] = "sayı"
    for i, w in enumerate(ref):
        if w in name_readings():
            out[i] = "ad"
    for name in names:
        part = canon(name)
        for i in range(len(ref) - len(part) + 1):
            if ref[i:i + len(part) - 1] == part[:-1] and ref[i + len(part) - 1].startswith(part[-1]):
                out[i:i + len(part)] = ["ad"] * len(part)
    return out


def score(text: str, names: tuple[str, ...], heard: str) -> dict:
    ref, hyp = canon(text), canon(heard)
    kinds = classes(ref, names)
    errors, total, diffs = dict.fromkeys(CLASSES, 0), {c: kinds.count(c) for c in CLASSES}, []
    last = 0
    for op, r, h in align(ref, hyp):
        last = r[-1] if r else last
        if op != "=":
            errors[kinds[last]] += 1
            diffs.append((kinds[last], op, " ".join(ref[k] for k in r), " ".join(hyp[k] for k in h)))
    a, b = "".join(ref), "".join(hyp)
    return {"hata": errors, "kelime": total, "harf_hata": edit_distance(a, b), "harf": len(a), "farklar": diffs}


def transcribe(items: dict[str, dict]) -> int:
    import mlx_whisper
    log = OUT / "whisper.jsonl"
    path = lambda s, v, i: OUT / "ses" / s / (f"{i}.mp3" if s == "A" else f"{v}/{i}.mp3")  # noqa: E731
    done = {(r["sistem"], r["voice"], r["id"]): r["ses_sha"] for r in read_jsonl(log)}
    jobs = [(s, v, i, path(s, v, i)) for i in items for s, v in SYSTEMS]
    missing = [str(p) for *_, p in jobs if not p.exists()]
    if missing:
        print(f"❌ {len(missing)} ses eksik, ilki: {missing[0]}")
        return 1
    sha = {j[:3]: hashlib.sha256(j[3].read_bytes()).hexdigest()[:12] for j in jobs}
    changed = [k for k, h in done.items() if k in sha and sha[k] != h]
    if changed:
        print(f"❌ {len(changed)} ses, dinlendikten sonra değişmiş: {changed[:3]}. Karışmasın diye durdum.")
        return 1
    todo = [j for j in jobs if j[:3] not in done]
    print(f"Whisper large-v3 · {len(jobs)} ses, {len(jobs) - len(todo)} hazır, {len(todo)} dinlenecek\n")
    start = time.perf_counter()
    for n, (s, v, i, p) in enumerate(todo, 1):
        t = time.perf_counter()
        res = mlx_whisper.transcribe(str(p), path_or_hf_repo=WHISPER, language="tr", temperature=0.0, condition_on_previous_text=False)
        row = {"id": i, "set": items[i]["set"], "sistem": s, "voice": v, "metin": res["text"].strip(), "ses_sha": sha[s, v, i],
               "en_yuksek_sikistirma": round(max((x["compression_ratio"] for x in res["segments"]), default=0), 2),
               "en_dusuk_logprob": round(min((x["avg_logprob"] for x in res["segments"]), default=0), 3), "sure_sn": round(time.perf_counter() - t, 2)}
        with log.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
        left = (time.perf_counter() - start) / n * (len(todo) - n) / 60
        print(f"✅ {n:>3}/{len(todo)} {i} {s} {v:<9} {row['sure_sn']:4.1f} sn · kalan ~{left:.0f} dk")
    return 0


def report(items: dict[str, dict]) -> None:
    rows = defaultdict(dict)
    for r in read_jsonl(OUT / "whisper.jsonl"):
        if r["id"] in items:
            x = items[r["id"]]
            rows[x["set"], r["sistem"], r["voice"]][r["id"]] = score(x["text"], tuple(x.get("exercise_names", ())), r["metin"])
    result, lines = {}, []
    for name in SETS:
        n = sum(x["set"] == name for x in items.values())
        print(f"\n{name.upper()} ({n} metin)          WER     türkçe   sayı     ad      CER    hatasız metin")
        for s, v in SYSTEMS:
            g = rows[name, s, v]
            if len(g) < n:
                print(f"  {s} {v:<9} eksik ({len(g)}/{n})")
                continue
            rate = {c: sum(r["hata"][c] for r in g.values()) / max(1, sum(r["kelime"][c] for r in g.values())) for c in CLASSES}
            wer = sum(sum(r["hata"].values()) for r in g.values()) / sum(sum(r["kelime"].values()) for r in g.values())
            cer = sum(r["harf_hata"] for r in g.values()) / sum(r["harf"] for r in g.values())
            perfect = sum(not r["farklar"] for r in g.values())
            result[f"{name}/{s}/{v}"] = {"wer": wer, "cer": cer, "grup_wer": rate, "hatasiz": perfect, "metin": n,
                                         "kelime": {c: sum(r["kelime"][c] for r in g.values()) for c in CLASSES},
                                         "hata": {c: sum(r["hata"][c] for r in g.values()) for c in CLASSES}}
            print(f"  {s} {v:<9}        %{wer * 100:5.1f}   %{rate['türkçe'] * 100:5.1f}  %{rate['sayı'] * 100:5.1f}  %{rate['ad'] * 100:5.1f}  %{cer * 100:5.1f}   {perfect}/{n}")
            lines += [f"\n## {name} {s} {v}"] + [f"{i}  [{k}] {op}: '{a}' → '{b}'" for i, r in g.items() for k, op, a, b in r["farklar"]]
        rng = np.random.default_rng(2026)
        for (s1, v1), (s2, v2) in ((("B", "female-01"), ("C", "female-01")), (("B", "male-04"), ("C", "male-04")),
                                   (("A", "alloy"), ("C", "female-01")), (("A", "alloy"), ("C", "male-04"))):
            g1, g2 = rows[name, s1, v1], rows[name, s2, v2]
            if len(g1) < n or len(g2) < n:
                continue
            ids = list(g1)
            e1, e2, w = (np.array([sum(g[i][k].values()) for i in ids]) for g, k in ((g1, "hata"), (g2, "hata"), (g1, "kelime")))
            pick = rng.integers(0, n, (10_000, n))
            diff = (e1[pick].sum(1) - e2[pick].sum(1)) / w[pick].sum(1) * 100
            low, high = np.percentile(diff, [2.5, 97.5])
            mean = (e1.sum() - e2.sum()) / w.sum() * 100
            result[f"{name}/fark/{s1}-{v1}_{s2}-{v2}"] = {"puan": mean, "ga95": [low, high]}
            print(f"  {s1} ({v1}) eksi {s2} ({v2}): {mean:+.1f} puan, %95 aralık [{low:+.1f}, {high:+.1f}]")
    (OUT / "wer.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    (OUT / "wer_farklar.txt").write_text("\n".join(lines), encoding="utf-8")
    print(f"\nAyrıntı: {OUT / 'wer_farklar.txt'}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--puanla", action="store_true", help="yalnız puanla")
    args = ap.parse_args()
    items = {x["id"]: {**x, "set": name} for name, p in SETS.items() for x in read_jsonl(p)}
    if not args.puanla and (code := transcribe(items)):
        return code
    report(items)
    return 0


if __name__ == "__main__":
    sys.exit(main())
