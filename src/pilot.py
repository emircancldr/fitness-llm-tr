"""2.2b EVREN öğretmen pilotu: 10 T1 + 10 T2 girdi × 3 öğretmen → validator geçme oranı, süre, token, kör inceleme.

Akış:
  1. sampler.pilot_set() → 20 örnek spesifikasyonu; context_gen + skeleton + prompt_builder ile girdiler.
  2. T2 soruları TEK modelle üretilir (--question-model, varsayılan glm-5.3) → üç öğretmen aynı soruyu cevaplar.
  3. Her öğretmen × örnek: T1 tek çağrı (json_schema) · T2 iki tur (tools auto → araç sonuçları → tool_choice none + json_schema).
  4. validate.py ile denetim; özet tablo + kör inceleme dosyası (Model A/B/C) + ham kayıtlar.

Yalnız SENTETİK veri gönderilir (gerçek kullanıcı verisi, uygulama promptu yok). Kayıtlar eval/runs/ altında (gitignored).

Kullanım:
    uv run python src/pilot.py --dry-run      # API yok: promptları yazar, token/kota tahmini
    uv run python src/pilot.py --mock         # API yok: sahte öğretmenle uçtan uca test
    uv run python src/pilot.py                # gerçek pilot (EVREN), 3 öğretmen
    uv run python src/pilot.py --teachers glm-5.3 --only T2 --limit 3     # küçük deneme
"""
from __future__ import annotations

import argparse
import asyncio
import datetime as dt
import json
import random
import statistics
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from context_gen import generate_context, performance_for_loads  # noqa: E402
from llm import TEACHERS, Caller, extract_json, make_client, response_format_for  # noqa: E402
from prompt_builder import GROUP_TR, build_q, build_t1, build_t2, num  # noqa: E402
from sampler import CATEGORY_INFO, pilot_set  # noqa: E402
from skeleton import build_task, load_catalog  # noqa: E402
from tools_exec import ToolRunner, load_tools  # noqa: E402
from validate import (base_category, fallback_program, injuries_from_text, validate_t1,  # noqa: E402
                      validate_t2_answer, validate_t2_tools)

PROMPT_VERSIONS = {"T1": "teacher_program_v2.1", "T2": "teacher_chat_a_v2", "Q": "teacher_chat_q_v1"}
TEMPERATURE = {"T1": 0.4, "T2": 0.5, "Q": 0.9}
MAX_TOKENS = {"T1": 12000, "T2_r1": 3000, "T2_r2": 4000, "Q": 2000}
REVIEW_SPECS = ["pilot-T1-01", "pilot-T1-06", "pilot-T2-01", "pilot-T2-04", "pilot-T2-06"]
Q_SCHEMA = {"type": "json_schema", "json_schema": {"name": "user_message", "strict": False, "schema": {
    "type": "object", "additionalProperties": False, "required": ["history", "message"],
    "properties": {"history": {"type": "array", "items": {"type": "object", "additionalProperties": False,
                                                          "required": ["role", "content"],
                                                          "properties": {"role": {"enum": ["user", "assistant"]},
                                                                         "content": {"type": "string"}}}},
                   "message": {"type": "string", "minLength": 1}}}}}


# =====================================================================================================
# Girdiler
# =====================================================================================================
def prepare(specs: list[dict], catalog) -> list[dict]:
    items = []
    for s in specs:
        ctx = generate_context(s["profile"], cycle=s["cycle"], pattern=s["pattern"], quality=s["quality"],
                               has_active_program=s["has_active_program"], seed=s["seed"], catalog=catalog,
                               with_feedback=None)
        item = {"spec": s, "ctx": ctx}
        if s["task"] == "T1":
            task = build_task(s["profile"], catalog, seed=s["seed"], performance=loads_input(ctx, s.get("quality")))
            item["task"] = task
            item["prompt"] = build_t1(s["profile"], ctx, task, catalog)
        items.append(item)
    return items


