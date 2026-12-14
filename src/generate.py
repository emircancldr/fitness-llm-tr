"""3.3-3.4 Tam üretim (EVREN): plan → sorular (toplu) → öğretmen cevapları → validator → data/raw/*.jsonl

Karar (30 Kas, pilot 2.2b + kör inceleme): T1 ana öğretmen deepseek-v4.1-flash, hacim desteği gemma-4-31b (yalnız T1,
validator'dan geçenler kalır); T2 + uç durum + güvenlik cevapları deepseek; T2 kullanıcı mesajları glm-5.3 (toplu).

Özellikler:
- Plan: category_matrix.yaml oranları + pairwise kapsama (k=3, açgözlü seçim). Plan karışık sıralı → üretim hangi
  noktada durursa dursun dağılım dengeli kalır. Test seti (60 T1 + 70 T2 + 20 uç) ayrı profillerle, ayrı dosyada.
- Kaldığı yerden devam: data/raw/samples.jsonl ve questions.jsonl okunur, bitmiş işler atlanır (Ctrl+C güvenli).
- Model başına uyarlanabilir eşzamanlılık: 429 gelince düşer, başarı serisinde yükselir (EVREN yoğunlukta ~2/model).
- Validator'dan geçemeyen örnek bir kez farklı seed'le yeniden üretilir; ret oranı öğretmen bazında loglanır.
- Son tarih: --deadline sonrasında yeni iş başlatılmaz (ör. --deadline 2026-11-30T23:45:00; verilmezse sınır yok).

Yalnız SENTETİK veri gönderilir. Çıktılar data/raw/ (gitignored).

Kullanım:
    uv run python src/generate.py --plan-only                 # planı yaz + kapsama raporu (API yok)
    uv run python src/generate.py --mock --limit 12           # sahte öğretmenle uçtan uca test (API yok)
    caffeinate -i uv run python src/generate.py --limit 20    # küçük gerçek deneme
    caffeinate -i uv run python src/generate.py               # tam üretim (devam ettirilebilir)
"""
from __future__ import annotations

import argparse
import asyncio
import datetime as dt
import functools
import itertools
import json
import random
import re
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import sampler  # noqa: E402
import skeleton  # noqa: E402

_cached_catalog = functools.lru_cache(maxsize=1)(skeleton.load_catalog)
sampler.load_catalog = _cached_catalog          # sample_profile her çağrıda CSV okumasın

from llm import Caller, extract_json, make_client  # noqa: E402
from pilot import (MAX_TOKENS, PROMPT_VERSIONS, Q_SCHEMA, TEMPERATURE, MockCaller, build_t2_prompt,  # noqa: E402
                   prepare, run_t1, run_t2)
from prompt_builder import build_q  # noqa: E402
from sampler import CATEGORY_INFO, EDGES, MATRIX, sample_profile, sample_t2_settings  # noqa: E402
from tools_exec import load_tools  # noqa: E402
from validate import base_category  # noqa: E402

RAW = ROOT / "data" / "raw"
TEST = ROOT / "data" / "test"
PLAN_FILE = RAW / "plan.jsonl"
TEST_PLAN_FILE = TEST / "test_plan.jsonl"
SAMPLES_FILE = RAW / "samples.jsonl"
QUESTIONS_FILE = RAW / "questions.jsonl"
TEST_QUESTIONS_FILE = TEST / "questions.jsonl"
PROGRESS_FILE = RAW / "progress.md"

T1_TEACHERS = ["deepseek-v4.1-flash", "gemma-4-31b"]
CHAT_TEACHER = "deepseek-v4.1-flash"
Q_MODEL = "glm-5.3"
Q_FALLBACK = "deepseek-v4.1-flash"
Q_BATCH = 6
LIMITS = {"deepseek-v4.1-flash": (2, 1, 8), "gemma-4-31b": (2, 1, 6), "glm-5.3": (2, 1, 6)}   # başlangıç, min, max
COVER_VARS = ["gender", "age_group", "level", "goal", "days_per_week", "session_minutes", "equipment_access",
              "injury_key", "priority_key"]
