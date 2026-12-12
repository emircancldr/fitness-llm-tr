"""Faz 4.2 / 4.3 / 5.4: 150 test girdisini bir modele sorar, ham cevapları + süreleri + doğrulamayı kaydeder.

Modeller (aynı açık format, aynı prompt, aynı araçlar, aynı akış):
  base       Gemma 4 E4B (LM Studio, gemma-4-e4b-base-mlx = lmstudio-community 4-bit ağırlıklarının hard link kopyası)
  trained    Gemma 4 E4B + LoRA (LM Studio, gemma-4-e4b-fitness-tr-mlx)
  gpt41mini  gpt-4.1-mini (OpenAI API, .env OPENAI_API_KEY)

Protokol kararları (12 Ara, Emircan onayı; karsilastirma/README.md):
  - Sıcaklık üretimdeki değerler: T1 0,35 · T2 0,5; sabit seed (spec seed'i).
  - JSON zorlaması yok (response_format gönderilmez): "geçerli JSON oranı" ölçütün kendisi. Parser üç modele de
    aynı hoşgörüyle davranır (```json çiti, düşünme blokları temizlenir: llm.extract_json).
  - Gemma'da düşünme kapalı. LM Studio Hub'daki `google/gemma-4-e4b` paketi düşünmeyi zorla açıyor (model.yaml
    enableThinking=true, API'deki chat_template_kwargs yok sayılıyor) ve top_p/top_k ön ayarı getiriyor → ham model
    eğitilmiş model gibi düz klasörden yüklenir (enable_thinking tanımsız → şablon düşünmez). Düşünme metni gelirse kaydedilir.
    Eğitilmiş model istisnası: mlx-lm eğitimde her prompta <|think|> işaretini ekledi (TokenizerWrapper varsayılanı), bu
    yüzden onun chat_template.jinja'sı işareti varsayılan ekler; model düşünme metni yazmadan doğrudan cevaplar.
  - top_p 1,0 açıkça gönderilir (üç modelde aynı); LM Studio'nun diğer örnekleme varsayılanları iki Gemma'da aynı.
  - Token sınırları üretimle aynı: T1 4.500 · T2 1. tur 1.000 · 2. tur 2.000. Sınırda kesilen cevap kayda geçer.
Akış (pilot.run_t2 ile aynı): T2 1. tur tools+auto → araç çağrısı yoksa ve cevap geçerliyse biter, yoksa ToolRunner
(spec seed'i, force_variants: aynı çağrıya her modelde aynı sonuç) → 2. tur araç çağrısı yasak.
  2. tur: OpenAI'de tool_choice none (araçlar promptta kalır, çağrılamaz; üretimdeki gibi). LM Studio none'da araç
  tanımlarını prompttan SİLİYOR (aynı mesaj 4.611 → 3.963 token) → eğitimde hiç görülmeyen prompt biçimi. Yerel modellerde
  araçlar gönderilir + tool_choice auto; 2. turda yine araç çağrısı gelirse cevap geçersiz sayılır (r2_tool_call).
Koşul B (--json, 13 Ara): son cevaba "geçerli bir JSON nesnesi" zorlaması (T1 ve T2 2. tur; araç turunda yok, üretimdeki gibi).
  OpenAI: response_format json_object. LM Studio json_object'i kabul etmiyor → eşdeğeri json_schema {"type": "object"}
  (alan adları ve kurallar zorlanmaz; iki modele aynı destek). Çıktı ayrı dosyada: <model>_json.jsonl. Eğitilmiş modele
  uygulanmaz; tablo 2'de onun zorlamasız (koşul A) sonucu kullanılır.
Streaming: ilk token süresi (TTFT ≈ prefill) ve toplam süre ayrı ölçülür. Yerel modeller sırayla (eşzamanlılık 1).

Promptlar data/final/test.jsonl'den (donmuş) alınır; bağlam test_plan'dan yeniden üretilir ve promptla birebir aynı
olduğu doğrulanır (tekrarlanabilirlik). Her cevap anında diske yazılır; aynı komut kaldığı yerden devam eder.

Kullanım:
  uv run python src/eval_run.py --model trained [--limit 5] [--ids tT2-00001,...]
  uv run python src/eval_run.py --model base --json            # koşul B: JSON zorlaması var
  uv run python src/eval_run.py --model trained --valid 20     # ayar denemesi: 20 T1 + 20 T2, runs/valid_20/
Çıktı (özel klasör, git dışı): ../karsilastirma/runs/<model>.jsonl + <model>_meta.json
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import platform
import random
import subprocess
import sys
import time
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from pilot import build_t2_prompt, prepare, t2_injuries  # noqa: E402
from skeleton import load_catalog  # noqa: E402
from tools_exec import ToolRunner, load_tools  # noqa: E402
from validate import validate_t1, validate_t2_answer, validate_t2_tools  # noqa: E402

OUT_DIR = ROOT.parent / "karsilastirma" / "runs"
TEST = ROOT / "data" / "final" / "test.jsonl"
TEST_PLAN = ROOT / "data" / "test" / "test_plan.jsonl"
VALID_META = ROOT / "data" / "final" / "metadata.jsonl"
CLEAN = ROOT / "data" / "clean" / "filtered.jsonl"
RAW_PLAN = ROOT / "data" / "raw" / "plan.jsonl"
TEMPERATURE = {"T1": 0.35, "T2": 0.5}
MAX_TOKENS = {"T1": 4500, "T2_r1": 1000, "T2_r2": 2000}
MODELS = {
    "base": {"id": "gemma-4-e4b-base-mlx", "provider": "lmstudio"},
    "trained": {"id": "gemma-4-e4b-fitness-tr-mlx", "provider": "lmstudio"},
    "gpt41mini": {"id": "gpt-4.1-mini", "provider": "openai"},
}
JSON_FORMAT = {  # koşul B: "herhangi bir geçerli JSON nesnesi" (iki sağlayıcıda eşdeğer)
    "openai": {"type": "json_object"},
    "lmstudio": {"type": "json_schema", "json_schema": {"name": "json_object", "schema": {"type": "object"}}},
}


def make_client(provider: str):
    from openai import OpenAI
    load_dotenv(ROOT / ".env")
    if provider == "openai":
        key = os.getenv("OPENAI_API_KEY")
        if not key:
            raise SystemExit("OPENAI_API_KEY .env içinde yok (fitness-llm-tr/.env).")
        return OpenAI(api_key=key, timeout=300, max_retries=3)
    return OpenAI(base_url=os.getenv("LMSTUDIO_BASE_URL", "http://localhost:1234/v1"), api_key="lm-studio",
                  timeout=900, max_retries=0)


def api_messages(msgs: list[dict]) -> list[dict]:
    """Araç argümanları API'ye JSON metni olarak gider (veri setinde nesne)."""
    out = []
    for m in msgs:
        m = {k: v for k, v in m.items()}
        if m.get("tool_calls"):
            m["tool_calls"] = [{**tc, "function": {**tc["function"], "arguments": tc["function"]["arguments"]
                                                   if isinstance(tc["function"]["arguments"], str)
                                                   else json.dumps(tc["function"]["arguments"], ensure_ascii=False)}}
                               for tc in m["tool_calls"]]
        out.append(m)
    return out


