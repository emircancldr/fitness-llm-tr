"""Faz 0.7 / 6: yazgı-tts-1'in 8 hazır sesini aynı metinlerle konuşturur ve dinleme sayfası hazırlar (ses seçimi).

Metinler TTS-40'ta geçmez: ses, test metinlerine bakılmadan seçilir. Sayılar yazgı'nın zaten doğru okuduğu biçimdedir, çünkü
burada okuma hatası değil ses seçiliyor. Süre de ölçülür (CPU, GPU'yu dil modeline bırakmak için).

Kullanım: uv run python tts/voices.py   →  ../karsilastirma/tts/ses_secimi/dinle.html
"""
from __future__ import annotations

import html
import json
import subprocess
import time
from pathlib import Path

import soundfile as sf
import torch
from yazgi_tts import RATE, YazgiTTS

OUT = Path(__file__).resolve().parents[2] / "karsilastirma" / "tts" / "ses_secimi"
SEED = 2026
TEXTS = {
    "Karşılama": "Merhaba, yeni haftaya hoş geldin! Geçen hafta düzenini hiç bozmadın, bunu görmek çok güzel. "
                 "Bu hafta aynı kararlılıkla devam ediyoruz, hazır mısın?",
    "Açıklama": "Pazartesi günü bacak ve kalça çalışıyoruz. Her harekette 3 set 10 tekrar yapacaksın, setler arasında iki dakika "
                "dinleneceksin. Son tekrarlarda zorlanman normal, ama duruşun bozulursa ağırlığı azalt.",
    "Sakin konuşma": "Bu aralar uykunun azaldığını fark ettim. Toparlanamadığın günlerde kendini zorlaman seni ileri götürmez. "
                     "Bugün hafif bir yürüyüş yap, yarın kaldığımız yerden devam ederiz.",
}


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    start = time.perf_counter()
    tts = YazgiTTS(device="cpu")
    print(f"Model hazır: {time.perf_counter() - start:.1f} sn · {torch.get_num_threads()} iş parçacığı · sesler {list(tts.voices)}\n")
    tts.say("Isınma cümlesi.", seed=SEED)
    rows = []
    for voice in tts.voices:
        for n, (title, text) in enumerate(TEXTS.items(), 1):
            start = time.perf_counter()
            audio = tts.say(text, voice=voice, seed=SEED)
            took, seconds = time.perf_counter() - start, len(audio) / RATE
            wav, mp3 = OUT / f"{voice}_{n}.wav", OUT / f"{voice}_{n}.mp3"
            sf.write(wav, audio, RATE)
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(wav), "-b:a", "96k", str(mp3)], check=True)
            wav.unlink()
            rows.append({"voice": voice, "metin": title, "karakter": len(text), "ses_sn": round(seconds, 2), "uretim_sn": round(took, 2)})
        v = [r for r in rows if r["voice"] == voice]
        sec = sum(r["ses_sn"] for r in v)
        print(f"✅ {voice:<10} {sec:5.1f} sn ses, {sum(r['uretim_sn'] for r in v):4.1f} sn'de üretildi · "
              f"dakikada {sum(r['karakter'] for r in v) / sec * 60:.0f} karakter")
    (OUT / "olcum.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    total = sum(r["ses_sn"] for r in rows)
    print(f"\nToplam {total / 60:.1f} dk ses · üretim/ses oranı {sum(r['uretim_sn'] for r in rows) / total:.2f}")

    def card(voice: str) -> str:
        label = ("Kadın " if voice.startswith("female") else "Erkek ") + voice[-1]
        players = "".join(f'<p>{html.escape(t)}</p><audio controls preload="none" src="{voice}_{n}.mp3"></audio>'
                          for n, t in enumerate(TEXTS, 1))
        return f"<section><h3>{label}</h3>{players}</section>"

    groups = "".join(f"<h2>{g}</h2><div class=g>{''.join(card(v) for v in tts.voices if v.startswith(p))}</div>"
                     for g, p in (("Kadın sesleri", "female"), ("Erkek sesleri", "male")))
    texts = "".join(f"<li><b>{html.escape(t)}:</b> {html.escape(x)}</li>" for t, x in TEXTS.items())
    (OUT / "dinle.html").write_text(f"""<!doctype html><html lang=tr><meta charset=utf-8><meta name=viewport content="width=device-width">
<title>Ses seçimi</title><style>
body{{font:16px/1.5 system-ui;max-width:1100px;margin:32px auto;padding:0 20px;background:#faf9f6;color:#1d1d1b}}
.g{{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:16px}}
section{{background:#fff;border:1px solid #ddd9d0;border-radius:10px;padding:14px 16px}}
h1,h3{{margin:0 0 8px}}section p{{margin:10px 0 4px;font-size:14px;color:#5c5a54}}audio{{width:100%}}</style>
<h1>Bir kadın, bir erkek sesi seç</h1>
<p>Koç gibi duyulan, uzun dinleyince yormayan ve kelimeleri net söyleyen sesi ara. Sekiz ses de aynı üç metni okuyor.</p>
<ol>{texts}</ol>{groups}</html>""", encoding="utf-8")
    print(f"Dinleme sayfası: {OUT / 'dinle.html'}")


if __name__ == "__main__":
    main()