REVISION_LIKE = {"revision_swap", "revision_replace_day", "apply_request", "equipment_or_dislike_conflict",
                 "day_count_change", "confirm_after_proposal"}


def now_iso() -> str:
    return dt.datetime.now().isoformat(timespec="seconds")


def append_jsonl(path: Path, obj: dict) -> None:
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(obj, ensure_ascii=False) + "\n")


def read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                pass   # yarım kalmış son satır (Ctrl+C)
    return out


# =====================================================================================================
# Plan: kategori listesi + pairwise kapsama
# =====================================================================================================
def cover_values(p: dict) -> dict:
    return {"gender": p["gender"], "age_group": p["age_group"], "level": p["level"], "goal": p["goal"],
            "days_per_week": p["days_per_week"], "session_minutes": p["session_minutes"],
            "equipment_access": p["equipment_access"],
            "injury_key": "none" if not p["injuries"] else "multi" if len(p["injuries"]) > 1 else p["injuries"][0],
            "priority_key": p["priority_areas"][0] if p["priority_areas"] else "none"}


class PairCover:
    def __init__(self, k: int):
        self.k = k
        self.counts: Counter = Counter()
        v = MATRIX["coverage"]["variables"]
        vals = {"gender": list(v["gender"]), "age_group": list(v["age_group"]), "level": list(v["level"]),
                "goal": list(v["goal"]), "days_per_week": [int(x) for x in v["days_per_week"]],
                "session_minutes": [int(x) for x in v["session_minutes"]], "equipment_access": list(v["equipment_access"]),
                "injury_key": list(v["injuries"]), "priority_key": list(v["priority_areas"])}
        self.all_pairs = [((a, x), (b, y)) for a, b in itertools.combinations(COVER_VARS, 2)
                          for x in vals[a] for y in vals[b]]

    def pairs(self, p: dict):
        cv = cover_values(p)
        return [((a, cv[a]), (b, cv[b])) for a, b in itertools.combinations(COVER_VARS, 2)]

    def gain(self, p: dict) -> int:
        return sum(1 for pr in self.pairs(p) if self.counts[pr] < self.k)

    def add(self, p: dict) -> None:
        self.counts.update(self.pairs(p))

    def report(self) -> str:
        miss = [pr for pr in self.all_pairs if self.counts[pr] < self.k]
        return f"{len(self.all_pairs) - len(miss)}/{len(self.all_pairs)} çift k={self.k} karşılandı; eksik örnek: {miss[:5]}"


def category_list(rng: random.Random, n_t1: int, n_t2: int, n_edge: int) -> list[tuple[str, str]]:
    """[(task, category)] oranlara göre (en büyük kalan yöntemi)."""
    def alloc(shares: dict[str, float], n: int) -> list[str]:
        tot = sum(shares.values())
        raw = {k: n * s / tot for k, s in shares.items()}
        cnt = {k: int(v) for k, v in raw.items()}
        for k in sorted(raw, key=lambda k: raw[k] - cnt[k], reverse=True)[: n - sum(cnt.values())]:
            cnt[k] += 1
        return [k for k, c in cnt.items() for _ in range(c)]

    out = [("T1", "program")] * n_t1
    out += [("T2", c) for c in alloc({k: v["share"] for k, v in MATRIX["T2"]["subcategories"].items()}, n_t2)]
    n_gate = round(n_edge * EDGES["share_of_edge"]["gate_passing"])
    out += [("T2", f"edge.{c}") for c in alloc({k: v["share"] for k, v in EDGES["gate_passing"].items()}, n_gate)]
    out += [("T2", f"safety.{c}") for c in alloc({k: v["share"] for k, v in EDGES["safety"].items()}, n_edge - n_gate)]
    rng.shuffle(out)
    return out


