"""Ek ses denetimi: ses modeli cümle atlamış ya da uzun süre susmuş mu? (14 Ara 2026, WER farkları okunurken fark edildi, sonradan eklendi)

  atlama   : beklenen metinde art arda en az 2 Türkçe kelime Whisper dökümünde hiç yok (eval_tts.py hizalaması)
  sessizlik: sesin içinde en az 2 sn boyunca RMS, en yüksek RMS'in %1'inin altında (50 ms'lik pencereler)

Kullanım: uv run python tts/skip_check.py   →  ../karsilastirma/tts/atlama.json
"""
import json
import subprocess

import numpy as np
from eval_tts import SYSTEMS, align, canon, classes
from quality import quiet_gaps
from synth import OUT, SETS, read_jsonl

SR = 16000


def pauses(path) -> list[tuple[float, float]]:
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(path), "-f", "f32le", "-ac", "1", "-ar", str(SR), "-"], capture_output=True, check=True).stdout
    return quiet_gaps(np.frombuffer(raw, np.float32), SR)


def skipped(text: str, names: tuple, heard: str) -> list[str]:
    ref, runs, run = canon(text), [], []
    kinds = classes(ref, names)
    for op, r, _ in [*align(ref, canon(heard)), ("=", [], [])]:
        if op == "eksik" and kinds[r[0]] == "türkçe":
            run += r
        else:
            runs += [" ".join(ref[k] for k in run)] * (len(run) >= 2)
            run = []
    return runs


def main() -> None:
    items = {x["id"]: x for p in SETS.values() for x in read_jsonl(p)}
    heard = {(r["id"], r["sistem"], r["voice"]): r["metin"] for r in read_jsonl(OUT / "whisper.jsonl")}
    result = {}
    for s, v in SYSTEMS:
        found = {}
        for i, x in items.items():
            gap = pauses(OUT / "ses" / s / (f"{i}.mp3" if s == "A" else f"{v}/{i}.mp3"))
            skip = skipped(x["text"], tuple(x.get("exercise_names", ())), heard[i, s, v])
            if gap or skip:
                found[i] = {"atlanan": skip, "sessizlik_bas_sure": gap}
        result[f"{s}/{v}"] = found
        print(f"{s} {v:<9} {len(found)}/{len(items)} seste sorun")
        for i, f in found.items():
            print(f"    {i}  {f['atlanan']}  {f['sessizlik_bas_sure']}")
    (OUT / "atlama.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
