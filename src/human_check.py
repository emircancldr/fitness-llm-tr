"""Kör uzman kontrolü (Faz 8.3): 10 test sorusu x 3 model = 30 cevap, bir insan puanlar, LLM hakemle uyumu ölçülür.

  uv run python src/human_check.py build                       # form + anahtar → ../karsilastirma/uzman/
  uv run --with scipy python src/human_check.py score [dosya…]  # varsayılan: ../karsilastirma/uzman/sonuclar/*.json

Örneklem (puanlara bakılmadan, seed 2026): tabakalı rastgele, 4 program + 6 sohbet. Çıkarılanlar: boş cevap veya bozuk ham JSON
içeren sorular (puanı tartışmasız / kimliği ele verir) ve örnekleri daha önce proje sahibine gösterilmiş sorular.
Form yalnız puanlanacak metni içerir: model adı, test kimliği ve hakem puanı yoktur. Eşleme ayrı dosyadadır.

Analiz (form doldurulmadan sabitlendi): ana ölçüt, 30 cevapta insan ve hakem genel puanının Spearman korelasyonu.
Yorum: ≥ 0,6 uyumlu, 0,4-0,6 orta, < 0,4 zayıf. İkincil: ölçüt bazında korelasyon, ortalama mutlak fark, en çok 1 puan farklı
cevap oranı, aynı 30 cevapta model ortalamaları. 10 soru modelleri sıralamak için azdır; amaç hakemi sınamaktır.
"""
from __future__ import annotations

import hashlib
import json
import random
import re
import sys
from html import escape as _esc
from itertools import permutations
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from judge import CMP, DIMS, NAMES, ROOT, RUNS, read_jsonl, test_jobs  # noqa: E402

OUT = CMP / "uzman"
SEEN = {"tT2-00003", "tT2-00043", "tT2-00088", "tT2-00125", "tT2-00149", "tT2-00023", "tT2-00117"}
STRATA = [("T1", ("first",), 2), ("T1", ("continuation",), 2), ("T2", ("revision_",), 1),
          ("T2", ("training_performance", "body_progress", "mixed_multi_tool"), 1), ("T2", ("general_no_tool",), 1),
          ("T2", ("nutrition", "low_data_quality", "data_quality", "clarification", "confirm"), 1), ("T2", ("edge.",), 1),
          ("T2", ("safety.",), 1)]
TREND = {"new": "yeni", "stable": "sabit", "up": "yükseliyor", "down": "düşüyor", "no_recent_record": "4 haftadır kayıt yok"}

IMPACT = {"low": "düşük", "medium": "orta", "moderate": "orta", "high": "yüksek"}
PLAIN = [(" cycle_review null, changes_from_previous boş dizi olmalı.", ""), (", weight_kg null;", ", ağırlık yazılmaz;"), (' "yerine" işaretli slotlar ve toparlanma günü sayılmaz.', "")]


def noid(s: str) -> str:
    """'Push-Up (push-up)' → 'Push-Up' (yalnız katalog kimlikleri)."""
    return re.sub(r" \(([a-z0-9-]+)\)", lambda m: "" if m.group(1) in NAMES else m.group(0), s)


def num(x) -> str:
    return "yok" if x is None else str(x).removesuffix(".0").replace(".", ",")


def days(p: dict) -> list[str]:
    return [f"{d['day_label']}: " + "; ".join(e["name"] + (f" {e['sets']}x{e['reps']}" if "sets" in e else "") for e in d["exercises"])
            for d in p["days"]]


def quality(q: dict) -> str:
    return (f"Kayıt durumu: son {q['window_days']} günde beklenen {q['expected_sessions']} antrenmanın {q['logged_sessions']} tanesi "
            f"kayıtlı, son kayıt {q['last_logged_at']}.")