def make_spec(rng: random.Random, cover: PairCover, idx: int, task: str, category: str, prefix: str, seed: int,
              candidates: int = 12) -> dict:
    cands = [sample_profile(rng, f"{prefix}{idx:05d}") for _ in range(candidates)]
    prof = max(cands, key=cover.gain)
    cover.add(prof)
    if task == "T1":
        t1 = MATRIX["T1"]
        cycle = sampler._pick(rng, t1["cycle"])
        pattern = sampler._pick(rng, t1["continuation_history"]) if cycle == "continuation" else None
        quality = sampler._pick(rng, t1["data_quality"]) if cycle == "continuation" else None
        cat = f"{cycle}" + (f"_{pattern}_{quality}" if pattern else "")
        prof["category_tags"] = ["T1", cat]
        return {"id": f"{prefix}T1-{idx:05d}", "task": "T1", "category": cat, "profile": prof, "cycle": cycle,
                "pattern": pattern, "quality": quality, "has_active_program": True, "history_turns": 0,
                "force_variants": {}, "seed": seed + idx}
    base = base_category(category)
    st = sample_t2_settings(rng, base)
    if base in REVISION_LIKE:
        st["has_active_program"] = True
    force = {"program": "normal"} if st["has_active_program"] and base in REVISION_LIKE else {}
    if category.startswith(("edge.", "safety.")) and base != "low_data_quality":
        force.update({"training": "normal", "body": "normal", "nutrition": "normal"})
    hist = st["history_turns"]
    if base == "confirm_after_proposal":
        hist = max(2, hist)
    prof["category_tags"] = ["T2", category]
    pattern = sampler._pick(rng, MATRIX["T1"]["continuation_history"])
    return {"id": f"{prefix}T2-{idx:05d}", "task": "T2", "category": category, "profile": prof, "cycle": "continuation",
            "pattern": pattern, "quality": st["quality"], "has_active_program": st["has_active_program"],
            "history_turns": hist, "force_variants": force, "seed": seed + idx}


def build_plans(seed: int, raw_total: int) -> tuple[list[dict], list[dict], str]:
    tasks = MATRIX["tasks"]
    n_t1, n_t2 = round(raw_total * tasks["T1_program"]), round(raw_total * tasks["T2_chat"])
    n_edge = raw_total - n_t1 - n_t2
    k = MATRIX["coverage"]["pairwise_min_k"]

    rng = random.Random(seed)
    cover = PairCover(k)
    train = [make_spec(rng, cover, i, t, c, "g", seed * 10) for i, (t, c) in enumerate(category_list(rng, n_t1, n_t2, n_edge))]
    report = "Eğitim planı: " + cover.report()

    te = MATRIX["targets"]["test"]
    trng = random.Random(seed + 99991)
    tcover = PairCover(1)
    test = [make_spec(trng, tcover, i, t, c, "t", seed * 10 + 5_000_000)
            for i, (t, c) in enumerate(category_list(trng, te["T1"], te["T2"], te["edge"]))]
    report += "\nTest planı: " + tcover.report()
    return train, test, report


def load_or_build_plans(seed: int, raw_total: int) -> tuple[list[dict], list[dict]]:
    RAW.mkdir(parents=True, exist_ok=True)
    TEST.mkdir(parents=True, exist_ok=True)
    if PLAN_FILE.exists() and TEST_PLAN_FILE.exists():
        return read_jsonl(PLAN_FILE), read_jsonl(TEST_PLAN_FILE)
    t0 = time.time()
    train, test, report = build_plans(seed, raw_total)
    for path, specs in ((PLAN_FILE, train), (TEST_PLAN_FILE, test)):
        with open(path, "w", encoding="utf-8") as f:
            for s in specs:
                f.write(json.dumps(s, ensure_ascii=False) + "\n")
    (RAW / "plan_report.md").write_text(report + "\n", encoding="utf-8")
    print(f"Plan yazıldı ({time.time() - t0:.0f} sn): {len(train)} eğitim + {len(test)} test spesifikasyonu\n{report}")
    return train, test


