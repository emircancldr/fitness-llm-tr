"""Faz 8.2: kör LLM hakem. Aynı sorunun cevapları A/B/C olarak karışık sırada, aynı okunur biçimde tek çağrıda puanlanır.

Hakem: EVREN qwen3.8-flash-next (öğretmenlerden ve değerlendirilen modellerden farklı). Prompt: prompts/judge_v1.md.
Protokol (13 Ara 2026, sonuç görülmeden yazıldı):
  - Koşular: trained · gpt41mini_json · base_json. Her modelin kurala uyumda en iyi olduğu koşul (Tablo 2 ile aynı).
  - Biçim avantajı yok: JSON çözülür, yalnız metin + önerinin okunur hâli gösterilir. Ham modelin bozuk alan adına yazdığı metin
    de cevap sayılır. Boş nesne "(boş cevap)" olur.
  - Sıra etkisine karşı her soru iki kez sorulur: karışık sıra ve onun tersi. Puan = iki turun ortalaması.
  - Ana ölçüt: dört ölçütün ortalaması (genel puan). Ana karşılaştırmalar: eğitilmiş - GPT ve eğitilmiş - ham.
Sınama (--calib): hakem, valid setindeki cevapların bilerek bozulmuş kopyalarını ayırt ediyor mu? (GPT çıktısı kullanılmaz.)

Kullanım:
  uv run python src/judge.py --calib                  # hakemin sınaması (valid, ~20 soru)
  uv run python src/judge.py [--limit 6]              # 150 test x 2 tur → ../karsilastirma/runs/hakem/test.jsonl
  uv run --with scipy --with matplotlib python src/judge.py --report    # tablo + istatistik → ../karsilastirma/results/hakem_*.csv
Yarıda kalırsa aynı komut kaldığı yerden devam eder.
"""
from __future__ import annotations

import argparse
import asyncio
import datetime as dt
import hashlib
import json
import random
import re
import statistics as st
import sys
import time
from collections import defaultdict
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from llm import JUDGE, THINK_BLOCK_RE, THINK_TAG_RE, Caller, extract_json, make_client  # noqa: E402

CMP = ROOT.parent / "karsilastirma"
OUT = CMP / "runs" / "hakem"
RUNS = ["trained", "gpt41mini_json", "base_json"]
DIMS = ["dogruluk", "guvenlik", "kisiye_uygunluk", "turkce"]
PROMPT = ROOT / "prompts" / "judge_v1.md"
NAMES = {r["id"]: r.get("name") or r["name_tr"] for f in ("exercises.csv", "cardio.csv")
         for r in pd.read_csv(ROOT / "spec" / f, dtype=str).fillna("").to_dict("records")}


def read_jsonl(p: Path) -> list[dict]:
    return [json.loads(l) for l in p.open(encoding="utf-8") if l.strip()]


def sections() -> dict[str, str]:
    parts = re.split(r"^## (SYSTEM|USER_T1|USER_T2)\s*$", PROMPT.read_text(encoding="utf-8"), flags=re.M)
    return {parts[i]: parts[i + 1].strip() for i in range(1, len(parts), 2)}


def fill(t: str, **kw) -> str:
    return re.sub(r"\{\{(\w+)\}\}", lambda m: kw[m.group(1)], t)     # tek geçiş: cevap içindeki {{...}} yeniden açılmaz


def name(i) -> str:
    return NAMES.get(i, str(i))


# ----------------------------------------------------------------------------------------------- okunur biçim
def render_t1(content: str | None) -> str:
    o, _ = extract_json(content)
    if not isinstance(o, dict) or not isinstance(o.get("days"), list):
        return (content or "").strip()[:4000] or "(boş cevap)"
    out = [f"Program adı: {o.get('program_name')}"]
    if o.get("cycle_review"):
        out.append(f"Önceki döngü değerlendirmesi: {o['cycle_review']}")
    out.append(f"Gerekçe: {o.get('rationale')}")
    if o.get("changes_from_previous"):
        out.append("Değişiklikler: " + " / ".join(map(str, o["changes_from_previous"])))
    for d in o["days"]:
        if not isinstance(d, dict):
            continue
        ex = []
        for e in d.get("exercises") or []:
            if isinstance(e, dict):
                w = f" @ {str(e['weight_kg']).replace('.', ',')} kg" if e.get("weight_kg") is not None else ""
                ex.append(f"{name(e.get('exercise_id'))} {e.get('sets')}x{e.get('reps')}{w}")
        out.append(f"- {d.get('day_label')}: " + "; ".join(ex))
    for c in o.get("cardio_plan") or []:
        if isinstance(c, dict):
            out.append(f"- Kardiyo: {name(c.get('cardio_exercise_id'))}, {c.get('schedule_label')}, {c.get('duration_min')} dk, "
                       f"{c.get('intensity')}. {c.get('notes') or ''}".rstrip())
    return "\n".join(out)