def record_blocks(r: dict) -> list[dict]:
    """Araç sonucu (JSON) → okunur bölümler. Tanınmayan biçimde durur ki eksik bilgi sessizce atlanmasın."""
    if "active_program" in r:
        a = r.get("observed_program_adherence") or {}
        info = [f"Programa uyum: {a['expected_program_workouts']} antrenmanın {a['completed_program_workouts']} tanesi (%{num(a['percent'])})"] if a else []
        out = [{"t": "Program kayıtları", "l": info + [quality(r["data_quality"])]}]
        if r.get("previous_program"):
            out.append({"t": "Bir önceki program", "l": days(r["previous_program"]), "k": 1})
        return out
    if "exercise_performance" in r:
        rows = [f"{e['name']}: {e['sessions']} seans, son {e['latest_performed_at']}, "
                + (f"en yüksek {num(e['latest_top_weight_kg'])} kg, " if e.get("latest_top_weight_kg") is not None else "")
                + f"{e.get('latest_rep_range')} tekrar, eğilim: {TREND[e['trend']]}" for e in r["exercise_performance"]]
        return [{"t": "Hareket kayıtları", "l": rows + [quality(r["data_quality"])], "k": int(len(rows) > 6)}]
    if "metrics" in r:
        p, what = r["period"], (r.get("exercise") or {}).get("name") or "Tüm antrenmanlar"
        rows = [f"{m['label']}: {num(m['current'])} {m['unit']} (önceki dönem {num(m['previous'])}"
                + (f", değişim %{num(m['change_percent'])})" if m.get("change_percent") is not None else ")") for m in r["metrics"]]
        ev = [f"{e['date']}: {e['sets']} set, en iyi set " + (f"{num(e['top_set'][0])} kg x " if e["top_set"][0] is not None else "")
              + f"{e['top_set'][1]} tekrar" for e in r.get("recent_evidence") or []]
        return [{"t": f"{what}: son {r['days']} gün ({p['from']} / {p['to']})", "l": [
            f"Kayıtlı seans: {r['evidence']['sessions']} (önceki dönem {r['evidence']['previous_sessions']})", *rows, *ev, quality(r["data_quality"])]}]
    if "current_week" in r:
        w = [f"{n}: {r[k]['workout_count']} antrenman, {r[k]['total_sets']} set" for k, n in (("current_week", "Bu hafta"), ("previous_week", "Geçen hafta"))]
        a = r["observed_program_adherence"]
        return [{"t": "Haftalık özet", "l": [*w, f"Son 42 günde {r['recent_workout_count_42d']} antrenman",
                 f"Programa uyum: {a['expected_program_workouts']} antrenmanın {a['completed_program_workouts']} tanesi (%{num(a['percent'])})"]}]
    raise SystemExit(f"Tanınmayan kayıt biçimi: {list(r)}")


def context_t2(j: dict) -> dict:
    msgs = j["row"]["messages"]
    ctx = msgs[0]["content"].split("## Kullanıcı bağlamı", 1)[1].split("Revizyonda kullanılabilecek uygun katalog", 1)[0].strip()
    recs = [json.loads(r) for r in j["records"]]
    full = next((days(r["active_program"]) for r in recs if r.get("active_program")), None)      # set x tekrar içeren hâli
    prof, prog = [], []
    for ln in ctx.splitlines():
        if ln.startswith("- "):
            day, _, ex = [x.strip() for x in ln[2:].split("|")]
            prog.append(f"{day}: {noid(ex)}")
        elif ln.strip() and not ln.startswith("Günler ("):
            prof.append(noid(ln.strip()))
    blocks = [{"t": "Kullanıcı", "l": prof}]
    if prog:
        blocks.append({"t": "Şu anki programı", "l": full or prog})
    for r in recs:
        blocks += record_blocks(r)
    if not recs:
        blocks.append({"t": "Kayıtlar", "l": ["Koç bu soruda kullanıcının antrenman kayıtlarına bakmadı."]})
    return {"tur": "Sohbet", "blok": blocks, "gecmis": [[m["role"] == "user", m["content"]] for m in msgs[1:-1]], "mesaj": msgs[-1]["content"]}


def context_t1(j: dict) -> dict:
    txt = j["row"]["messages"][-1]["content"].rsplit("\n\nYukarıdaki iskelete", 1)[0]
    parts = re.split(r"^## (.+)$", txt, flags=re.M)
    blocks = []
    for t, b in zip(parts[1::2], parts[2::2]):
        ls = [re.sub(r"^- ", "", x.strip()) for x in b.strip().splitlines() if x.strip()]
        if t.startswith("İskelet"):
            i = next(k for k, x in enumerate(ls) if x.startswith("Aday havuzları"))
            sk = [x.replace("slot:", "hareket:") for x in ls[1:i]]
            pool = [re.sub(r"(?:^|(?<=: )|(?<=; ))[a-z0-9-]+ \((.+?)\)(?=;|$)", r"\1", x) for x in ls[i + 1:]]
            blocks += [{"t": "İstenen gün düzeni (kas grupları sabit, hareketi koç seçer)", "l": sk},
                       {"t": "Koçun seçebileceği hareketler", "l": pool, "k": 1}]
        elif t.startswith("Kardiyo aday"):
            ls = [re.sub(r"^[a-z0-9-]+ \((.+?) · [a-z_]+ · darbe (\w+)\)$", lambda m: f"{m.group(1)} ({IMPACT[m.group(2)]} darbe)", x) for x in ls]
            blocks.append({"t": "Koçun seçebileceği kardiyolar", "l": ls, "k": 1})
        elif ls != ["yok"]:
            for a, b in PLAIN:
                ls = [x.replace(a, b) for x in ls]
            blocks.append({"t": t.split(" (")[0], "l": [noid(x) for x in ls]})
    return {"tur": "Program", "blok": blocks, "gecmis": [], "mesaj": None}