# =====================================================================================================
# Uyarlanabilir eşzamanlılık
# =====================================================================================================
class AdaptiveCaller(Caller):
    """Caller + model başına uyarlanabilir sınır. 429 → sınır -1 ve bekleme; 6 başarı → sınır +1."""

    def __init__(self, client, reasoning_effort: str | None = "low"):
        super().__init__(client, concurrency=1000, retries=0, reasoning_effort=reasoning_effort)
        self.limit = {m: v[0] for m, v in LIMITS.items()}
        self.active: Counter = Counter()
        self.streak: Counter = Counter()
        self.n429: Counter = Counter()
        self.cond = asyncio.Condition()
        self.max_busy_attempts = 40

    async def _acquire(self, model: str) -> None:
        async with self.cond:
            await self.cond.wait_for(lambda: self.active[model] < self.limit.get(model, 2))
            self.active[model] += 1

    async def _release(self, model: str, status: str) -> None:
        async with self.cond:
            self.active[model] -= 1
            lo, hi = LIMITS.get(model, (2, 1, 4))[1:]
            if status == "429":
                self.n429[model] += 1
                self.streak[model] = 0
                self.limit[model] = max(lo, self.limit.get(model, 2) - 1)
            elif status == "ok":
                self.streak[model] += 1
                if self.streak[model] >= 6 and self.limit.get(model, 2) < hi:
                    self.limit[model] += 1
                    self.streak[model] = 0
            self.cond.notify_all()

    async def chat(self, model: str, messages: list[dict], **kw) -> dict:
        from openai import APIConnectionError, APIStatusError, APITimeoutError
        params = {"model": model, "messages": messages, **{k: v for k, v in kw.items() if not k.startswith("_")}}
        if self.reasoning_effort and model in {"deepseek-v4.1-flash", "glm-5.3"} and "reasoning_effort" not in params:
            params["reasoning_effort"] = self.reasoning_effort
        attempt, other_errors = 0, 0
        while True:
            attempt += 1
            await self._acquire(model)
            t0 = time.time()
            status = "err"
            try:
                raw = await self.client.chat.completions.with_raw_response.create(**params)
                resp = raw.parse()
                status = "ok"
                self.last_ratelimit = {k: v for k, v in raw.headers.items() if k.lower().startswith("x-ratelimit")}
                return self._pack(resp, time.time() - t0, attempt)
            except APIStatusError as e:
                if e.status_code in (429, 503):     # 503 "model şu anda dolu" = meşgul, 429 gibi bekle (6 Ara)
                    status = "429"
                elif e.status_code not in (500, 502, 503, 504) or other_errors >= 4:
                    return {"ok": False, "status": e.status_code, "error": str(e)[:600],
                            "latency_s": round(time.time() - t0, 2), "attempts": attempt}
                else:
                    other_errors += 1
            except (APIConnectionError, APITimeoutError) as e:
                other_errors += 1
                if other_errors > 4:
                    return {"ok": False, "status": None, "error": f"{type(e).__name__}: {e}"[:600],
                            "latency_s": round(time.time() - t0, 2), "attempts": attempt}
            finally:
                await self._release(model, status)
            if attempt > kw.get("_max_busy", self.max_busy_attempts):
                return {"ok": False, "status": 429, "error": f"meşgul (429/503): {attempt} deneme", "latency_s": 0,
                        "attempts": attempt}
            await asyncio.sleep(min(60, 4 * 2 ** min(other_errors, 4)) if status != "429" else random.uniform(8, 25))


class MockAdaptive(MockCaller):
    limit: dict = {}
    n429: Counter = Counter()


# =====================================================================================================
# Sorular (toplu)
# =====================================================================================================
BATCH_SCHEMA = {"type": "json_schema", "json_schema": {"name": "user_messages", "strict": False, "schema": {
    "type": "object", "additionalProperties": False, "required": ["items"],
    "properties": {"items": {"type": "array", "items": {
        "type": "object", "additionalProperties": False, "required": ["id", "history", "message"],
        "properties": {"id": {"type": "string"},
                       "history": Q_SCHEMA["json_schema"]["schema"]["properties"]["history"],
                       "message": {"type": "string", "minLength": 1}}}}}}}}