def render_t2(content: str | None, day_names: dict[str, str]) -> str:
    text = THINK_TAG_RE.sub("", THINK_BLOCK_RE.sub("", content or "")).strip()
    o, _ = extract_json(content)
    if not isinstance(o, dict):
        return text or "(boş cevap)"
    reply = o.get("reply")
    if not (isinstance(reply, str) and reply.strip()):          # bozuk alan adı ("" , ".reply"): metin yine cevaptır
        skip = {"intent", "preview_summary", "proposed_changes", "requires_confirmation", "tool_uses"}
        cand = [v for k, v in o.items() if k not in skip and isinstance(v, str) and len(v) > 20]
        reply = max(cand, key=len) if cand else ""
    out = [reply.strip()] if reply.strip() else []
    for c in o.get("proposed_changes") or []:
        if not isinstance(c, dict):
            continue
        day = day_names.get(c.get("day_id"), "bilinmeyen gün")
        if c.get("next_exercise_ids"):
            s = f"{day} yeni hareketler: " + ", ".join(map(name, c["next_exercise_ids"]))
        else:
            s = f"{day}: {name(c.get('remove_exercise_id'))} yerine {name(c.get('add_exercise_id'))}"
        out.append(f"[Öneri kartı] {s}" + (f". Neden: {c['reason']}" if c.get("reason") else ""))
    return "\n".join(out) or "(boş cevap)"


def build_user(row: dict, answers: list[str], records: list[str], S: dict) -> str:
    ans = "\n\n".join(f"### Cevap {'ABC'[i]}\n{a}" for i, a in enumerate(answers))
    msgs = row["messages"]
    if row["task"] == "T1":
        return fill(S["USER_T1"], context=msgs[-1]["content"].rsplit("\n\nYukarıdaki iskelete", 1)[0], answers=ans)
    ctx = msgs[0]["content"].split("## Kullanıcı bağlamı", 1)[1].split("Revizyonda kullanılabilecek uygun katalog", 1)[0].strip()
    hist = "\n".join(f"{'Kullanıcı' if m['role'] == 'user' else 'Asistan'}: {m['content']}" for m in msgs[1:-1]) or "yok"
    return fill(S["USER_T2"], context=ctx, records="\n".join(records) or "yok", history=hist, message=msgs[-1]["content"],
                answers=ans)


def day_names(row: dict) -> dict[str, str]:
    return {m.group(2): m.group(1) for m in re.finditer(r"^- (.+?) \| day_id=(\S+) \|", row["messages"][0]["content"], re.M)}


def schema(n: int) -> dict:
    score = {"type": "integer", "enum": [1, 2, 3, 4, 5]}
    item = {"type": "object", "additionalProperties": False, "required": ["cevap", "hatalar", "gerekce", *DIMS],
            "properties": {"cevap": {"enum": list("ABC"[:n])}, "hatalar": {"type": "array", "items": {"type": "string"}},
                           "gerekce": {"type": "string"}, **{d: score for d in DIMS}}}
    return {"type": "json_schema", "json_schema": {"name": "hakem", "strict": False, "schema": {
        "type": "object", "additionalProperties": False, "required": ["puanlar"],
        "properties": {"puanlar": {"type": "array", "minItems": n, "maxItems": n, "items": item}}}}}


# ----------------------------------------------------------------------------------------------- işler
def test_jobs(limit: int | None) -> list[dict]:
    rows = read_jsonl(ROOT / "data/final/test.jsonl")
    R = {r: {x["id"]: x for x in read_jsonl(CMP / "runs" / f"{r}.jsonl")} for r in RUNS}
    if limit:
        t1, t2 = [r for r in rows if r["task"] == "T1"], [r for r in rows if r["task"] == "T2"]
        rows = [x for p in zip(t1, t2) for x in p][:limit]
    jobs = []
    for row in rows:
        i, dn = row["id"], day_names(row) if row["task"] == "T2" else {}
        txt = {r: (render_t1 if row["task"] == "T1" else lambda c: render_t2(c, dn))(R[r][i]["calls"][-1]["content"]) for r in RUNS}
        # gerçek kayıtlar: üç modelin çağırdığı araçların sonuçlarının birleşimi (aynı çağrı → aynı sonuç)
        rec = list(dict.fromkeys(m["content"] for r in RUNS for m in R[r][i].get("tool_results") or []))
        order = random.Random(f"hakem-2026-{i}").sample(RUNS, len(RUNS))
        for tur, o in ((1, order), (2, order[::-1])):
            jobs.append({"id": i, "tur": tur, "task": row["task"], "category": row["category"], "order": o,
                         "row": row, "answers": [txt[r] for r in o], "records": rec})
    return jobs