def loads_input(ctx: dict, quality: str | None) -> dict | None:
    """Önerilen yük girdisi. Veri kalitesi düşükse (poor) yük kodda bir kademe (~%10) düşürülür (prompt v2 Kural 5)."""
    perf = performance_for_loads(ctx)
    if quality == "poor":
        perf = {k: {**v, "top_weight_kg": round(v["top_weight_kg"] * 0.9, 2)} for k, v in perf.items()}
    return perf or None


def t2_injuries(item: dict) -> set[str]:
    """Profil sakatlıkları + kullanıcının mesajında/geçmişinde adı geçen ağrı bölgeleri (kontrendikasyon denetimi)."""
    q = item.get("question") or {}
    user_texts = [q.get("message")] + [h["content"] for h in q.get("history", []) if h.get("role") == "user"]
    return set(item["spec"]["profile"]["injuries"]) | injuries_from_text(*user_texts)


def build_t2_prompt(item: dict, catalog) -> None:
    s = item["spec"]
    q = item["question"]
    item["prompt"] = build_t2(s["profile"], item["ctx"], q["message"], q["history"], catalog=catalog, seed=s["seed"])


def _msg_chars(messages: list[dict]) -> int:
    return sum(len(m.get("content") or "") for m in messages)


# =====================================================================================================
# Sahte öğretmen (--mock): ağ yok, uçtan uca boru hattı testi
# =====================================================================================================
class MockCaller:
    def __init__(self):
        self.last_ratelimit = {}

    async def chat(self, model: str, messages: list[dict], **kw) -> dict:
        await asyncio.sleep(0.01)
        m = kw.get("_mock", {})
        out = {"ok": True, "latency_s": 0.01, "attempts": 1, "finish_reason": "stop", "content": None, "tool_calls": [],
               "reasoning": None, "usage": {"prompt_tokens": _msg_chars(messages) // 3, "completion_tokens": 200,
                                            "reasoning_tokens": 0}}
        kind = m.get("kind")
        if kind == "Q":
            hist = [{"role": "user" if i % 2 == 0 else "assistant", "content": f"önceki mesaj {i}"} for i in range(m["turns"])]
            out["content"] = json.dumps({"history": hist, "message": CATEGORY_INFO[m["cat"]]["example"]}, ensure_ascii=False)
        elif kind == "T1":
            out["content"] = json.dumps(m["program"], ensure_ascii=False)
        elif kind == "T2_r1":
            out["tool_calls"] = [{"id": f"call_{i}", "type": "function", "function": {"name": n, "arguments": json.dumps(a)}}
                                 for i, (n, a) in enumerate(m["calls"])]
        elif kind == "T2_r2":
            out["content"] = json.dumps({"reply": "Kayıtlarına göre son haftalarda düzenli gidiyorsun; eksik kayıt olabilir.",
                                         "intent": "general_reply", "requires_confirmation": False,
                                         "proposed_changes": [], "preview_summary": None}, ensure_ascii=False)
        return out


MOCK_CALLS = {"general_no_tool": [], "training_performance": [("analyze_progress", {"scope": "overview", "days": 30})],
              "body_progress": [("get_body_state", {})], "nutrition": [("get_nutrition_summary", {"days": 7})],
              "low_data_quality": [("get_training_history", {"detail": "summary"})],
              "mixed_multi_tool": [("get_body_state", {}), ("get_training_history", {"detail": "summary"})]}