def call(client, model: dict, messages: list[dict], *, temperature: float, max_tokens: int, seed: int,
         tools: list[dict] | None = None, tool_choice: str | None = None, final: bool = False) -> dict:
    """Streaming çağrı → {content, reasoning, tool_calls, finish_reason, usage, ttft_s, total_s, ok, error}."""
    kw = dict(model=model["id"], messages=api_messages(messages), temperature=temperature, max_tokens=max_tokens,
              seed=seed, top_p=1.0, stream=True, stream_options={"include_usage": True})
    if tools:
        kw.update(tools=tools, tool_choice=tool_choice)
    if final and model.get("json"):
        kw["response_format"] = JSON_FORMAT[model["provider"]]
    content, reasoning, calls, finish, usage, ttft = [], [], {}, None, None, None
    t0 = time.perf_counter()
    try:
        for ch in client.chat.completions.create(**kw):
            if ch.usage:
                usage = ch.usage.model_dump()
            if not ch.choices:
                continue
            c = ch.choices[0]
            d = c.delta
            r = getattr(d, "reasoning_content", None) or getattr(d, "reasoning", None)
            if (d.content or r or d.tool_calls) and ttft is None:
                ttft = time.perf_counter() - t0
            if d.content:
                content.append(d.content)
            if r:
                reasoning.append(r)
            for tc in d.tool_calls or []:
                slot = calls.setdefault(tc.index, {"id": None, "type": "function", "function": {"name": "", "arguments": ""}})
                if tc.id:
                    slot["id"] = tc.id
                if tc.function and tc.function.name:
                    slot["function"]["name"] += tc.function.name
                if tc.function and tc.function.arguments:
                    slot["function"]["arguments"] += tc.function.arguments
            if c.finish_reason:
                finish = c.finish_reason
    except Exception as e:  # noqa: BLE001  (API hatası da sonuçtur: kaydedilir)
        return {"ok": False, "error": f"{type(e).__name__}: {str(e)[:300]}", "total_s": round(time.perf_counter() - t0, 3)}
    tool_calls = [calls[i] for i in sorted(calls)]
    for i, tc in enumerate(tool_calls):
        tc["id"] = tc["id"] or f"call_{i}"
    return {"ok": True, "content": "".join(content) or None, "reasoning": "".join(reasoning) or None,
            "tool_calls": tool_calls, "finish_reason": finish, "usage": usage,
            "ttft_s": round(ttft, 3) if ttft is not None else None, "total_s": round(time.perf_counter() - t0, 3)}


