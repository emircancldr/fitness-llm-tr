"""TTS metinleri (EVREN): 25 sentetik brifing segmenti (TTS-40'ın açık kısmı) + 388 isim telaffuz sözlüğü taslağı.

Yalnız sentetik metin ve açık katalog isimleri gönderilir. Çıktılar:
  data/tts40/synthetic_segments.jsonl   (25 segment: id, emotion, hard_cases, text, metadata)
  tts/lexicon_draft.tsv                 (id, name, reading) — taslak, tts/build_lexicon.py sözlüğe çevirir

Kullanım:
    uv run python src/tts_gen.py --segments --lexicon
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import datetime as dt
import json
import random
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from llm import Caller, extract_json, make_client  # noqa: E402

MODEL = "glm-5.3"
SECTION_RE = re.compile(r"^## (\w+)\s*$", re.M)
EMOTIONS = ["neutral", "motivating", "calm", "celebratory", "concerned", "energetic", "empathetic"]
HARD = [["set x tekrar (3x12)", "kilogram ondalık (62,5 kg)", "egzersiz adı"],
        ["yüzde (%15)", "RPE / RIR", "soru cümlesi"],
        ["süre (45 dk, 90 sn)", "egzersiz adı", "uzun bileşik kelime"],
        ["1RM", "kcal binlik (2.500 kcal)", "egzersiz adı"],
        ["saat (14:30) ve tarih (12 Aralık)", "soru cümlesi", "uzun bileşik kelime"]]


def system_of(name: str) -> str:
    text = (ROOT / "prompts" / name).read_text(encoding="utf-8")
    parts = SECTION_RE.split(text)
    return dict(zip(parts[1::2], parts[2::2]))["SYSTEM"].strip()


async def segments(caller, names: list[str]) -> None:
    out_path = ROOT / "data" / "tts40" / "synthetic_segments.jsonl"
    rng = random.Random(40)
    sysmsg = system_of("tts_text_v1.md")

    async def one(b: int):
        specs = []
        for j in range(5):
            k = b * 5 + j
            specs.append({"id": f"tts-s{k:02d}", "emotion": EMOTIONS[k % len(EMOTIONS)], "hard_cases": HARD[(b + j) % len(HARD)],
                          "exercise_names": rng.sample(names, 2)})
        user = "Şu 5 segmenti yaz:\n" + "\n".join(json.dumps(s, ensure_ascii=False) for s in specs)
        res = await caller.chat(MODEL, [{"role": "system", "content": sysmsg}, {"role": "user", "content": user}],
                                temperature=0.8, max_tokens=6000, seed=4000 + b, response_format={"type": "json_object"})
        obj, err = extract_json(res.get("content")) if res.get("ok") else (None, res.get("error"))
        items = (obj or {}).get("items", []) if isinstance(obj, dict) else []
        return specs, items, err

    results = await asyncio.gather(*(one(b) for b in range(5)))
    n = 0
    with open(out_path, "w", encoding="utf-8") as f:
        for specs, items, err in results:
            by_id = {i.get("id"): i for i in items if isinstance(i, dict)}
            for s in specs:
                it = by_id.get(s["id"])
                if not it or not it.get("text"):
                    print(f"  ! {s['id']} üretilemedi ({err})")
                    continue
                f.write(json.dumps({**s, "text": it["text"].strip(), "model": MODEL, "prompt_version": "tts_text_v1",
                                    "created_at": dt.datetime.now().isoformat(timespec="seconds")}, ensure_ascii=False) + "\n")
                n += 1
    print(f"Segment: {n}/25 → {out_path.relative_to(ROOT)}")


async def lexicon(caller, rows: list[dict]) -> None:
    out_path = ROOT / "tts" / "lexicon_draft.tsv"
    sysmsg = system_of("lexicon_v1.md")
    chunks = [rows[i:i + 40] for i in range(0, len(rows), 40)]

    async def one(ci: int, chunk: list[dict]):
        user = "\n".join(f"{r['id']}\t{r['name']}" for r in chunk)
        for attempt in range(2):
            res = await caller.chat(MODEL, [{"role": "system", "content": sysmsg}, {"role": "user", "content": user}],
                                    temperature=0.2, max_tokens=8000, seed=5000 + ci + attempt,
                                    response_format={"type": "json_object"})
            obj, _ = extract_json(res.get("content")) if res.get("ok") else (None, None)
            items = (obj or {}).get("items", []) if isinstance(obj, dict) else []
            got = {i.get("id"): i.get("reading") for i in items if isinstance(i, dict) and i.get("reading")}
            if len(got) >= len(chunk) * 0.9:
                return got
        return got

    results = await asyncio.gather(*(one(ci, c) for ci, c in enumerate(chunks)))
    merged = {k: v for d in results for k, v in d.items()}
    with open(out_path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter="\t")
        w.writerow(["id", "name", "reading"])
        for r in rows:
            w.writerow([r["id"], r["name"], merged.get(r["id"], "")])
    print(f"Sözlük: {sum(1 for r in rows if merged.get(r['id']))}/{len(rows)} okunuş → {out_path.relative_to(ROOT)}")


async def main_async(args) -> None:
    with open(ROOT / "spec" / "exercises.csv", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    caller = Caller(make_client(), concurrency=2, retries=10, reasoning_effort="low")
    jobs = []
    if args.segments:
        jobs.append(segments(caller, [r["name"] for r in rows if r["tracking_mode"] != "unsupported"]))
    if args.lexicon:
        jobs.append(lexicon(caller, rows))
    await asyncio.gather(*jobs)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--segments", action="store_true")
    ap.add_argument("--lexicon", action="store_true")
    ap.add_argument("--model", default=MODEL, help="glm meşgulse: deepseek-v4.1-flash")
    a = ap.parse_args()
    MODEL = a.model
    asyncio.run(main_async(a))
