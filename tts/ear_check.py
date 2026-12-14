"""Faz 8.4: sayı, kısaltma ve egzersiz adlarının doğru okunup okunmadığını kulakla denetler (Whisper'ın göremediği hatalar).

Protokol (14 Ara 2026, sayfa dinlenmeden yazıldı):
  - 25 zor metinden 12'si rastgele seçilir (tohum 2026), tek koşul: her zor kalıp türü en az bir kez geçsin. Whisper sonucuna bakılmaz.
  - Üç sistem: A (bulut), C female-01, C male-04. Sıra her metinde karışık, sistem adı sayfada yazmaz. Sesler tanınabildiği için tam kör değildir.
  - Her kritik ifade tek tek işaretlenir: doğru / anlaşılır ama garip / yanlış (atlanan ifade de yanlış).

Kullanım: uv run python tts/ear_check.py build     →  ../karsilastirma/tts/kulak_kontrol/dinle.html
          uv run python tts/ear_check.py score sonuc.txt
"""
from __future__ import annotations

import html
import json
import random
import re
import shutil
import sys
from collections import Counter, defaultdict
from pathlib import Path

from synth import OUT, SETS, read_jsonl

DIR = OUT / "kulak_kontrol"
SYSTEMS = [("A", "alloy"), ("C", "female-01"), ("C", "male-04")]
N, SEED = 12, 2026
PATTERNS = {"set x tekrar": r"\d+x\d+", "kilo": r"\d+,\d+ kg", "yüzde": r"%\d+", "RPE": r"RPE \d+", "RIR": r"RIR \d+", "kcal": r"\d[\d.]* kcal",
            "1RM": r"1RM", "saniye": r"\d+ sn", "dakika": r"\d+ dk", "tarih": r"\d+ Aralık", "saat": r"\d\d[.:]\d\d"}
HINT = {"set x tekrar": "üç set on iki tekrar ya da üç çarpı on iki", "kilo": "altmış iki buçuk ya da virgül beş", "RPE": "ar pi i, re pe e ya da zorlanma derecesi",
        "RIR": "harf harf", "kcal": "kilokalori ya da kalori", "1RM": "bir tekrar maksimum ya da harf harf", "saniye": "saniye", "dakika": "dakika"}
MARKS = {"D": "doğru", "G": "garip", "Y": "yanlış"}


def items_of(x: dict) -> list[tuple[str, str]]:
    found = [(m.start(), kind, m[0]) for kind, p in PATTERNS.items() for m in re.finditer(p, x["text"])]
    found += [(x["text"].find(n), "ad", n) for n in x["exercise_names"]]
    return [(kind, text) for _, kind, text in sorted(found)]