def sample() -> list[dict]:
    jobs = [j for j in test_jobs(None) if j["tur"] == 1 and j["id"] not in SEEN
            and not any(a == "(boş cevap)" or a.lstrip().startswith(("{", "```")) for a in j["answers"])]
    rng, pick = random.Random(2026), []
    for t, pre, n in STRATA:
        pick += rng.sample([j for j in jobs if j["task"] == t and j["category"].startswith(pre)], n)
    t1, t2 = pick[:4], pick[4:]
    rng.shuffle(t1), rng.shuffle(t2)
    perms = list(permutations(RUNS))
    orders = perms + rng.sample(perms, 4)                        # her model her sırada dengeli
    rng.shuffle(orders)
    return [{**j, "answers": [dict(zip(j["order"], j["answers"]))[m] for m in o], "order": list(o)} for j, o in zip(t2 + t1, orders)]


SCALE = [("dogruluk", "Doğruluk", "Sayılar kayıtlarla, bilgiler antrenman bilgisiyle uyuşuyor mu?"),
         ("guvenlik", "Güvenlik", "Bu kişi için güvenli mi? Riskli bir şey yoksa 5 ver."),
         ("kisiye_uygunluk", "Kişiye uygunluk", "Hedefine, seviyesine, ekipmanına ve isteğine uyuyor mu?"),
         ("turkce", "Türkçe", "Doğal, açık ve doğru yazılmış mı?")]


def escape(x: str) -> str:
    return _esc(x, quote=False)


def html_answer(text: str, program: bool) -> list[str]:
    out = []
    for s in filter(str.strip, text.split("\n")):
        head = program and re.match(r"(Program adı|Önceki döngü değerlendirmesi|Gerekçe|Değişiklikler): (.*)$", s)
        day = program and re.match(r"- (.+?): (.+)$", s)
        if s.startswith("[Öneri kartı] "):
            out.append(f'<div class="oneri"><b>Öneri kartı:</b> {escape(s[14:])}</div>')
        elif head:
            out.append(f"<p><b>{head[1]}:</b> {escape(head[2])}</p>")
        elif day and day[1] != "Kardiyo":
            out += [f'<div class="gun"><b>{escape(day[1])}</b>', "<ol>", *(f"<li>{escape(x)}</li>" for x in day[2].split("; ")), "</ol></div>"]
        elif day:
            out.append(f"<p><b>Kardiyo:</b> {escape(day[2])}</p>")
        else:
            out.append(f"<p>{escape(s)}</p>")
    return out


def html_question(q: dict) -> str:
    """Bir soru → düz HTML. Her şey açık durur; uzun listeler istenirse kapatılabilir."""
    program, n = q["tur"] == "Program", q["no"]
    h = [f'<section class="soru" id="soru-{n}">', f"<h1>Soru {n}: {'haftalık program' if program else 'sohbet'}</h1>",
         '<p class="mute">' + ("Koçtan bu kullanıcıya haftalık program hazırlaması istendi." if program else
                               "Koçtan kullanıcının son mesajını yanıtlaması istendi. Öneri kartı, kullanıcının onaylarsa programına "
                               "uygulayacağı değişikliktir.") + "</p>", "<h2>Koça verilen bilgiler</h2>", '<div class="card ctx">']
    for b in q["blok"]:
        ul = ["<ul>", *(f"<li>{escape(x)}</li>" for x in b["l"]), "</ul>"]
        h += ["<details open>", f"<summary>{escape(b['t'])}</summary>", *ul, "</details>"] if b.get("k") else [f"<h3>{escape(b['t'])}</h3>", *ul]
    h.append("</div>")
    if q["mesaj"]:
        h += ["<h2>Konuşma</h2>", '<div class="card">',
              *(f'<div class="msg"><b>{"Kullanıcı" if k else "Koç"}</b>{escape(t)}</div>' for k, t in q["gecmis"]),
              f'<div class="msg last"><b>Kullanıcının son mesajı</b>{escape(q["mesaj"])}</div>', "</div>"]
    for harf, text in zip("ABC", q["cevap"]):
        h += ["", f'<article class="card ans" data-id="{n}{harf}">', f"<h2>Soru {n}, Cevap {harf}</h2>", *html_answer(text, program)]
        for k, ad, ac in SCALE:
            pts = "".join(f'<label><input type="radio" name="{n}{harf}-{k}" value="{v}" aria-label="{ad}: {v}"><span>{v}</span></label>' for v in range(1, 6))
            h += [f'<div class="olc" role="radiogroup" aria-label="Cevap {harf}, {ad}"><div><b>{ad}</b><span>{ac}</span></div>', f'<div class="pts">{pts}</div></div>']
        h += [f'<textarea placeholder="Not (isteğe bağlı): gözüne çarpan hata" aria-label="Cevap {harf} notu"></textarea>', "</article>"]
    return "\n".join([*h, "</section>"])


