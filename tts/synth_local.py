"""Faz 6.4: TTS-40 metinlerini yazgı-tts-1 ile bu bilgisayarda seslendirir.

  B = ham yazgı: metin olduğu gibi verilir
  C = yazgı + düzeltici: metin önce normalize.prepare()'den geçer (kurallar + okunuş sözlüğü)

Protokol (14 Ara 2026, sesler üretilmeden yazıldı):
  - Düzeltici ve sözlük frozen.json ile donduruldu. Dosyalar değişirse betik durur.
  - Her metin sistem ve ses başına bir kez, aynı tohumla seslendirilir. Beğenilmeyen ses yeniden üretilmez.
  - Tempo 1.0 (ses seçimi sırasında kulakla seçildi). CPU'da çalışır. B ve C aynı metinde art arda üretilir, yük farkı ikisine eşit düşer.
  - İlk ses süresi akış kipinde ayrıca ölçülür. Toplam süre = ön işleme + üretim + mp3'e çevirme.

Kullanım: uv run python tts/synth_local.py [--set sentetik|gercek] [--limit N]     (varsayılan: 40 metnin hepsi, iki ses)
Çıktı: ../karsilastirma/tts/ses/{B,C}/<ses>/<id>.mp3 + ../karsilastirma/tts/yerel.jsonl. Yarıda kalırsa aynı komut devam eder.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import statistics
import subprocess
import sys
import time
from pathlib import Path

import torch
from normalize import prepare
from synth import OUT, SETS, read_jsonl
from yazgi_tts import RATE, YazgiTTS

HERE = Path(__file__).resolve().parent
FROZEN = json.loads((HERE / "frozen.json").read_text(encoding="utf-8"))
VOICES = [FROZEN["ses"]["asil"], FROZEN["ses"]["ikinci"]]
SEED = 2026


def to_mp3(audio, path: Path) -> None:
    """Bulut sesleriyle aynı biçim: 24 kHz, mono, 128 kbps."""
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "f32le", "-ar", str(RATE), "-ac", "1", "-i", "pipe:0", "-b:a", "128k", str(path)],
                   input=audio.astype("float32").tobytes(), check=True)


def speak(tts: YazgiTTS, system: str, voice: str, text: str, path: Path) -> dict:
    start = time.perf_counter()
    given = prepare(text) if system == "C" else text
    prep = time.perf_counter() - start
    start = time.perf_counter()
    stream = tts.stream(given, voice=voice, seed=SEED)
    next(stream)
    first = time.perf_counter() - start
    stream.close()
    start = time.perf_counter()
    audio = tts.say(given, voice=voice, seed=SEED)
    made = time.perf_counter() - start
    seconds = len(audio) / RATE
    if seconds < 3:
        raise RuntimeError(f"ses çok kısa ({seconds:.1f} sn)")
    start = time.perf_counter()
    to_mp3(audio, path)
    mp3 = time.perf_counter() - start
    return {"verilen_metin": given, "ses_sn": round(seconds, 2), "on_isleme_sn": round(prep, 4), "ilk_ses_sn": round(prep + first, 3),
            "uretim_sn": round(made, 3), "mp3_sn": round(mp3, 3), "toplam_sn": round(prep + made + mp3, 3)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--set", choices=SETS)
    ap.add_argument("--limit", type=int)
    ap.add_argument("--out", type=Path, default=OUT, help="deneme için başka klasör")
    args = ap.parse_args()

    for name, want in FROZEN["sha256"].items():
        if hashlib.sha256((HERE / name).read_bytes()).hexdigest() != want:
            print(f"❌ tts/{name} dondurulduktan sonra değişmiş ({FROZEN['tarih']}). Sesler karışmasın diye durdum.")
            return 1
    items = []
    for name in [args.set] if args.set else SETS:
        if not SETS[name].exists():
            print(f"❌ Metin dosyası yok: {SETS[name]}")
            return 1
        items += [{**x, "set": name} for x in read_jsonl(SETS[name])]
    items = items[: args.limit]
    log = args.out / "yerel.jsonl"
    target = lambda s, v, i: args.out / "ses" / s / v / f"{i}.mp3"  # noqa: E731
    sha = {x["id"]: hashlib.sha256(x["text"].encode()).hexdigest()[:12] for x in items}
    done = {(r["sistem"], r["voice"], r["id"]): r for r in read_jsonl(log) if target(r["sistem"], r["voice"], r["id"]).exists()}
    changed = sorted({k[2] for k, r in done.items() if k[2] in sha and r["metin_sha"] != sha[k[2]]})
    if changed:
        print(f"❌ Bu metinler sonradan değişmiş: {', '.join(changed)}. Karışmasın diye durdum.")
        return 1
    jobs = [(s, v, x) for x in items for v in VOICES for s in "BC"]
    todo = [j for j in jobs if (j[0], j[1], j[2]["id"]) not in done]
    print(f"yazgı-tts-1 · {' ve '.join(VOICES)} · B ham, C düzelticili · {len(jobs)} ses, {len(jobs) - len(todo)} hazır, {len(todo)} üretilecek")
    if todo and os.getloadavg()[0] > 3:
        print(f"⚠️ Bilgisayar meşgul (yük {os.getloadavg()[0]:.1f}). Süre de ölçüldüğü için ağır programları kapatman iyi olur.")
    failed = []
    if todo:
        tts = YazgiTTS(device="cpu")
        tts.say("Isınma cümlesi.", voice=VOICES[0], seed=SEED)
        print()
    for n, (system, voice, x) in enumerate(todo, 1):
        path = target(system, voice, x["id"])
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            info = speak(tts, system, voice, x["text"], path)
        except Exception as e:  # tek ses bozulursa ötekiler sürsün
            print(f"   ⚠️ {x['id']} {system} {voice}: {type(e).__name__}: {str(e)[:160]}")
            failed.append(f"{x['id']}/{system}/{voice}")
            continue
        row = {"id": x["id"], "set": x["set"], "sistem": system, "model": "yazgi-tts-1", "voice": voice, "tempo": FROZEN["tempo"], "seed": SEED,
               "emotion": x["emotion"], "karakter": len(x["text"]), **info, "cihaz": "cpu", "is_parcacigi": torch.get_num_threads(),
               "yuk": round(os.getloadavg()[0], 2), "metin_sha": sha[x["id"]], "tarih": dt.datetime.now().isoformat(timespec="seconds")}
        with log.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
        done[system, voice, x["id"]] = row
        print(f"✅ {n:>3}/{len(todo)} {x['id']} {system} {voice:<9} {info['ses_sn']:5.1f} sn ses · {info['toplam_sn']:4.1f} sn'de üretildi")

    print()
    for voice in VOICES:
        for system in "BC":
            rows = [done[system, voice, i] for i in sha if (system, voice, i) in done]
            if rows:
                total = sum(r["ses_sn"] for r in rows)
                print(f"{system} {voice:<9} {len(rows)}/{len(items)} ses · {total / 60:4.1f} dk · üretim/ses oranı "
                      f"{sum(r['toplam_sn'] for r in rows) / total:.3f} · ilk ses {statistics.median(r['ilk_ses_sn'] for r in rows):.2f} sn (ortanca) · "
                      f"dakikada {sum(r['karakter'] for r in rows) / total * 60:.0f} karakter")
    print(f"Dosyalar: {args.out / 'ses'}")
    if failed:
        print(f"❌ Üretilemeyen: {', '.join(failed)}. Aynı komutu yeniden çalıştır.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