# =====================================================================================================
# Çağrılar
# =====================================================================================================
async def gen_question(caller, model: str, item: dict, catalog, mock: bool) -> None:
    s = item["spec"]
    cat = base_category(s["category"])
    msgs = build_q(s["profile"], item["ctx"], s, CATEGORY_INFO[cat], catalog)
    q = None
    for attempt in range(2):
        res = await caller.chat(model, msgs, temperature=TEMPERATURE["Q"], max_tokens=MAX_TOKENS["Q"], seed=s["seed"] + attempt,
                                response_format=Q_SCHEMA, _mock={"kind": "Q", "turns": s["history_turns"], "cat": cat})
        obj, _ = extract_json(res.get("content")) if res.get("ok") else (None, None)
        if isinstance(obj, dict) and isinstance(obj.get("message"), str) and obj["message"].strip():
            hist = [h for h in obj.get("history", []) if h.get("role") in ("user", "assistant") and h.get("content")]
            if len(hist) % 2 == 1:
                hist = hist[:-1]
            q = {"message": obj["message"].strip(), "history": hist[: max(0, s["history_turns"])], "source": model,
                 "latency_s": res["latency_s"], "usage": res.get("usage")}
            break
    if q is None:
        q = {"message": CATEGORY_INFO[cat]["example"], "history": [], "source": "fallback_example",
             "error": (res or {}).get("error")}
    item["question"] = q


async def run_t1(caller, teacher: str, item: dict, catalog) -> dict:
    s = item["spec"]
    t0 = time.time()
    res = await caller.chat(teacher, item["prompt"]["teacher_messages"], temperature=TEMPERATURE["T1"],
                            max_tokens=MAX_TOKENS["T1"], seed=s["seed"],
                            response_format=response_format_for("program_schema.json", "program"),
                            _mock={"kind": "T1", "program": _mock_program(item, catalog)})
    v = validate_t1(res.get("content"), s["profile"], item["task"], catalog, first_cycle=s["cycle"] == "first") \
        if res.get("ok") else {"ok": False, "errors": [f"api: {res.get('status')} {res.get('error', '')[:200]}"], "warnings": [], "metrics": {}}
    return {"teacher": teacher, "spec_id": s["id"], "task": "T1", "category": s["category"], "calls": [res],
            "validation": v, "total_s": round(time.time() - t0, 2)}


def _mock_program(item: dict, catalog) -> dict:
    p = fallback_program(item["spec"]["profile"], item["task"], catalog)
    if item["spec"]["cycle"] != "first":
        p["cycle_review"] = "Önceki döngü kayıtlara göre değerlendirildi."
    return p