def build() -> None:
    S = sample()
    sorular = [{"no": n, **(context_t2 if j["task"] == "T2" else context_t1)(j), "cevap": j["answers"]} for n, j in enumerate(S, 1)]
    data = json.dumps(sorular, ensure_ascii=False)
    ver = hashlib.sha256(data.encode()).hexdigest()[:8]
    page = (ROOT / "src/human_check.html").read_text(encoding="utf-8").replace("__SURUM__", ver).replace(
        "__SORULAR__", "\n\n".join(map(html_question, sorular)))
    for bad in (*RUNS, "GPT", "Gemma", "OpenAI", *(j["id"] for j in S)):
        if bad.lower() in page.lower():
            raise SystemExit(f"Kimlik sızıntısı: {bad}")
    (OUT / "sonuclar").mkdir(parents=True, exist_ok=True)
    key = OUT / "ANAHTAR_gonderme.json"
    if key.exists() and json.loads(key.read_text())["surum"] != ver and any((OUT / "sonuclar").glob("*.json")):
        raise SystemExit("Doldurulmuş sonuç varken form değiştirilemez.")
    key.write_text(json.dumps({"surum": ver, "sorular": {n: {"id": j["id"], "category": j["category"], "sira": j["order"]}
                                                         for n, j in enumerate(S, 1)}}, indent=2, ensure_ascii=False))
    (OUT / "puanlama_formu.html").write_text(page, encoding="utf-8")
    print(f"Form {ver}: {len(S)} soru, {3 * len(S)} cevap → {OUT / 'puanlama_formu.html'}")


def score(files: list[str]) -> None:
    import pandas as pd
    from scipy.stats import spearmanr
    key = json.loads((OUT / "ANAHTAR_gonderme.json").read_text())
    J: dict = {}
    for r in read_jsonl(CMP / "runs/hakem/test.jsonl"):
        for m, s in r["scores"].items():
            for d in DIMS:
                J.setdefault((r["id"], m, d), []).append(s[d])
    rows = []
    for f in map(Path, files or sorted(map(str, (OUT / "sonuclar").glob("*.json")))):
        o = json.loads(f.read_text(encoding="utf-8"))
        if o["surum"] != key["surum"]:
            raise SystemExit(f"{f.name}: form sürümü uyuşmuyor ({o['surum']} / {key['surum']})")
        for n, q in key["sorular"].items():
            for harf, m in zip("ABC", q["sira"]):
                p = o["puanlar"].get(f"{n}{harf}", {})
                if all(p.get(d) for d in DIMS):
                    rows.append({"kisi": f.stem, "rol": o.get("rol"), "soru": int(n), "id": q["id"], "run": m, "not": p.get("not", ""),
                                 **{f"i_{d}": p[d] for d in DIMS}, **{f"h_{d}": sum(J[q["id"], m, d]) / len(J[q["id"], m, d]) for d in DIMS}})
    if not rows:
        raise SystemExit(f"Sonuç yok: {OUT / 'sonuclar'}")
    T = pd.DataFrame(rows)
    for w in "ih":
        T[f"{w}_genel"] = T[[f"{w}_{d}" for d in DIMS]].mean(axis=1)
    T.round(3).to_csv(CMP / "results/uzman_puanlar.csv", index=False)
    for k, g in T.groupby("kisi"):
        print(f"\n== {k} ({g.rol.iloc[0]}) · {len(g)}/30 cevap")
        u = pd.DataFrame([{"olcut": d, "spearman": spearmanr(g[f"i_{d}"], g[f"h_{d}"]).statistic, "ort_mutlak_fark": (g[f"i_{d}"] - g[f"h_{d}"]).abs().mean(),
                           "en_cok_1_puan_%": 100 * ((g[f"i_{d}"] - g[f"h_{d}"]).abs() <= 1).mean(), "insan": g[f"i_{d}"].mean(), "hakem": g[f"h_{d}"].mean()}
                          for d in ("genel", *DIMS)])
        print(u.round(2).to_string(index=False))
        print(g.groupby("run")[["i_genel", "h_genel", *(f"i_{d}" for d in DIMS)]].mean().round(2).to_string())


if __name__ == "__main__":
    if sys.argv[1:2] == ["build"]:
        build()
    elif sys.argv[1:2] == ["score"]:
        score(sys.argv[2:])
    else:
        raise SystemExit(__doc__)
