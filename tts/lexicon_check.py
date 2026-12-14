"""Faz 6.2: tereddütlü okunuşları kulakla seçmek için dinleme sayfası. Her madde 2-3 okunuş, aynı cümle, aynı ses.

Cümleler bu sayfa için yazıldı. Cümlelerdeki egzersiz adlarının TTS-40'ta geçmediği çalışırken denetlenir (sözlük teste göre ayarlanmaz).
Kullanım: uv run python tts/lexicon_check.py   →  ../karsilastirma/tts/sozluk_kontrol/dinle.html
"""
from __future__ import annotations

import html
import json
import subprocess
import sys
from pathlib import Path

import soundfile as sf
from yazgi_tts import RATE, YazgiTTS

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tts"))
from normalize import lexicon  # noqa: E402

OUT = ROOT.parent / "karsilastirma" / "tts" / "sozluk_kontrol"
VOICE, SEED = "female-01", 2026
# başlık: (cümle, {} yerine gelen okunuşlar). Cümlenin kalanı sözlükten geçer.
ITEMS = {
    "Row": ("Şimdi barbel bent ovır {} ile sırtını çalıştır.", ["rov", "rou"]),
    "Machine": ("Sıradaki hareket {} şoldır pres.", ["maşin", "makine", "mışin"]),
    "Calf": ("Standing {} Raise hareketinde topuğunu tam kaldır.", ["kalf", "kaf"]),
    "Curl": ("Dumbbell Hammer {} hareketinde dirseğini oynatma.", ["körl", "kırl"]),
    "Triceps": ("Cable Overhead {} Extension ile arka kolunu bitir.", ["triseps", "trayseps"]),
    "Squat": ("Bugün goblet {} ile ısınıyoruz.", ["skuat", "sıkuat"]),
    "Lunge": ("Dumbbell {} yaparken adımını uzun tut.", ["lanc", "lanç"]),
    "RPE": ("Son seti {} dokuzda bitir.", ["ar pi i", "re pe e", "zorlanma derecesi"]),
    "RIR": ("Bu sette {} bir kalsın.", ["ar ay ar", "re i re"]),
    "HIIT": ("Haftada bir gün {} yapabilirsin.", ["hiit", "hit"]),
    "BMI": ("{} değerin normal aralıkta.", ["beden kitle indeksi", "bi em ay"]),
    "DOMS": ("Bacaklarındaki ağrı {}, birkaç günde geçer.", ["doms", "gecikmeli kas ağrısı"]),
    "Zone": ("Yürüyüşü {} üç temposunda yap.", ["zon", "bölge"]),
}
TEMPO = ("Konuşma hızı", "Geçen hafta düzenini hiç bozmadın, bunu görmek çok güzel. Bu hafta her gün biraz su iç, uykunu da aksatma. "
         "Yarın bacak günü, dinlenmiş gel.", {"normal": 1.0, "1,2 kat hızlı": 1.2})


def main() -> None:
    used = {n.lower() for line in (ROOT / "data/tts40/synthetic_segments.jsonl").read_text(encoding="utf-8").splitlines()
            for n in json.loads(line)["exercise_names"]}
    for name in ("Barbell Bent-Over Row", "Machine Shoulder Press", "Standing Calf Raise", "Dumbbell Hammer Curl",
                 "Cable Overhead Triceps Extension", "Goblet Squat", "Dumbbell Lunge"):
        assert name.lower() not in used, f"{name} testte geçiyor"
    OUT.mkdir(parents=True, exist_ok=True)
    tts = YazgiTTS(device="cpu")

    def clip(name: str, text: str, tempo: float = 1.0) -> str:
        wav = OUT / f"{name}.wav"
        sf.write(wav, tts.say(text, voice=VOICE, seed=SEED), RATE)
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(wav), "-filter:a", f"atempo={tempo}", "-b:a", "96k",
                        str(wav.with_suffix(".mp3"))], check=True)
        wav.unlink()
        return f"{name}.mp3"

    blocks = []
    for n, (title, (sentence, options)) in enumerate(ITEMS.items(), 1):
        rows = []
        for k, reading in enumerate(options):
            before, after = sentence.split("{}")
            text = lexicon(before.strip()) + f" {reading}" + (after[0] if after[:1] == "," else " ") + lexicon(after.lstrip(", "))
            rows.append((reading, clip(f"{n:02d}_{k + 1}", text.strip())))
        blocks.append((title, rows))
    blocks.append((TEMPO[0], [(label, clip(f"99_{k}", TEMPO[1], t)) for k, (label, t) in enumerate(TEMPO[2].items(), 1)]))

    body = "".join(
        f'<section data-t="{html.escape(t)}"><h2>{html.escape(t)}</h2>'
        + "".join(f'<div class=r><label><input type=radio name="{html.escape(t)}" value="{html.escape(r)}"> {html.escape(r)}</label>'
                  f'<audio controls preload="none" src="{f}"></audio></div>' for r, f in rows)
        + f'<input class=n placeholder="Hiçbiri iyi değilse nasıl okunmalı?" aria-label="{html.escape(t)} için not"></section>'
        for t, rows in blocks)
    (OUT / "dinle.html").write_text(f"""<!doctype html><html lang=tr><meta charset=utf-8><meta name=viewport content="width=device-width">
<title>Okunuş kontrolü</title><style>
body{{font:16px/1.5 system-ui;max-width:760px;margin:32px auto 60px;padding:0 20px;background:#faf9f6;color:#1d1d1b}}
h1{{margin:0 0 8px}}h2{{margin:0 0 6px;font-size:18px}}section{{background:#fff;border:1px solid #ddd9d0;border-radius:10px;padding:14px 16px;margin:14px 0}}
.r{{display:flex;flex-wrap:wrap;align-items:center;gap:8px 16px;margin:6px 0}}label{{flex:1 1 180px}}audio{{flex:1 1 300px;height:36px}}
.n{{width:100%;box-sizing:border-box;margin-top:6px;padding:7px 9px;font:inherit;font-size:14px;border:1px solid #ddd9d0;border-radius:7px}}
textarea{{width:100%;box-sizing:border-box;height:120px;font:14px/1.5 ui-monospace,monospace;padding:10px}}button{{font:inherit;padding:9px 16px;margin-top:8px}}</style>
<h1>Hangisi kulağına doğru geliyor?</h1>
<p>Spor salonunda nasıl söyleniyorsa onu seç. Yazılışına değil, duyduğuna bak.</p>{body}
<h2>Sonuç</h2><textarea id=o readonly></textarea><br><button id=c>Kopyala</button>
<script>
const out=document.getElementById('o');
function upd(){{out.value=[...document.querySelectorAll('section')].map(s=>{{const r=s.querySelector('input[type=radio]:checked'),n=s.querySelector('.n').value.trim();
return s.dataset.t+': '+(r?r.value:'-')+(n?' (not: '+n+')':'')}}).join('\\n')}}
document.addEventListener('input',upd);upd();
document.getElementById('c').onclick=()=>{{out.select();document.execCommand('copy');document.getElementById('c').textContent='Kopyalandı'}};
</script></html>""", encoding="utf-8")
    print(f"{sum(len(r) for _, r in blocks)} ses · {OUT / 'dinle.html'}")


if __name__ == "__main__":
    main()