async def run_t2(caller, teacher: str, item: dict, tools: list[dict]) -> dict:
    s = item["spec"]
    cat = base_category(s["category"])
    t0 = time.time()
    base = item["prompt"]["teacher_messages"]
    r1 = await caller.chat(teacher, base, tools=tools, tool_choice="auto", temperature=TEMPERATURE["T2"],
                           max_tokens=MAX_TOKENS["T2_r1"], seed=s["seed"],
                           _mock={"kind": "T2_r1", "calls": MOCK_CALLS.get(cat, [])})
    out = {"teacher": teacher, "spec_id": s["id"], "task": "T2", "category": s["category"], "calls": [r1],
           "question": item["question"]}
    if not r1.get("ok"):
        out["validation"] = {"ok": False, "errors": [f"api_r1: {r1.get('status')} {r1.get('error', '')[:200]}"],
                             "warnings": [], "metrics": {}}
        out["total_s"] = round(time.time() - t0, 2)
        return out
    calls = r1["tool_calls"]
    vt = validate_t2_tools(calls, s["category"], tools)
    active = item["ctx"]["training"].get("active_program")
    allowed = set(item["prompt"]["allowed_exercise_ids"])
    if not calls and r1.get("content"):
        # Araç çağırmadan doğrudan cevap verdiyse ve geçerliyse 2. tura gerek yok (öğrencinin çıkarımdaki davranışı)
        va = validate_t2_answer(r1["content"], s["category"], active, allowed, [], injuries=t2_injuries(item))
        if va["ok"]:
            out["direct_answer"] = True
            out["tool_results"], out["tool_log"] = [], []
            out["validation"] = {"ok": vt["ok"], "errors": vt["errors"], "warnings": vt["warnings"] + va["warnings"],
                                 "metrics": {**vt["metrics"], **va["metrics"]}, "tool_validation": vt, "answer_validation": va}
            out["total_s"] = round(time.time() - t0, 2)
            return out
    runner = ToolRunner(item["ctx"], random.Random(s["seed"]), force=s.get("force_variants"), tools=tools)
    tool_msgs = runner.run(calls) if calls else []
    convo = list(base)
    if calls:
        convo.append({"role": "assistant", "content": None, "tool_calls": calls})
        convo += [{"role": "tool", "tool_call_id": m["tool_call_id"], "content": m["content"]} for m in tool_msgs]
    r2 = await caller.chat(teacher, convo, tools=tools, tool_choice="none", temperature=TEMPERATURE["T2"],
                           max_tokens=MAX_TOKENS["T2_r2"], seed=s["seed"],
                           response_format=response_format_for("chat_response_schema.json", "chat_response"),
                           _mock={"kind": "T2_r2"})
    if r2.get("ok") and not isinstance(extract_json(r2.get("content"))[0], dict):
        # deepseek çok turlu sohbette bazen şemayı bırakıp tek değer döndürüyor ("72.5"); hatırlatmayla bir kez daha
        # (hatırlatma yalnız öğretmene gider, eğitim satırına girmez)
        r2 = await caller.chat(teacher, convo + [{"role": "system", "content": "Araç sonuçları geldi. Şimdi kullanıcının son "
                                                  "mesajına YALNIZ şemaya uygun tek bir JSON nesnesiyle cevap ver: reply, intent, "
                                                  "requires_confirmation, proposed_changes, preview_summary."}],
                               tools=tools, tool_choice="none", temperature=TEMPERATURE["T2"], max_tokens=MAX_TOKENS["T2_r2"],
                               seed=s["seed"] + 1, response_format={"type": "json_object"}, _mock={"kind": "T2_r2"})
        out["r2_retry"] = True
    out["calls"].append(r2)
    out["tool_results"] = tool_msgs
    out["tool_log"] = runner.log
    if r2.get("ok"):
        va = validate_t2_answer(r2.get("content"), s["category"], item["ctx"]["training"].get("active_program"),
                                set(item["prompt"]["allowed_exercise_ids"]), [m["content"] for m in tool_msgs],
                                injuries=t2_injuries(item))
    else:
        va = {"ok": False, "errors": [f"api_r2: {r2.get('status')} {r2.get('error', '')[:200]}"], "warnings": [], "metrics": {}}
    out["validation"] = {"ok": vt["ok"] and va["ok"], "errors": vt["errors"] + va["errors"],
                         "warnings": vt["warnings"] + va["warnings"],
                         "metrics": {**vt["metrics"], **va["metrics"]}, "tool_validation": vt, "answer_validation": va}
    out["total_s"] = round(time.time() - t0, 2)
    return out


# =====================================================================================================
# Raporlar
# =====================================================================================================
def summarize(results: list[dict], teachers: list[str]) -> str:
    lines = ["| Öğretmen | T1 geçti | T2 geçti | T2 araç seçimi | JSON hatası | ort. süre/örnek (sn) | girdi tok | çıktı tok | düşünme tok |",
             "|---|---|---|---|---|---|---|---|---|"]
    err_lines = []
    for t in teachers:
        rs = [r for r in results if r["teacher"] == t]
        t1 = [r for r in rs if r["task"] == "T1"]
        t2 = [r for r in rs if r["task"] == "T2"]
        tool_ok = sum(1 for r in t2 if r["validation"].get("metrics", {}).get("tool_selection_ok"))
        json_err = sum(1 for r in rs if any(e.startswith(("json_parse", "schema")) for e in r["validation"]["errors"]))
        lat = [r["total_s"] for r in rs]
        usage = Counter()
        for r in rs:
            for c in r["calls"]:
                for k, v in (c.get("usage") or {}).items():
                    usage[k] += v or 0
        lines.append(f"| {t} | {sum(r['validation']['ok'] for r in t1)}/{len(t1)} | {sum(r['validation']['ok'] for r in t2)}/{len(t2)} "
                     f"| {tool_ok}/{len(t2)} | {json_err} | {statistics.mean(lat) if lat else 0:.1f} "
                     f"| {usage['prompt_tokens']:,} | {usage['completion_tokens']:,} | {usage['reasoning_tokens']:,} |")
        codes = Counter(e.split(":")[0] for r in rs for e in r["validation"]["errors"])
        warns = Counter(w.split(":")[0] for r in rs for w in r["validation"]["warnings"])
        err_lines.append(f"- **{t}** hatalar: {dict(codes.most_common(8)) or '-'} · uyarılar: {dict(warns.most_common(6)) or '-'}")
    return "\n".join(lines) + "\n\n" + "\n".join(err_lines)


