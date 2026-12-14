"""Faz 4.4: TTS-40 metinlerini A sistemiyle (bulut, gpt-4o-mini-tts) seslendirir. B ve C (yazgı, yerel): synth_local.py.

Protokol (13 Ara 2026, sesler üretilmeden yazıldı):
  - Metin olduğu gibi gönderilir: ön işleme, düzeltme, okunuşa çevirme yok.
  - Her metin bir kez seslendirilir, beğenilmeyen ses yeniden üretilmez. Yalnız API hatası veya bozuk dosya yinelenir.
  - Ses, hız ve ton cümleleri ayar dosyasından okunur (özel klasör, git dışı).
  - İstekler sırayla gider. İlk ses süresi ve toplam süre ölçülür; token sayısı API'den gelirse maliyet onunla hesaplanır.
Bulut sesleri yayımlanmaz (git dışı), yalnız özet ölçüler paylaşılır.

Kullanım:
  uv run python tts/synth.py [--limit 2]        # 25 sentetik metin
  uv run python tts/synth.py --set gercek       # 15 gerçek metin (özel klasör)
Çıktı: ../karsilastirma/tts/ses/A/<id>.mp3 + ../karsilastirma/tts/A.jsonl. Yarıda kalırsa aynı komut kaldığı yerden devam eder.
"""
from __future__ import annotations

import argparse
import base64
import datetime as dt
import hashlib
import io
import json
import os
import sys
import time
from pathlib import Path

import soundfile as sf
from dotenv import load_dotenv
from openai import OpenAI

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT.parent / "karsilastirma" / "tts"
SETS = {
    "sentetik": ROOT / "data" / "tts40" / "synthetic_segments.jsonl",
    "gercek": ROOT.parent / "private" / "tts40_real" / "segments.jsonl",
}
PRICE = {"input": 0.60, "output": 12.00, "tarih": "2026-12-13"}  # $/1M token (metin girdi, ses çıktı), resmi model sayfası
TRIES = 3


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()] if path.exists() else []


def synth_cloud(client: OpenAI, text: str, cfg: dict, emotion: str) -> tuple[bytes, dict]:
    """Tek metni seslendirir. SSE yalnız teslim biçimidir: ilk ses süresini ve token sayısını görmemizi sağlar."""
    tone = cfg["instructions"][cfg["emotion_map"].get(emotion, emotion)] + cfg["suffix"]
    audio, usage, first = bytearray(), None, None
    start = time.perf_counter()
    with client.audio.speech.with_streaming_response.create(
        model=cfg["model"], voice=cfg["voice"], input=text, instructions=tone, speed=cfg["speed"],
        response_format="mp3", stream_format="sse",
    ) as res:
        for line in res.iter_lines():
            if not line.startswith("data:") or line[5:].strip() == "[DONE]":
                continue
            event = json.loads(line[5:])
            if event.get("type") == "speech.audio.delta":
                first = first or time.perf_counter() - start
                audio += base64.b64decode(event["audio"])
            elif event.get("type") == "speech.audio.done":
                usage = event.get("usage")
            elif event.get("type") == "error" or event.get("error"):
                raise RuntimeError(f"akış hatası: {event}")
    if usage is None:
        raise RuntimeError("akış tamamlanmadan bitti (kapanış olayı gelmedi)")
    return bytes(audio), {"ilk_ses_sn": round(first or 0, 3), "toplam_sn": round(time.perf_counter() - start, 3), "usage": usage}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--set", choices=SETS, default="sentetik")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--settings", type=Path, default=OUT / "bulut_ayari.json")
    args = ap.parse_args()

    source = SETS[args.set]
    if not source.exists():
        print(f"❌ Metin dosyası yok: {source}")
        return 1
    load_dotenv(ROOT / ".env")
    if not os.getenv("OPENAI_API_KEY"):
        print("❌ .env içinde OPENAI_API_KEY yok")
        return 1
    cfg = json.loads(args.settings.read_text(encoding="utf-8"))
    cfg_hash = hashlib.sha256(args.settings.read_bytes()).hexdigest()[:12]
    items = read_jsonl(source)
    log, audio_dir = OUT / "A.jsonl", OUT / "ses" / "A"
    audio_dir.mkdir(parents=True, exist_ok=True)

    done = {}
    for r in read_jsonl(log):
        if (audio_dir / f"{r['id']}.mp3").exists():
            done[r["id"]] = r
    text_hash = {x["id"]: hashlib.sha256(x["text"].encode()).hexdigest()[:12] for x in items}
    changed = [i for i, r in done.items() if i in text_hash and (r["metin_sha"] != text_hash[i] or r["ayar_sha"] != cfg_hash)]
    if changed:
        print(f"❌ Bu seslerin metni veya ayarı sonradan değişmiş: {', '.join(changed)}. Karışmasın diye durdum.")
        return 1
    todo = [x for x in items if x["id"] not in done][: args.limit]
    print(f"A sistemi · {cfg['model']} · ses {cfg['voice']} · hız {cfg['speed']} · {len(items)} metin, "
          f"{len(done.keys() & text_hash.keys())} hazır, {len(todo)} üretilecek\n")

    client, failed = OpenAI(max_retries=2, timeout=120), []
    for n, x in enumerate(todo, 1):
        for attempt in range(1, TRIES + 1):
            try:
                audio, info = synth_cloud(client, x["text"], cfg, x["emotion"])
                with sf.SoundFile(io.BytesIO(audio)) as f:
                    seconds = len(f.read()) / f.samplerate
                if seconds < 3:
                    raise RuntimeError(f"ses çok kısa ({seconds:.1f} sn)")
                break
            except Exception as e:  # ağ, API veya bozuk ses: aynı metin yeniden denenir
                print(f"   ⚠️ {x['id']} deneme {attempt}: {type(e).__name__}: {str(e)[:160]}")
                time.sleep(3 * attempt)
        else:
            failed.append(x["id"])
            continue
        u = info["usage"]
        cost = (u["input_tokens"] * PRICE["input"] + u["output_tokens"] * PRICE["output"]) / 1e6
        (audio_dir / f"{x['id']}.mp3").write_bytes(audio)
        row = {"id": x["id"], "set": args.set, "sistem": "A", "model": cfg["model"], "voice": cfg["voice"], "speed": cfg["speed"],
               "emotion": x["emotion"], "karakter": len(x["text"]), "ses_sn": round(seconds, 2), **info,
               "maliyet_usd": round(cost, 6), "fiyat": PRICE, "deneme": attempt, "bayt": len(audio),
               "metin_sha": text_hash[x["id"]], "ayar_sha": cfg_hash, "tarih": dt.datetime.now().isoformat(timespec="seconds")}
        with log.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
        done[x["id"]] = row
        print(f"✅ {n:>2}/{len(todo)} {x['id']}  {seconds:5.1f} sn ses · {info['toplam_sn']:4.1f} sn'de geldi · {cost * 100:.2f} sent")

    rows = [done[i] for i in text_hash if i in done]
    if rows:
        total, cost = sum(r["ses_sn"] for r in rows), sum(r["maliyet_usd"] for r in rows)
        print(f"\nToplam {len(rows)}/{len(items)} ses · {total / 60:.1f} dk · ${cost:.3f} · dakika başı ${cost / total * 60:.4f}")
        print(f"Dosyalar: {audio_dir}")
    if failed:
        print(f"❌ Üretilemeyen: {', '.join(failed)}. Aynı komutu yeniden çalıştır.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