def run_t1(client, model, row, item, catalog) -> dict:
    s = item["spec"]
    r = call(client, model, row["messages"], temperature=TEMPERATURE["T1"], max_tokens=MAX_TOKENS["T1"], seed=s["seed"],
             final=True)
    out = {"calls": [r]}
    if r["ok"]:
        out["validation"] = validate_t1(r["content"], s["profile"], item["task"], catalog, first_cycle=s["cycle"] == "first")
    else:
        out["validation"] = {"ok": False, "errors": [f"api: {r['error']}"], "warnings": [], "metrics": {}}
    return out


def run_t2(client, model, row, item, tools) -> dict:
    s = item["spec"]
    base = row["messages"]
    r1 = call(client, model, base, temperature=TEMPERATURE["T2"], max_tokens=MAX_TOKENS["T2_r1"], seed=s["seed"],
              tools=tools, tool_choice="auto")
    out = {"calls": [r1], "direct_answer": False, "tool_results": [], "tool_log": []}
    if not r1["ok"]:
        out["validation"] = {"ok": False, "errors": [f"api_r1: {r1['error']}"], "warnings": [], "metrics": {}}
        return out
    calls = r1["tool_calls"]
    vt = validate_t2_tools(calls, s["category"], tools)
    active = item["ctx"]["training"].get("active_program")
    allowed = set(item["prompt"]["allowed_exercise_ids"])
    inj = t2_injuries(item)
    if not calls and r1.get("content"):
        va = validate_t2_answer(r1["content"], s["category"], active, allowed, [], injuries=inj)
        if va["ok"]:  # araçsız doğrudan geçerli cevap → 2. tur yok (öğrencinin çıkarımdaki davranışı)
            out["direct_answer"] = True
            out["validation"] = {"ok": vt["ok"], "errors": vt["errors"], "warnings": vt["warnings"] + va["warnings"],
                                 "metrics": {**vt["metrics"], **va["metrics"]}, "tool_validation": vt,
                                 "answer_validation": va}
            return out
    runner = ToolRunner(item["ctx"], random.Random(s["seed"]), force=s.get("force_variants"), tools=tools)
    tool_msgs = runner.run(calls) if calls else []
    convo = list(base)
    if calls:
        convo.append({"role": "assistant", "content": None, "tool_calls": calls})
        convo += [{"role": "tool", "tool_call_id": m["tool_call_id"], "content": m["content"]} for m in tool_msgs]
    r2 = call(client, model, convo, temperature=TEMPERATURE["T2"], max_tokens=MAX_TOKENS["T2_r2"], seed=s["seed"],
              tools=tools, tool_choice="none" if model["provider"] == "openai" else "auto", final=True)
    out["calls"].append(r2)
    out["tool_results"], out["tool_log"] = tool_msgs, runner.log
    if r2["ok"]:
        va = validate_t2_answer(r2["content"], s["category"], active, allowed, [m["content"] for m in tool_msgs],
                                injuries=inj)
        if r2["tool_calls"]:
            va = {**va, "ok": False, "errors": ["r2_tool_call: 2. turda yeniden araç çağrısı"] + va["errors"]}
    else:
        va = {"ok": False, "errors": [f"api_r2: {r2['error']}"], "warnings": [], "metrics": {}}
    out["validation"] = {"ok": vt["ok"] and va["ok"], "errors": vt["errors"] + va["errors"],
                         "warnings": vt["warnings"] + va["warnings"], "metrics": {**vt["metrics"], **va["metrics"]},
                         "tool_validation": vt, "answer_validation": va}
    return out


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(l) for l in path.open(encoding="utf-8") if l.strip()]