def batch_q_messages(items: list[dict], catalog) -> list[dict]:
    blocks, system = [], None
    for it in items:
        s = it["spec"]
        msgs = build_q(s["profile"], it["ctx"], s, CATEGORY_INFO[base_category(s["category"])], catalog)
        system = msgs[0]["content"]
        body = msgs[1]["content"].replace("JSON'u üret.", "").strip()
        blocks.append(f"=== id: {s['id']} ===\n{body}")
    system += ("\n\nBu istekte BİRDEN FAZLA farklı kişi var. Her kişi için kurallara uygun, birbirinden bağımsız ve "
               "birbirine benzemeyen bir mesaj üret. Çıktı: YALNIZ {\"items\": [{\"id\": \"...\", \"history\": [...], "
               "\"message\": \"...\"}]} biçiminde tek bir JSON nesnesi; her id için tam bir öğe, verilen id değerlerini aynen kullan.")
    return [{"role": "system", "content": system},
            {"role": "user", "content": "\n\n".join(blocks) + f"\n\nToplam {len(items)} kişi. JSON'u üret."}]


async def gen_questions_batch(caller, items: list[dict], catalog, mock: bool) -> dict[str, dict]:
    if mock:
        out = {}
        for it in items:
            s = it["spec"]
            hist = [{"role": "user" if i % 2 == 0 else "assistant", "content": f"önceki mesaj {i}"} for i in range(s["history_turns"])]
            out[s["id"]] = {"message": CATEGORY_INFO[base_category(s["category"])]["example"], "history": hist,
                            "source": "mock", "latency_s": 0}
        return out
    msgs = batch_q_messages(items, catalog)
    kw = dict(temperature=TEMPERATURE["Q"], max_tokens=min(16000, 1200 * len(items) + 1500),
              seed=items[0]["spec"]["seed"], response_format=BATCH_SCHEMA)
    model = Q_MODEL
    res = await caller.chat(model, msgs, _max_busy=4, **kw)   # glm ~1 dk meşgulse yedeğe geç
    if not res.get("ok"):          # glm meşgul / hata → yedek soru modeli (kaynak metadata'ya yazılır)
        print(f"  ! {Q_MODEL} soru partisi başarısız ({res.get('status')}), yedek: {Q_FALLBACK}")
        model = Q_FALLBACK
        res = await caller.chat(model, msgs, **kw)
    obj, _ = extract_json(res.get("content")) if res.get("ok") else (None, None)
    out = {}
    by_id = {it["spec"]["id"]: it for it in items}
    for o in (obj or {}).get("items", []) if isinstance(obj, dict) else []:
        it = by_id.get(o.get("id"))
        msg = o.get("message") if isinstance(o.get("message"), str) else ""
        if not it or len(msg.strip()) < 8 or re.search(r"placeholder|lorem|örnek mesaj|\{\{", msg, re.I):
            continue
        want = it["spec"]["history_turns"]
        hist = [h for h in o.get("history", []) if h.get("role") in ("user", "assistant") and h.get("content")]
        if len(hist) % 2 == 1:
            hist = hist[:-1]
        hist = hist[:want]
        if hist and hist[0]["role"] != "user":
            hist = []
        out[it["spec"]["id"]] = {"message": o["message"].strip(), "history": hist, "source": model,
                                 "latency_s": res.get("latency_s"), "usage": res.get("usage")}
    if not res.get("ok"):
        print(f"  ! soru partisi API hatası: {res.get('status')} {str(res.get('error'))[:120]}")
    return out


# =====================================================================================================
# Eğitim satırı
# =====================================================================================================
def _args_obj(a):
    try:
        return json.loads(a) if isinstance(a, str) else a
    except json.JSONDecodeError:
        return {}


def train_record(item: dict, r: dict) -> dict:
    """Öğrenci formatı: {"messages": [...], "tools"?: [...]}. Öğretmen notları ve düşünme metni girmez."""
    msgs = [dict(m) for m in item["prompt"]["student_messages"]]
    if r["task"] == "T1":
        obj, _ = extract_json(r["calls"][0]["content"])
        msgs.append({"role": "assistant", "content": json.dumps(obj, ensure_ascii=False)})
        return {"messages": msgs}
    if r.get("direct_answer"):
        obj, _ = extract_json(r["calls"][0]["content"])
        msgs.append({"role": "assistant", "content": json.dumps(obj, ensure_ascii=False)})
        return {"messages": msgs, "tools": item["tools"]}
    calls = r["calls"][0].get("tool_calls") or []
    if calls:
        msgs.append({"role": "assistant", "content": None, "tool_calls": [
            {"id": c["id"], "type": "function", "function": {"name": c["function"]["name"],
                                                             "arguments": _args_obj(c["function"]["arguments"])}}
            for c in calls]})
        msgs += [{"role": "tool", "tool_call_id": m["tool_call_id"], "name": m.get("name"), "content": m["content"]}
                 for m in r.get("tool_results", [])]
    obj, _ = extract_json(r["calls"][-1]["content"])
    msgs.append({"role": "assistant", "content": json.dumps(obj, ensure_ascii=False)})
    return {"messages": msgs, "tools": item["tools"]}