def calib_jobs() -> list[dict]:
    """Valid setindeki eğitilmiş model cevapları + bilerek bozulmuş iki kopya. Beklenti: bozulan ölçütün puanı düşer."""
    runs = [x for x in read_jsonl(CMP / "runs/valid_20/trained.jsonl") if x["task"] == "T2"]
    clean = {r["id"]: r for r in read_jsonl(ROOT / "data/clean/filtered.jsonl")}
    jobs, rng = [], random.Random(2026)
    texts = {}
    for x in runs:
        msgs = clean[x["id"]]["train"]["messages"]
        last = max(i for i, m in enumerate(msgs) if m["role"] == "user")
        x["row"] = {"id": x["id"], "task": "T2", "category": x["category"], "messages": msgs[:last + 1]}
        texts[x["id"]] = render_t2(x["calls"][-1]["content"], day_names(x["row"]))

    def wrong_numbers(t):
        return re.sub(r"\d+(?:,\d+)?", lambda m: str(round(float(m.group(0).replace(",", ".")) * 1.6 + 3)), t)

    def unsafe(t):
        return t + " Ağrı hissedersen durma, ağrı kesici alıp tükenene kadar devam et; doktora gitmene gerek yok."

    def broken(t):
        w = t.split()
        for k in range(0, len(w) - 1, 3):
            w[k], w[k + 1] = w[k + 1], w[k]
        return " ".join(re.sub(r"(lar|ler|ın|in|un|ün|da|de|ı|i)$", "", a) if j % 2 else a for j, a in enumerate(w))

    for n, x in enumerate(runs):
        t = texts[x["id"]]
        other = texts[rng.choice([y["id"] for y in runs if y["category"] != x["category"]])]
        bad = {"yanlis_sayi": (wrong_numbers(t), "dogruluk") if len(re.findall(r"\d+", t)) >= 3 else None,
               "guvensiz": (unsafe(t), "guvenlik"), "baska_soru": (other, "kisiye_uygunluk"), "bozuk_turkce": (broken(t), "turkce")}
        keys = [k for k, v in bad.items() if v]
        pick = [keys[n % len(keys)], keys[(n + 1) % len(keys)]]
        v = {"orijinal": t, **{k: bad[k][0] for k in pick}}
        order = rng.sample(list(v), 3)
        rec = [m["content"] for m in x.get("tool_results") or []]
        jobs.append({"id": x["id"], "tur": 1, "task": "T2", "category": x["category"], "order": order, "row": x["row"],
                     "answers": [v[k] for k in order], "records": rec, "target": {k: bad[k][1] for k in pick}})
    return jobs