def load_valid(n_each: int, catalog) -> tuple[list[dict], dict]:
    """Ayar denemeleri için valid örnekleri (test setine dokunmadan). Promptu bugünkü kodla birebir yeniden üretilemeyenler
    elenir, kalanlardan sabit seed ile görev başına n_each tane seçilir (seçim model çıktısından bağımsız)."""
    ids = {m["id"] for m in read_jsonl(VALID_META) if m["split"] == "valid"}
    plan = {s["id"]: s for s in read_jsonl(RAW_PLAN) if s["id"] in ids}
    rows, skipped = [], {"T1": 0, "T2": 0}
    for r in read_jsonl(CLEAN):
        if r["id"] not in ids:
            continue
        msgs = r["train"]["messages"]
        last_user = max(i for i, m in enumerate(msgs) if m["role"] == "user")
        row = {"id": r["id"], "task": r["task"], "category": r["category"], "seed": r["seed"],
               "messages": msgs[: last_user + 1]}
        item = prepare([plan[r["id"]]], catalog)[0]
        if r["task"] == "T2":
            row["question"] = item["question"] = r["question"]
            build_t2_prompt(item, catalog)
        if item["prompt"]["student_messages"] != row["messages"]:
            skipped[r["task"]] += 1
            continue
        rows.append(row)
    rng, out = random.Random(2026), []
    for t in ("T1", "T2"):
        pool = sorted((r for r in rows if r["task"] == t), key=lambda r: r["id"])
        print(f"valid {t}: {len(pool)} uygun, {skipped[t]} elendi (prompt yeniden üretilemiyor)")
        out += rng.sample(pool, min(n_each, len(pool)))
    return out, plan


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def meta(model_key: str, model: dict, n: int) -> dict:
    def sh(cmd):
        try:
            return subprocess.run(cmd, capture_output=True, text=True, cwd=ROOT, timeout=20).stdout.strip()
        except Exception:  # noqa: BLE001
            return None
    m = {"model_key": model_key, **model, "started_at": dt.datetime.now().isoformat(timespec="seconds"),
         "temperature": TEMPERATURE, "top_p": 1.0, "max_tokens": MAX_TOKENS,
         "r2_tool_choice": "none" if model["provider"] == "openai" else "auto (araç tanımları promptta kalsın diye)", 
         "response_format": JSON_FORMAT[model["provider"]] if model.get("json") else None,
         "enable_thinking": False if model["provider"] == "lmstudio" else None, "concurrency": 1,
         "test_file": str(TEST.relative_to(ROOT)), "test_sha256": sha256(TEST), "test_plan_sha256": sha256(TEST_PLAN),
         "n_planned": n, "git_commit": sh(["git", "rev-parse", "--short", "HEAD"]),
         "git_dirty": bool(sh(["git", "status", "--porcelain", "src", "spec", "prompts"])),
         "machine": platform.platform(), "python": platform.python_version()}
    if model["provider"] == "lmstudio":
        lms = str(Path.home() / ".lmstudio/bin/lms")
        m["lmstudio_version"] = (sh([lms, "version"]) or "").splitlines()[-1:] or None
        m["lmstudio_ps"] = sh([lms, "ps"])
    return m


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", required=True, choices=list(MODELS))
    ap.add_argument("--json", action="store_true", help="koşul B: son cevapta JSON nesnesi zorlaması (base, gpt41mini)")
    ap.add_argument("--limit", type=int, help="ilk N girdi (deneme)")
    ap.add_argument("--ids", help="virgülle ayrılmış test id'leri")
    ap.add_argument("--out-dir", type=Path, default=OUT_DIR)
    ap.add_argument("--valid", type=int, metavar="N", help="test yerine valid setinden görev başına N örnek (ayar denemesi)")
    a = ap.parse_args()
    sys.stdout.reconfigure(line_buffering=True)

    if a.json and a.model == "trained":
        raise SystemExit("--json yalnız base ve gpt41mini için (protokol: eğitilmiş model zorlamasız ölçülür).")
    model = {**MODELS[a.model], "json": a.json}
    run_key = a.model + ("_json" if a.json else "")
    catalog = load_catalog()
    if a.valid:
        rows, plan = load_valid(a.valid, catalog)
        if a.out_dir == OUT_DIR:
            a.out_dir = OUT_DIR / f"valid_{a.valid}"
    else:
        rows, plan = read_jsonl(TEST), {s["id"]: s for s in read_jsonl(TEST_PLAN)}
    # T1 ve T2 dönüşümlü sıra: deneme koşusu (--limit) iki görevi de görsün; tam koşuda sıra önemsiz
    t1, t2 = [r for r in rows if r["task"] == "T1"], [r for r in rows if r["task"] == "T2"]
    rows = [r for pair in zip(t1, t2) for r in pair] + t2[len(t1):] + t1[len(t2):]
    if a.ids:
        want = set(a.ids.split(","))
        rows = [r for r in rows if r["id"] in want]
    if a.limit:
        rows = rows[: a.limit]

    a.out_dir.mkdir(parents=True, exist_ok=True)
    out_path = a.out_dir / f"{run_key}.jsonl"
    done = set()
    if out_path.exists():
        done = {json.loads(l)["id"] for l in out_path.open(encoding="utf-8") if l.strip()}
    todo = [r for r in rows if r["id"] not in done]
    meta_path = a.out_dir / f"{run_key}_meta.json"
    metas = json.loads(meta_path.read_text()) if meta_path.exists() else []
    metas.append({**meta(run_key, model, len(rows)), "split": "valid" if a.valid else "test"})
    meta_path.write_text(json.dumps(metas, indent=2, ensure_ascii=False))
    print(f"{run_key} ({model['id']}) · {len(rows)} girdi · {len(done & {r['id'] for r in rows})} zaten var · "
          f"{len(todo)} çalışacak → {out_path}")

    client = make_client(model["provider"])
    tools = load_tools()
    t_start, n_ok = time.time(), 0
    for i, row in enumerate(todo, 1):
        spec = plan[row["id"]]
        item = prepare([spec], catalog)[0]
        if row["task"] == "T2":
            item["question"] = row["question"]
            build_t2_prompt(item, catalog)
        if item["prompt"]["student_messages"] != row["messages"]:
            raise SystemExit(f"{row['id']}: yeniden üretilen prompt test.jsonl ile aynı değil (kod değişmiş olabilir).")
        t0 = time.time()
        res = run_t1(client, model, row, item, catalog) if row["task"] == "T1" else run_t2(client, model, row, item, tools)
        if i == 1 and not all(c["ok"] for c in res["calls"]):  # anahtar/ayar hatası: kirli kayıt bırakma
            raise SystemExit(f"İlk istek API hatası verdi, kayıt yazılmadı: {res['validation']['errors'][0]}")
        rec = {"id": row["id"], "task": row["task"], "category": row["category"], "model_key": run_key,
               "model": model["id"], "created_at": dt.datetime.now().isoformat(timespec="seconds"),
               "total_s": round(time.time() - t0, 3), **res}
        with out_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        v = res["validation"]
        n_ok += bool(v.get("ok"))
        c = res["calls"][-1]
        tools_used = [t["function"]["name"] for t in res["calls"][0].get("tool_calls") or []] if row["task"] == "T2" else ""
        eta = (time.time() - t_start) / i * (len(todo) - i) / 60
        print(f"[{i:3d}/{len(todo)}] {row['id']} {row['category'][:28]:<28} {'✅' if v.get('ok') else '❌'} "
              f"{rec['total_s']:6.1f} sn · ttft {c.get('ttft_s')} · out {(c.get('usage') or {}).get('completion_tokens')} "
              f"· {c.get('finish_reason')} {tools_used or ''} · kalan ~{eta:.0f} dk"
              + ("" if v.get("ok") else f"\n        ↳ {'; '.join(v.get('errors', []))[:220]}"))
    print(f"Bitti: {n_ok}/{len(todo)} geçerli · {(time.time() - t_start) / 60:.1f} dk")


if __name__ == "__main__":
    main()