def sample_record(item: dict, r: dict, attempt: int) -> dict:
    s = item["spec"]
    task = s["task"]
    rec = {"id": s["id"], "task": task, "category": s["category"], "profile_id": s["profile"]["profile_id"],
           "category_tags": s["profile"].get("category_tags", []), "teacher": r["teacher"],
           "prompt_version": PROMPT_VERSIONS["T1" if task == "T1" else "T2"],
           "question_model": (item.get("question") or {}).get("source"), "temperature": TEMPERATURE[task],
           "seed": item["seed_used"], "few_shot_ids": [], "batch": "core", "attempt": attempt, "created_at": now_iso(),
           "ok": r["validation"]["ok"], "validation": {k: r["validation"].get(k) for k in ("ok", "errors", "warnings", "metrics")},
           "total_s": r.get("total_s"),
           "usage": [c.get("usage") for c in r["calls"]], "finish": [c.get("finish_reason") for c in r["calls"]],
           "spec": {k: s[k] for k in ("cycle", "pattern", "quality", "has_active_program", "history_turns")}}
    if task == "T2":
        rec["question"] = item.get("question")
        rec["direct_answer"] = bool(r.get("direct_answer"))
        rec["tool_variants"] = [x for x in r.get("tool_log", [])]
    if r["validation"]["ok"]:
        rec["train"] = train_record(item, r)
    return rec