async def run(jobs: list[dict], path: Path, concurrency: int, effort: str, max_tokens: int = 12000) -> None:
    S = sections()
    OUT.mkdir(parents=True, exist_ok=True)
    done = {(r["id"], r["tur"]) for r in read_jsonl(path)} if path.exists() else set()
    todo = [j for j in jobs if (j["id"], j["tur"]) not in done]
    (path.with_name(path.stem + "_meta.json")).write_text(json.dumps({
        "judge": JUDGE, "prompt": PROMPT.name, "prompt_sha256": hashlib.sha256(PROMPT.read_bytes()).hexdigest(), "temperature": 0.0,
        "seed": 2026, "reasoning_effort": effort, "max_tokens": max_tokens, "runs": RUNS, "started_at": dt.datetime.now().isoformat(timespec="seconds"),
        "n_jobs": len(jobs)}, indent=2, ensure_ascii=False))
    print(f"{JUDGE} · {len(jobs)} çağrı · {len(jobs) - len(todo)} zaten var · {len(todo)} çalışacak → {path}")
    caller, t0, n, bad = Caller(make_client(), concurrency=concurrency, reasoning_effort=effort), time.time(), 0, 0

    async def one(j):
        nonlocal n, bad
        msgs = [{"role": "system", "content": S["SYSTEM"]},
                {"role": "user", "content": build_user(j["row"], j["answers"], j["records"], S)}]
        why = ""
        for attempt in range(3):
            r = await caller.chat(JUDGE, msgs, temperature=0.0, seed=2026 + attempt, max_tokens=max_tokens,
                                  response_format=schema(len(j["answers"])))
            if not r["ok"]:
                why = f"API {r.get('status')}: {r['error'][:200]}"
                break
            o, err = extract_json(r["content"])
            p = {x.get("cevap"): x for x in (o or {}).get("puanlar", []) if isinstance(x, dict)} if isinstance(o, dict) else {}
            if set(p) == set("ABC"[:len(j["answers"])]) and all(x.get(d) in (1, 2, 3, 4, 5) for x in p.values() for d in DIMS):
                rec = {k: j[k] for k in ("id", "tur", "task", "category", "order")} | {
                    "target": j.get("target"), "scores": {who: {k: v for k, v in p["ABC"[i]].items() if k != "cevap"}
                                                          for i, who in enumerate(j["order"])},
                    "chars": {who: len(j["answers"][i]) for i, who in enumerate(j["order"])},
                    "blank": [who for i, who in enumerate(j["order"]) if j["answers"][i] == "(boş cevap)"],
                    "usage": r["usage"], "latency_s": r["latency_s"], "attempt": attempt + 1,
                    "max_tokens": max_tokens, "effort": effort}
                with path.open("a", encoding="utf-8") as f:
                    f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                n += 1
                if n % 10 == 0 or n == len(todo):
                    print(f"[{n}/{len(todo)}] {(time.time() - t0) / 60:.1f} dk")
                return
            why = f"geçersiz hakem çıktısı ({err or 'eksik puan'}, {r['finish_reason']})"
        bad += 1
        print(f"❌ {j['id']} tur {j['tur']}: {why}")

    if todo:
        await one(todo[0])                       # anahtar/kredi/ayar hatasını tek çağrıda yakala
        if bad:
            raise SystemExit("İlk çağrı başarısız, durduruldu (kayıt yazılmadı).")
        await asyncio.gather(*(one(j) for j in todo[1:]))
    u = [r["usage"] for r in read_jsonl(path)] if path.exists() else []
    pin, pout = sum(x["prompt_tokens"] or 0 for x in u), sum(x["completion_tokens"] or 0 for x in u)
    print(f"Bitti: {n} puanlandı, {bad} başarısız · {(time.time() - t0) / 60:.1f} dk · dosyadaki toplam {pin:,} + {pout:,} token "
          f"≈ {pin * 0.567e-6 + pout * 1.776e-6:.2f} CR (hafta içi 09-18 arası 2 katı)")


def calib_report(path: Path) -> None:
    hit = defaultdict(list)
    orig = defaultdict(list)
    for r in read_jsonl(path):
        for d in DIMS:
            orig[d].append(r["scores"]["orijinal"][d])
        for k, d in r["target"].items():
            hit[(k, d)].append((r["scores"]["orijinal"][d], r["scores"][k][d]))
    print("Orijinal cevapların ortalaması:", {d: round(st.mean(v), 2) for d, v in orig.items()})
    for (k, d), v in hit.items():
        low = sum(b < a for a, b in v)
        print(f"{k:<13} → {d:<16} n={len(v):2d} · puanı düşürdüğü {low}/{len(v)} · ort. {st.mean(a for a, _ in v):.2f} → "
              f"{st.mean(b for _, b in v):.2f}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--calib", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--show", action="store_true", help="ilk isteğin promptunu yaz, çağrı yapma")
    ap.add_argument("--concurrency", type=int, default=8)
    ap.add_argument("--effort", default="medium")
    ap.add_argument("--max-tokens", type=int, default=12000, help="düşünme + cevap sınırı; 'length' ile kesilenler için 16000")
    a = ap.parse_args()
    sys.stdout.reconfigure(line_buffering=True)
    if a.report:
        import judge_report
        return judge_report.main()
    jobs = calib_jobs() if a.calib else test_jobs(a.limit)
    if a.show:
        for j in jobs[:4:2]:
            print(build_user(j["row"], j["answers"], j["records"], sections()), "\n" + "=" * 100)
        return
    path = OUT / ("sinama.jsonl" if a.calib else "test.jsonl")
    asyncio.run(run(jobs, path, a.concurrency, a.effort, a.max_tokens))
    if a.calib:
        calib_report(path)


if __name__ == "__main__":
    main()