def render_t1(content: str | None, catalog) -> str:
    obj, err = extract_json(content)
    if not isinstance(obj, dict) or "days" not in obj:
        return f"(çıktı okunamadı: {err})\n\n```\n{(content or '')[:1500]}\n```"
    rows = catalog.set_index("id")
    nm = lambda i: rows.loc[i, "name"] if i in rows.index else f"??{i}"  # noqa: E731
    out = [f"**{obj.get('program_name')}**", ""]
    if obj.get("cycle_review"):
        out.append(f"*Döngü değerlendirmesi:* {obj['cycle_review']}")
    out.append(f"*Gerekçe:* {obj.get('rationale')}")
    for c in obj.get("changes_from_previous") or []:
        out.append(f"- değişiklik: {c}")
    for d in obj.get("days", []):
        exs = ", ".join(f"{nm(e.get('exercise_id'))} {e.get('sets')}x{e.get('reps')}"
                        + (f" @{num(e['weight_kg'])} kg" if e.get("weight_kg") else "") for e in d.get("exercises", []))
        out.append(f"- **{d.get('day_label')}**: {exs}")
    for c in obj.get("cardio_plan", []):
        out.append(f"- kardiyo: {c.get('schedule_label')} · {c.get('cardio_exercise_id')} {c.get('duration_min')} dk "
                   f"{c.get('intensity')} · {c.get('notes')}")
    return "\n".join(out)


def render_t2(r: dict) -> str:
    out = []
    calls = r["calls"][0].get("tool_calls") or []
    out.append("*Araçlar:* " + (", ".join(f"{c['function']['name']}({c['function']['arguments']})" for c in calls) or "yok"))
    final = r["calls"][0] if r.get("direct_answer") else (r["calls"][1] if len(r["calls"]) > 1 else None)
    if final:
        obj, err = extract_json(final.get("content"))
        if isinstance(obj, dict):
            out.append(f"*intent:* {obj.get('intent')} · *onay:* {obj.get('requires_confirmation')}")
            out.append(f"> {obj.get('reply')}")
            for ch in obj.get("proposed_changes") or []:
                out.append(f"- öneri: `{json.dumps(ch, ensure_ascii=False)}`")
            if obj.get("preview_summary"):
                out.append(f"- özet: {obj['preview_summary']}")
        else:
            out.append(f"(cevap okunamadı: {err}) `{(final.get('content') or '')[:600]}`")
    return "\n".join(out)