# =====================================================================================================
# Ana akış
# =====================================================================================================
class Run:
    def __init__(self, args):
        self.args = args
        self.catalog = _cached_catalog()
        self.tools = load_tools()
        self.deadline = dt.datetime.fromisoformat(args.deadline) if args.deadline else dt.datetime.max
        self.stats = defaultdict(Counter)       # teacher → ok/fail/api
        self.t_start = time.time()
        self.done_n = 0

    def time_left(self) -> bool:
        return dt.datetime.now() < self.deadline

    def prep(self, spec: dict, seed_shift: int = 0) -> dict:
        s = dict(spec, seed=spec["seed"] + seed_shift)
        item = prepare([s], self.catalog)[0]
        item["seed_used"] = s["seed"]
        item["tools"] = self.tools
        return item

    def log_progress(self, caller) -> None:
        el = (time.time() - self.t_start) / 60
        lines = [f"# Üretim ilerlemesi · {now_iso()} · {el:.0f} dk", "",
                 "| Öğretmen | görev | geçti | reddedildi | API hatası |", "|---|---|---|---|---|"]
        for key, c in sorted(self.stats.items()):
            lines.append(f"| {key[0]} | {key[1]} | {c['ok']} | {c['fail']} | {c['api']} |")
        lines += ["", f"Sınırlar: {dict(getattr(caller, 'limit', {}))} · 429 sayısı: {dict(getattr(caller, 'n429', {}))}"]
        PROGRESS_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")

    async def answer(self, caller, teacher: str, spec: dict, question: dict | None) -> dict | None:
        """Bir örnek: üret → doğrula → geçmezse bir kez farklı seed'le yeniden. Kayıt döndürür (en iyi deneme)."""
        last = None
        for attempt in (1, 2):
            item = self.prep(spec, seed_shift=0 if attempt == 1 else 7919)
            if spec["task"] == "T2":
                item["question"] = question
                build_t2_prompt(item, self.catalog)
                r = await run_t2(caller, teacher, item, self.tools)
            else:
                r = await run_t1(caller, teacher, item, self.catalog)
            rec = sample_record(item, r, attempt)
            api_err = any(e.startswith("api") for e in r["validation"]["errors"])
            key = (teacher, "T1" if spec["task"] == "T1" else spec["category"].split(".")[0] if "." in spec["category"] else "T2")
            self.stats[key]["ok" if rec["ok"] else "api" if api_err else "fail"] += 1
            append_jsonl(SAMPLES_FILE, rec)
            last = rec
            if rec["ok"] or api_err or not self.time_left():
                break
        return last

    async def main(self) -> None:
        args = self.args
        train, test = load_or_build_plans(args.seed, args.raw_total)
        if args.plan_only:
            return
        if args.limit:
            train = train[: args.limit]
        caller = MockAdaptive() if args.mock else AdaptiveCaller(
            make_client(), reasoning_effort=None if args.reasoning == "default" else args.reasoning)
        if args.mock:
            global SAMPLES_FILE, QUESTIONS_FILE, TEST_QUESTIONS_FILE, PROGRESS_FILE
            mdir = RAW / "mock"
            mdir.mkdir(exist_ok=True)
            SAMPLES_FILE, QUESTIONS_FILE = mdir / "samples.jsonl", mdir / "questions.jsonl"
            TEST_QUESTIONS_FILE, PROGRESS_FILE = mdir / "test_questions.jsonl", mdir / "progress.md"

        redo = set(args.redo_category or [])
        if redo:   # yalnız bu kategoriler, güncel prompt sürümüyle yeniden (eski kayıtlar dosyada kalır)
            train = [s for s in train if s["category"] in redo]
        cur_pv = {t: PROMPT_VERSIONS["T1" if t == "T1" else "T2"] for t in ("T1", "T2")}
        done = {r["id"] for r in read_jsonl(SAMPLES_FILE)
                if (r["ok"] or (r["attempt"] == 2 and not any(e.startswith("api") for e in r["validation"]["errors"])))
                and (r["category"] not in redo or r["prompt_version"] == cur_pv[r["task"]])}
        questions = {q["id"]: q["question"] for q in read_jsonl(QUESTIONS_FILE)}
        test_q = {q["id"]: q["question"] for q in read_jsonl(TEST_QUESTIONS_FILE)}
        print(f"Başlangıç: {len(done)} örnek bitmiş, {len(questions)} soru hazır, {len(test_q)} test sorusu hazır · "
              f"son tarih {args.deadline or 'yok'}")

        # --- iş kuyrukları
        t2_need_q = [s for s in train if s["task"] == "T2" and s["id"] not in done and s["id"] not in questions]
        test_need_q = [] if args.skip_test else [s for s in test if s["task"] == "T2" and s["id"] not in test_q]
        q_queue: asyncio.Queue = asyncio.Queue()
        for s in test_need_q:                       # önce test soruları
            q_queue.put_nowait(("test", s))
        for s in t2_need_q:
            q_queue.put_nowait(("train", s))
        chat_queue: asyncio.Queue = asyncio.Queue()   # (spec, question) — T2/uç/güvenlik, deepseek
        for s in train:
            if s["task"] == "T2" and s["id"] not in done and s["id"] in questions:
                chat_queue.put_nowait((s, questions[s["id"]]))
        t1_queue: asyncio.Queue = asyncio.Queue()
        for s in train:
            if s["task"] == "T1" and s["id"] not in done:
                t1_queue.put_nowait(s)
        q_left = {"n": q_queue.qsize()}
        print(f"Kuyruk: {q_queue.qsize()} soru ({len(test_need_q)} test) · {chat_queue.qsize()} sohbet · {t1_queue.qsize()} program")

        async def q_worker():
            while self.time_left():
                batch = []
                while len(batch) < Q_BATCH and not q_queue.empty():
                    batch.append(q_queue.get_nowait())
                if not batch:
                    return
                items = []
                for kind, s in batch:
                    it = self.prep(s)
                    it["kind"] = kind
                    items.append(it)
                got = await gen_questions_batch(caller, items, self.catalog, args.mock)
                for it in items:
                    s = it["spec"]
                    q = got.get(s["id"])
                    if q is None:
                        tries = s.get("_q_retry", 0) + 1
                        if tries < 4:
                            q_queue.put_nowait((it["kind"], dict(s, _q_retry=tries)))
                        continue
                    sid = s["id"]
                    clean = {k: v for k, v in s.items() if k != "_q_retry"}
                    if it["kind"] == "test":
                        test_q[sid] = q
                        append_jsonl(TEST_QUESTIONS_FILE, {"id": sid, "category": s["category"], "question": q})
                    else:
                        questions[sid] = q
                        append_jsonl(QUESTIONS_FILE, {"id": sid, "category": s["category"], "question": q})
                        chat_queue.put_nowait((clean, q))
                q_left["n"] = q_queue.qsize()

        async def chat_worker(teacher: str):
            idle = 0
            rng = random.Random(id(asyncio.current_task()))
            while self.time_left():
                try:
                    if not t1_queue.empty() and rng.random() < args.ds_t1_share:
                        raise asyncio.QueueEmpty          # ana öğretmen T1'in bir kısmını da üretir
                    spec, q = chat_queue.get_nowait()
                except asyncio.QueueEmpty:
                    # sohbet işi yoksa T1'e yardım et (deepseek); sorular bitmişse ve T1 de yoksa çık
                    if not t1_queue.empty():
                        spec, q = t1_queue.get_nowait(), None
                    elif q_queue.empty() and q_left["n"] == 0 and idle > 3 and all(w.done() for w in qws):
                        return
                    else:
                        idle += 1
                        await asyncio.sleep(5)
                        continue
                idle = 0
                rec = await self.answer(caller, teacher, spec, q)
                self.report(rec, caller)

        async def t1_worker(teacher: str):
            while self.time_left():
                try:
                    spec = t1_queue.get_nowait()
                except asyncio.QueueEmpty:
                    return
                rec = await self.answer(caller, teacher, spec, None)
                self.report(rec, caller)

        qws = [asyncio.create_task(q_worker()) for _ in range(LIMITS[Q_MODEL][2])]
        cws = [asyncio.create_task(chat_worker(CHAT_TEACHER)) for _ in range(LIMITS[CHAT_TEACHER][2])]
        tws = [asyncio.create_task(t1_worker(t)) for t in T1_TEACHERS if t != CHAT_TEACHER
               for _ in range(LIMITS[t][2])]
        await asyncio.gather(*qws, *cws, *tws)
        self.log_progress(caller)
        print("\nBitti." if self.time_left() else "\nSon tarihe ulaşıldı, yeni iş başlatılmadı.")
        print(PROGRESS_FILE.read_text(encoding="utf-8"))

    def report(self, rec: dict | None, caller) -> None:
        if not rec:
            return
        self.done_n += 1
        el = (time.time() - self.t_start) / 60
        oks = sum(c["ok"] for c in self.stats.values())
        print(f"[{self.done_n:>5} · {el:5.0f} dk · geçen {oks}] {rec['teacher'][:8]:8} {rec['id']:12} {rec['category'][:30]:30} "
              f"{'✅' if rec['ok'] else '❌'} {rec['total_s'] or 0:6.0f} sn  {'; '.join(rec['validation']['errors'][:2])[:90]}",
              flush=True)
        if self.done_n % 10 == 0:
            self.log_progress(caller)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seed", type=int, default=2027)
    ap.add_argument("--raw-total", type=int, default=2800)
    ap.add_argument("--limit", type=int, default=0, help="yalnız planın ilk N eğitim örneği")
    ap.add_argument("--plan-only", action="store_true")
    ap.add_argument("--mock", action="store_true")
    ap.add_argument("--skip-test", action="store_true", help="test sorularını üretme")
    ap.add_argument("--reasoning", default="low", choices=["low", "medium", "high", "default"])
    ap.add_argument("--deadline", help="bu saatten sonra yeni iş başlatma (ISO biçimi)")
    ap.add_argument("--redo-category", action="append", help="bu kategoriyi güncel promptla yeniden üret (tekrarlanabilir)")
    ap.add_argument("--ds-t1-share", type=float, default=0.3, help="sohbet öğretmeninin T1'e ayırdığı iş payı")
    args = ap.parse_args()
    asyncio.run(Run(args).main())


if __name__ == "__main__":
    main()