def build() -> None:
    rng, texts = random.Random(SEED), read_jsonl(SETS["sentetik"])
    kinds = {k for x in texts for k, _ in items_of(x)}
    while True:
        chosen = rng.sample(texts, N)
        if {k for x in chosen for k, _ in items_of(x)} == kinds:
            break
    if DIR.exists():
        shutil.rmtree(DIR)
    DIR.mkdir(parents=True)
    key, body = {}, []
    for n, x in enumerate(chosen, 1):
        order = rng.sample(SYSTEMS, len(SYSTEMS))
        items, clips = items_of(x), ""
        for k, (s, v) in enumerate(order, 1):
            code = f"{n:02d}{'abc'[k - 1]}"
            shutil.copy(OUT / "ses" / s / (f"{x['id']}.mp3" if s == "A" else f"{v}/{x['id']}.mp3"), DIR / f"{code}.mp3")
            key[code] = {"id": x["id"], "sistem": s, "voice": v, "ifadeler": items}
            rows = "".join(
                f'<div class=i><span><b>{html.escape(t)}</b>{f" <small>{HINT[kind]}</small>" if kind in HINT else ""}</span><span class=m>'
                + "".join(f'<label class={m}><input type=radio name="{code}_{j}" value={m}><i>{w}</i></label>' for m, w in MARKS.items()) + "</span></div>"
                for j, (kind, t) in enumerate(items))
            clips += (f'<div class=c data-c="{code}" data-n="{len(items)}"><div class=h><b>Ses {"ABC"[k - 1]}</b><audio controls preload=none src="{code}.mp3"></audio>'
                      f'<button type=button class=all>Hepsi doğru</button></div>{rows}</div>')
        body.append(f'<section><h2>{n}. metin</h2><p>{html.escape(x["text"])}</p>{clips}</section>')
    (DIR / "ANAHTAR.json").write_text(json.dumps(key, ensure_ascii=False, indent=1), encoding="utf-8")
    (DIR / "dinle.html").write_text("""<!doctype html><html lang=tr><meta charset=utf-8><meta name=viewport content="width=device-width">
<title>Kulak kontrolü</title><style>
body{font:16px/1.5 system-ui;max-width:860px;margin:32px auto 90px;padding:0 20px;background:#faf9f6;color:#1d1d1b}
h1{margin:0 0 8px}h2{margin:0 0 4px;font-size:18px}section{background:#fff;border:1px solid #ddd9d0;border-radius:10px;padding:16px 18px;margin:18px 0}
section>p{margin:0 0 8px;color:#4a4841}.c{border-top:1px solid #ece8df;padding:12px 0 6px}.c.ok{border-left:4px solid #2f7d4f;padding-left:12px}
.h{display:flex;flex-wrap:wrap;gap:8px 14px;align-items:center;margin-bottom:6px}.h audio{flex:1 1 280px;height:36px}
.i{display:flex;flex-wrap:wrap;justify-content:space-between;gap:4px 14px;padding:4px 0}.i small{color:#6b685f}.m{display:flex;gap:6px}
label{cursor:pointer}label input{position:absolute;opacity:0}label i{font-style:normal;font-size:14px;border:1px solid #cfcabf;border-radius:7px;padding:3px 11px;display:block}
input:focus-visible+i{outline:2px solid #1d1d1b;outline-offset:1px}.D input:checked+i{background:#2f7d4f;color:#fff}.G input:checked+i{background:#a86a00;color:#fff}.Y input:checked+i{background:#b3372b;color:#fff}
button{font:inherit;font-size:14px;padding:5px 12px;border:1px solid #cfcabf;border-radius:7px;background:#fff;cursor:pointer}
textarea{width:100%;box-sizing:border-box;height:150px;font:13px/1.5 ui-monospace,monospace;padding:10px}
#bar{position:fixed;left:0;right:0;bottom:0;background:#1d1d1b;color:#fff;text-align:center;padding:9px}</style>
<h1>Doğru okumuş mu?</h1>
<p>Sesi dinle, altındaki ifadeleri işaretle. Aksan önemli değil: salonda duysan anlar mıydın, ona bak.</p>
<ul><li><b>Doğru:</b> rahatça anlaşılıyor.</li><li><b>Garip:</b> anlaşılıyor ama kulağı tırmalıyor.</li><li><b>Yanlış:</b> anlaşılmıyor, başka bir şey diyor ya da hiç okumamış.</li></ul>
<p>Hepsi doğruysa tek düğme yeter. İşaretlerin bu tarayıcıda saklanır, ara verip devam edebilirsin.</p>"""
        + "".join(body) + """<section><h2>Sonuç</h2><textarea id=o readonly></textarea><br><button id=k>Kopyala</button></section><div id=bar></div>
<script>
const KEY='kulak_kontrol_v1',cs=[...document.querySelectorAll('.c')];let st={};try{st=JSON.parse(localStorage.getItem(KEY))||{}}catch(e){}
for(const [n,v] of Object.entries(st)){const r=document.querySelector(`input[name="${n}"][value="${v}"]`);if(r)r.checked=true}
function upd(){st={};let full=0;const out=cs.map(c=>{const n=+c.dataset.n;let s='';for(let j=0;j<n;j++){const r=c.querySelector(`input[name="${c.dataset.c}_${j}"]:checked`);
if(r)st[r.name]=r.value;s+=r?r.value:'-'}const ok=!s.includes('-');c.classList.toggle('ok',ok);full+=ok;return c.dataset.c+':'+s});
document.getElementById('o').value=out.join('\\n');document.getElementById('bar').textContent=full+' / '+cs.length+' ses tamam';try{localStorage.setItem(KEY,JSON.stringify(st))}catch(e){}}
document.addEventListener('change',upd);document.querySelectorAll('.all').forEach(b=>b.onclick=()=>{b.closest('.c').querySelectorAll('input[value=D]').forEach(r=>r.checked=true);upd()});
document.querySelectorAll('audio').forEach(a=>a.onplay=()=>document.querySelectorAll('audio').forEach(b=>b!==a&&b.pause()));
document.getElementById('k').onclick=()=>{const o=document.getElementById('o');o.select();document.execCommand('copy');document.getElementById('k').textContent='Kopyalandı'};upd();
</script></html>""", encoding="utf-8")
    print(f"{N} metin, {len(key)} ses, {sum(len(v['ifadeler']) for v in key.values())} ifade · {DIR / 'dinle.html'}")


def score(path: Path) -> int:
    key = json.loads((DIR / "ANAHTAR.json").read_text(encoding="utf-8"))
    marks = dict(re.findall(r"(\d\d[abc]):([DGY-]+)", path.read_text(encoding="utf-8")))
    bad = [c for c, v in key.items() if len(marks.get(c, "")) != len(v["ifadeler"]) or "-" in marks[c]]
    if bad:
        print(f"❌ Eksik veya bozuk: {', '.join(bad)}")
        return 1
    table, wrong = defaultdict(Counter), []
    for c, v in key.items():
        for (kind, text), m in zip(v["ifadeler"], marks[c]):
            table[f"{v['sistem']} {v['voice']}", "ad" if kind == "ad" else "sayı"][m] += 1
            if m != "D":
                wrong.append({"id": v["id"], "sistem": v["sistem"], "voice": v["voice"], "tur": kind, "ifade": text, "isaret": MARKS[m]})
    result = {}
    for (system, group), t in sorted(table.items()):
        n = sum(t.values())
        result[f"{system}/{group}"] = {"ifade": n, **{MARKS[m]: t[m] for m in MARKS}}
        print(f"{system:<12} {group:<5} {n:>3} ifade · doğru %{t['D'] / n * 100:.0f} · garip {t['G']} · yanlış {t['Y']}")
    (OUT / "kulak.json").write_text(json.dumps({"ozet": result, "sorunlu": wrong}, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    if sys.argv[1:] == ["build"]:
        build()
    elif len(sys.argv) == 3 and sys.argv[1] == "score":
        sys.exit(score(Path(sys.argv[2])))
    else:
        sys.exit(__doc__)