def write_review(results: list[dict], items: dict[str, dict], teachers: list[str], out_dir: Path, catalog) -> None:
    rng = random.Random(42)
    labels = ["A", "B", "C", "D", "E"][:len(teachers)]
    key, doc = {}, ["# Kör inceleme (pilot 2.2b)", "",
                    "Her örnekte modeller karışık sırada (A/B/C). Eşleşme `review_key.json` içinde; puanlamadan önce açma.",
                    "Puan 1-5: **Türkçe** (doğal, akıcı, hatasız) · **Koçluk** (doğru, kişiye özel, güvenli, somut).", ""]
    score_rows = []
    for sid in REVIEW_SPECS:
        if sid not in items:
            continue
        it = items[sid]
        s = it["spec"]
        order = teachers[:]
        rng.shuffle(order)
        key[sid] = dict(zip(labels, order))
        p = s["profile"]
        doc += [f"## {sid} · {s['task']} · {s['category']}", "",
                f"Profil: {p['gender']}, {p['age']} yaş, {p['level']}, {p['goal']}, {p['days_per_week']} gün × {p['session_minutes']} dk, "
                f"{p['equipment_access']}, sakatlık: {p['injuries'] or 'yok'}, öncelik: {p['priority_areas'] or 'yok'}", ""]
        if s["task"] == "T2":
            q = it["question"]
            for h in q["history"]:
                doc.append(f"- *{h['role']}:* {h['content']}")
            doc += [f"**Kullanıcı:** {q['message']}", ""]
        for lab, t in key[sid].items():
            r = next((x for x in results if x["teacher"] == t and x["spec_id"] == sid), None)
            if not r:
                continue
            body = render_t1(r["calls"][0].get("content"), catalog) if s["task"] == "T1" else render_t2(r)
            doc += [f"### Model {lab}", f"validator: {'✅' if r['validation']['ok'] else '❌ ' + '; '.join(r['validation']['errors'][:3])}",
                    "", body, ""]
            score_rows.append(f"| {sid} | {lab} |  |  |  |")
    doc += ["## Puan tablosu", "", "| Örnek | Model | Türkçe | Koçluk | Not |", "|---|---|---|---|---|", *score_rows]
    (out_dir / "review.md").write_text("\n".join(doc) + "\n", encoding="utf-8")
    (out_dir / "review_key.json").write_text(json.dumps(key, ensure_ascii=False, indent=1), encoding="utf-8")


# =====================================================================================================
# Ana akış
# =====================================================================================================
async def main_async(args) -> None:
    catalog = load_catalog()
    tools = load_tools()
    specs = pilot_set(args.seed)
    if args.only:
        specs = [s for s in specs if s["task"] == args.only]
    if args.limit:
        by_task = defaultdict(list)
        for s in specs:
            by_task[s["task"]].append(s)
        specs = [s for t in by_task.values() for s in t[:args.limit]]
    teachers = args.teachers
    mode = "dry" if args.dry_run else "mock" if args.mock else "real"
    out_dir = ROOT / "eval" / "runs" / f"pilot_{dt.datetime.now():%Y%m%d_%H%M}{'' if mode == 'real' else '_' + mode}"
    out_dir.mkdir(parents=True, exist_ok=True)

    items = prepare(specs, catalog)
    by_id = {it["spec"]["id"]: it for it in items}
    t2_items = [it for it in items if it["spec"]["task"] == "T2"]

    if mode == "dry":
        pdir = out_dir / "prompts"
        pdir.mkdir(exist_ok=True)
        total = 0
        for it in items:
            if it["spec"]["task"] == "T2":
                it["question"] = {"message": CATEGORY_INFO[base_category(it["spec"]["category"])]["example"], "history": []}
                build_t2_prompt(it, catalog)
            msgs = it["prompt"]["teacher_messages"]
            chars = _msg_chars(msgs)
            total += chars
            (pdir / f"{it['spec']['id']}.md").write_text(
                "\n\n".join(f"===== {m['role']}\n{m['content']}" for m in msgs), encoding="utf-8")
            print(f"{it['spec']['id']:12} {it['spec']['category']:28} {chars:6} karakter (~{chars // 3:,} token)")
        calls = len(teachers) * (sum(1 for i in items if i["spec"]["task"] == "T1") + 2 * len(t2_items)) + len(t2_items)
        est = total // 3 * len(teachers) * 1.6 + len(teachers) * len(items) * 1500
        print(f"\nTahmin: {calls} çağrı, ~{est / 1e6:.2f}M token (günlük kota 15M). Promptlar: {pdir.relative_to(ROOT)}")
        return

    caller = MockCaller() if mode == "mock" else Caller(make_client(), concurrency=args.concurrency,
                                                         reasoning_effort=None if args.reasoning == "default" else args.reasoning)
    print(f"Mod: {mode} · öğretmenler: {teachers} · örnek: {len(items)} · çıktı: {out_dir.relative_to(ROOT)}")

    # 1) T2 soruları
    t0 = time.time()
    if t2_items:
        if args.reuse_questions:
            saved = {json.loads(line)["spec_id"]: json.loads(line)["question"]
                     for line in Path(args.reuse_questions).read_text(encoding="utf-8").splitlines() if line.strip()}
            for it in t2_items:
                it["question"] = saved[it["spec"]["id"]]
        else:
            print(f"[1/2] {len(t2_items)} T2 sorusu üretiliyor ({args.question_model})...")
            await asyncio.gather(*(gen_question(caller, args.question_model, it, catalog, mode == "mock") for it in t2_items))
        with open(out_dir / "questions.jsonl", "w", encoding="utf-8") as f:
            for it in t2_items:
                f.write(json.dumps({"spec_id": it["spec"]["id"], "category": it["spec"]["category"],
                                    "question": it["question"]}, ensure_ascii=False) + "\n")
                build_t2_prompt(it, catalog)
                print(f"  {it['spec']['id']} [{it['spec']['category']}] ({it['question']['source']}): {it['question']['message'][:120]}")

    # 2) öğretmenler
    print(f"[2/2] {len(teachers)} öğretmen × {len(items)} örnek çalışıyor...")
    done = 0

    async def job(teacher, it):
        nonlocal done
        r = await (run_t1(caller, teacher, it, catalog) if it["spec"]["task"] == "T1" else run_t2(caller, teacher, it, tools))
        done += 1
        print(f"  [{done:>3}/{len(teachers) * len(items)}] {teacher:20} {r['spec_id']:12} "
              f"{'✅' if r['validation']['ok'] else '❌'} {r['total_s']:6.1f} sn  {'; '.join(r['validation']['errors'][:2])[:110]}")
        return r

    results = await asyncio.gather(*(job(t, it) for t in teachers for it in items))
    with open(out_dir / "results.jsonl", "w", encoding="utf-8") as f:
        for r in results:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    with open(out_dir / "specs.jsonl", "w", encoding="utf-8") as f:
        for it in items:
            f.write(json.dumps({"spec": it["spec"], "ctx_meta": it["ctx"]["meta"],
                                "prompt_versions": PROMPT_VERSIONS}, ensure_ascii=False) + "\n")

    summary = summarize(results, teachers)
    meta = (f"- Tarih: {dt.datetime.now():%Y-%m-%d %H:%M} · mod: {mode} · süre: {time.time() - t0:.0f} sn\n"
            f"- Promptlar: {PROMPT_VERSIONS} · sıcaklık: {TEMPERATURE} · reasoning_effort: {args.reasoning} · seed: {args.seed}\n"
            f"- Soru modeli: {args.question_model}\n"
            f"- Son kota başlıkları: {json.dumps(caller.last_ratelimit, ensure_ascii=False)}\n")
    (out_dir / "summary.md").write_text(f"# Pilot 2.2b özeti\n\n{meta}\n{summary}\n", encoding="utf-8")
    write_review(results, by_id, teachers, out_dir, catalog)
    print("\n" + summary)
    print(f"\nKayıtlar: {out_dir.relative_to(ROOT)}/ (summary.md, review.md, results.jsonl, questions.jsonl)")


def rescore(dirs: list[str], seed: int) -> None:
    """Kayıtlı ham çıktıları güncel validator ile yeniden puanlar (API yok). Sonraki klasör öncekini ezer
    (ör. 429 yüzünden tekrar çalıştırılan öğretmen). Çıktı: eval/runs/pilot_rescored_<zaman>/."""
    catalog, tools = load_catalog(), load_tools()
    items = {it["spec"]["id"]: it for it in prepare(pilot_set(seed), catalog)}
    merged: dict[tuple, dict] = {}
    for d in dirs:
        d = Path(d)
        qpath = d / "questions.jsonl"
        if qpath.exists():
            for line in qpath.read_text(encoding="utf-8").splitlines():
                q = json.loads(line)
                items[q["spec_id"]].setdefault("question", q["question"])
        for line in (d / "results.jsonl").read_text(encoding="utf-8").splitlines():
            r = json.loads(line)
            merged[(r["teacher"], r["spec_id"])] = r
    for it in items.values():
        if it["spec"]["task"] == "T2" and "question" in it:
            build_t2_prompt(it, catalog)
    results = []
    for (teacher, sid), r in merged.items():
        it, s = items[sid], items[sid]["spec"]
        c0 = r["calls"][0]
        if not c0.get("ok"):
            results.append(r)
            continue
        if s["task"] == "T1":
            r["validation"] = validate_t1(c0.get("content"), s["profile"], it["task"], catalog, first_cycle=s["cycle"] == "first")
        else:
            vt = validate_t2_tools(c0.get("tool_calls") or [], s["category"], tools)
            active = it["ctx"]["training"].get("active_program")
            allowed = set(it["prompt"]["allowed_exercise_ids"])
            if r.get("direct_answer"):
                va = validate_t2_answer(c0.get("content"), s["category"], active, allowed, [])
            elif len(r["calls"]) > 1 and r["calls"][1].get("ok"):
                va = validate_t2_answer(r["calls"][1].get("content"), s["category"], active, allowed,
                                        [m["content"] for m in r.get("tool_results", [])])
            else:
                va = {"ok": False, "errors": r["validation"]["errors"], "warnings": [], "metrics": {}}
            r["validation"] = {"ok": vt["ok"] and va["ok"], "errors": vt["errors"] + va["errors"],
                               "warnings": vt["warnings"] + va["warnings"], "metrics": {**vt["metrics"], **va["metrics"]}}
        results.append(r)
    teachers = [t for t in TEACHERS if any(r["teacher"] == t for r in results)]
    out_dir = ROOT / "eval" / "runs" / f"pilot_rescored_{dt.datetime.now():%Y%m%d_%H%M}"
    out_dir.mkdir(parents=True, exist_ok=True)
    with open(out_dir / "results.jsonl", "w", encoding="utf-8") as f:
        for r in results:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    summary = summarize(results, teachers)
    (out_dir / "summary.md").write_text(f"# Pilot 2.2b özeti (yeniden puanlama)\n\nKaynak: {dirs}\n\n{summary}\n", encoding="utf-8")
    write_review(results, items, teachers, out_dir, catalog)
    for r in sorted(results, key=lambda x: (x["spec_id"], x["teacher"])):
        if not r["validation"]["ok"]:
            print(f"  ❌ {r['teacher']:20} {r['spec_id']:12} {'; '.join(r['validation']['errors'])[:160]}")
    print("\n" + summary + f"\n\nKayıtlar: {out_dir.relative_to(ROOT)}/")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--rescore", nargs="+", metavar="DIR", help="kayıtlı çalıştırma(lar)ı yeniden puanla (API yok)")
    parser.add_argument("--teachers", nargs="+", default=TEACHERS)
    parser.add_argument("--question-model", default="glm-5.3")
    parser.add_argument("--only", choices=["T1", "T2"])
    parser.add_argument("--limit", type=int, default=0, help="görev başına en fazla N örnek")
    parser.add_argument("--reasoning", default="low", choices=["low", "medium", "high", "default"],
                        help="deepseek/glm reasoning_effort; 'default' parametre göndermez (gemma'da zaten yok)")
    parser.add_argument("--concurrency", type=int, default=8)
    parser.add_argument("--seed", type=int, default=2026)
    parser.add_argument("--reuse-questions", help="önceki çalıştırmanın questions.jsonl yolu (aynı sorularla tekrar)")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--mock", action="store_true")
    args = parser.parse_args()
    if args.rescore:
        rescore(args.rescore, args.seed)
    else:
        asyncio.run(main_async(args))


if __name__ == "__main__":
    main()
