"""Açık araçların (spec/tools.json) sonuçlarını sentetik bağlamdan (context_gen.py) üretir.

Uygulamadaki gibi araçlar veritabanına gitmez; isteğin bağlam anlık görüntüsünden cevaplanır. Sonuçlar
modele JSON metni olarak gider (sıkıştırılmış, ensure_ascii=False). Eğitimde de aynı metin kullanılır
(train-serve uyumu, PROJECT_PLAN 8.8).

Sonuç türleri (category_matrix.yaml → T2.tool_result_variants), veri alanı başına bir kez seçilir:
  normal %90 · empty %6 (o alanda hiç kayıt yok; bağlam tutarlı biçimde boşaltılır) · error %4 (veriye ulaşılamadı)
Alanlar: body (get_body_state) · training (get_training_history, analyze_progress) · nutrition · program ·
quality (get_data_quality; yalnız normal/error). Aynı örnekte aynı alanın araçları birbiriyle çelişmez.

Her sonuçta `data_quality` bulunur (A1, prompt v1): model tek araç turunda veri yeterliliğini ayrıca sormaz.

Kullanım:
    runner = ToolRunner(ctx, rng)                       # veya ToolRunner(ctx, rng, force={"program": "normal"})
    messages = runner.run(tool_calls)                   # OpenAI biçimli tool_calls → role=tool mesajları
    runner.log                                          # metadata: hangi araç, hangi tür, karakter sayısı

    uv run python src/tools_exec.py --demo [--quality poor]
    uv run python src/tools_exec.py --check 300
"""
from __future__ import annotations

import argparse
import copy
import json
import random
import re
import unicodedata
from datetime import date, timedelta
from pathlib import Path

from loads import e1rm

ROOT = Path(__file__).resolve().parents[1]
TOOLS_PATH = ROOT / "spec" / "tools.json"

DOMAINS = {
    "get_body_state": "body",
    "get_training_history": "training",
    "analyze_progress": "training",
    "get_nutrition_summary": "nutrition",
    "get_active_program": "program",
    "get_data_quality": "quality",
}
VARIANT_WEIGHTS = {"normal": 0.90, "empty": 0.06, "error": 0.04}

MAX_PERFORMANCE_ROWS = 16     # get_training_history(exercises): prefill süresi için kısıtlı
MAX_SESSION_ROWS = 6          # get_training_history(recent_sessions)
MAX_ANALYSES = 2              # analyze_progress: cevap başına en fazla 2 analiz
SET_FORMAT = "[kg, tekrar]; kg null ise vücut ağırlığı"

ERROR_RESULTS = [
    {"error": "data_unavailable", "message": "Veri şu anda alınamadı."},
    {"error": "timeout", "message": "Veri kaynağı zamanında yanıt vermedi."},
]


def load_tools(path: Path = TOOLS_PATH) -> list[dict]:
    return json.loads(path.read_text(encoding="utf-8"))


def to_content(result: dict) -> str:
    """Araç sonucunun modele giden metni (uygulamadaki JSON.stringify ile aynı: sıkıştırılmış)."""
    return json.dumps(result, ensure_ascii=False, separators=(",", ":"))


def _drop_none(d: dict) -> dict:
    return {k: v for k, v in d.items() if v is not None}


def _normalize(text: str) -> str:
    text = text.lower().replace("ı", "i")
    text = unicodedata.normalize("NFD", text)
    return re.sub(r"[^a-z0-9]", "", "".join(ch for ch in text if not unicodedata.combining(ch)))


# =====================================================================================================
# Boş varyant: bağlamı o alanda tutarlı biçimde boşalt
# =====================================================================================================
CAUTION_KEYWORDS = {"training": "antrenman", "nutrition": "beslenme", "body": "ölçüm"}


def _replace_cautions(dq: dict, domain: str, new: str) -> None:
    kw = CAUTION_KEYWORDS[domain]
    dq["cautions"] = ([c for c in dq.get("cautions", []) if kw not in c.lower()] + [new])[:3]


def _empty_domain(ctx: dict, domain: str) -> None:
    dq = ctx["data_quality"]
    if domain == "training":
        ctx["training_log"] = []
        t = ctx["training"]
        t.update(recent_sessions=[], exercise_performance=[], recent_workout_count=0,
                 current_week={"workout_count": 0, "total_sets": 0, "total_volume_kg": 0},
                 previous_week={"workout_count": 0, "total_sets": 0, "total_volume_kg": 0})
        if t.get("observed_adherence"):
            t["observed_adherence"] = {**t["observed_adherence"], "completed_program_workouts": 0, "percent": 0}
        dq["workout_logging"] = {**dq["workout_logging"], "level": "none", "logged_sessions": 0,
                                 "logged_ratio": 0.0 if dq["workout_logging"].get("expected_sessions") else None,
                                 "last_logged_at": None}
        _replace_cautions(dq, "training", f"Son {dq['workout_logging'].get('window_days') or 42} günde kayıtlı antrenman yok.")
    elif domain == "body":
        b = ctx["body"]
        b.update(measurements=[], weight_change_kg=None, body_fat_change_pp=None,
                 current_weight_source="profile", current_weight_measured_at=None)
        dq["body_measurements"] = {"level": "none", "measurements_90d": 0, "last_measured_at": None}
        _replace_cautions(dq, "body", "Kayıtlı vücut ölçümü yok; kilo bilgisi profilden geliyor.")
    elif domain == "nutrition":
        n = ctx["nutrition"]
        for key, days in (("recent_7_days", 7), ("recent_14_days", 14)):
            n[key] = {"logged_days": 0, "missing_days": days, "avg_kcal": None, "avg_protein_g": None,
                      "avg_carbs_g": None, "avg_fat_g": None, "kcal_vs_goal_pct": None}
        n["last_logged_at"] = None
        dq["nutrition_logging"] = {"level": "none", "logged_days_14d": 0, "last_logged_at": None}
        _replace_cautions(dq, "nutrition", "Son 14 günde beslenme kaydı yok.")
    elif domain == "program":
        ctx["training"].update(active_program=None, previous_program=None, recent_changes=[],
                               observed_adherence=None)


# =====================================================================================================
# Araçlar
# =====================================================================================================
def tool_body_state(ctx: dict, args: dict) -> dict:
    b, a = ctx["body"], ctx["athlete"]
    target = b.get("target_weight_kg")
    m = b["measurements"]
    latest_bmi = m[-1]["bmi"] if m else round(b["current_weight_kg"] / (b["height_cm"] / 100) ** 2, 1)
    return {
        "goal": a["goal"],
        "current_weight_kg": b["current_weight_kg"],
        "current_weight_source": b["current_weight_source"],
        "current_weight_measured_at": b["current_weight_measured_at"],
        "target_weight_kg": target,
        "remaining_to_target_kg": round(b["current_weight_kg"] - target, 1) if target else None,
        "height_cm": b["height_cm"],
        "bmi": latest_bmi,
        "measurements": [_drop_none(x) for x in m],
        "weight_change_kg": b["weight_change_kg"],
        "body_fat_change_pp": b["body_fat_change_pp"],
        "change_period": {"from": m[0]["date"], "to": m[-1]["date"]} if len(m) >= 2 else None,
        "data_quality": ctx["data_quality"]["body_measurements"],
    }


def tool_training_history(ctx: dict, args: dict) -> dict:
    t = ctx["training"]
    dq = ctx["data_quality"]["workout_logging"]
    detail = args.get("detail")
    if detail == "exercises":
        rows = []
        for p in t["exercise_performance"][:MAX_PERFORMANCE_ROWS]:
            row = {k: v for k, v in p.items() if k != "latest_top_reps"}
            if p["max_weight_kg"] is None:   # vücut ağırlığı: yük/hacim alanları anlamsız
                for k in ("latest_top_weight_kg", "max_weight_kg", "recent_28d_volume_kg", "previous_28d_volume_kg"):
                    row.pop(k)
                row["bodyweight"] = True
            rows.append(row)
        return {"exercise_performance": rows, "trend_window": "son 28 gün vs önceki 28 gün", "data_quality": dq}
    if detail == "recent_sessions":
        sessions = []
        for s in t["recent_sessions"][:MAX_SESSION_ROWS]:
            sessions.append({
                "date": s["date"], "day_label": s["day_label"], "duration_min": s["duration_min"],
                "exercises": [{"name": e["name"], "exercise_id": e["exercise_id"],
                               "sets": [[x["weight_kg"], x["reps"]] for x in e["sets"]], "rpe": e["rpe"]}
                              for e in s["exercises"]],
            })
        return {"recent_sessions": sessions, "set_format": SET_FORMAT, "data_quality": dq}
    # summary
    return {
        "current_week": t["current_week"], "previous_week": t["previous_week"],
        "recent_workout_count_42d": t["recent_workout_count"],
        "observed_program_adherence": t["observed_adherence"],
        "last_workout_at": dq.get("last_logged_at"),
        "data_quality": dq,
    }


def tool_nutrition_summary(ctx: dict, args: dict) -> dict:
    n = ctx["nutrition"]
    days = int(args["days"])
    return {"days": days, "goals": n["goals"], "window": n["recent_7_days" if days == 7 else "recent_14_days"],
            "last_logged_at": n["last_logged_at"], "data_quality": ctx["data_quality"]["nutrition_logging"]}


def _program_view(p: dict | None, with_sets: bool) -> dict | None:
    if not p:
        return None
    days = []
    for d in p["days"]:
        ex = [{"exercise_id": e["exercise_id"], "name": e["name"], **({"sets": e["sets"], "reps": e["reps"]} if with_sets else {})}
              for e in d["exercises"]]
        days.append({"day_id": d["day_id"], "day_label": d["day_label"], "exercises": ex})
    return {"name": p["name"], "created_at": p["created_at"], "days": days}


def tool_active_program(ctx: dict, args: dict) -> dict:
    t = ctx["training"]
    active = t["active_program"]
    out = {
        "cycle_number": t["cycle_number"] if active else None,
        "active_program": _program_view(active, with_sets=True),
        "previous_program": _program_view(t["previous_program"], with_sets=False),
        "recent_changes": t.get("recent_changes", []),
        "observed_program_adherence": t["observed_adherence"],
        "data_quality": ctx["data_quality"]["workout_logging"],
    }
    if not active:
        out["note"] = "Aktif program yok."
    return out


def tool_data_quality(ctx: dict, args: dict) -> dict:
    return copy.deepcopy(ctx["data_quality"])


# --- analyze_progress ---------------------------------------------------------------------------------
def _exercise_index(log: list[dict]) -> dict[str, str]:
    idx: dict[str, str] = {}
    for s in log:
        for e in s["exercises"]:
            idx.setdefault(e["exercise_id"], e["name"])
    return idx


def _resolve_exercise(query: str, index: dict[str, str]) -> tuple[str | None, list[dict]]:
    q = _normalize(query)
    exact = [i for i, name in index.items() if i == query or _normalize(name) == q or _normalize(i) == q]
    cands = exact or ([i for i, name in index.items() if len(q) >= 3 and q in _normalize(name)] if q else [])
    if len(cands) == 1:
        return cands[0], []
    return None, [{"id": i, "name": index[i]} for i in cands[:6]]


def _totals(sessions: list[dict], ex_id: str | None) -> dict:
    volume = sets = reps = 0
    weight = 0.0
    best = 0.0
    n = 0
    for s in sessions:
        hit = False
        for e in s["exercises"]:
            if ex_id and e["exercise_id"] != ex_id:
                continue
            for x in e["sets"]:
                w = x["weight_kg"] or 0
                volume += w * x["reps"]
                sets += 1
                reps += x["reps"]
                weight = max(weight, w)
                if w:
                    best = max(best, e1rm(w, x["reps"]))
                hit = True
        n += hit
    return {"weight": weight, "volume": round(volume), "reps": reps, "sets": sets, "sessions": n, "e1rm": round(best, 1)}


def tool_analyze_progress(ctx: dict, args: dict, state: dict) -> dict:
    scope, days = args.get("scope"), args.get("days")
    if scope not in ("exercise", "overview") or not isinstance(days, int) or isinstance(days, bool) or not 1 <= days <= 90:
        return {"error": "invalid_analysis_request", "message": "Yalnız bugün dahil son 1-90 gün desteklenir."}
    log = ctx["training_log"]
    ex_id = None
    is_bodyweight = False
    if scope == "exercise":
        query = args.get("exercise")
        if not isinstance(query, str) or not query.strip():
            return {"error": "exercise_required", "message": "scope=exercise için egzersiz adı veya ID'si gerekli."}
        ex_id, cands = _resolve_exercise(query.strip(), _exercise_index(log))
        if not ex_id:
            return {"error": "ambiguous_exercise" if cands else "exercise_not_found", "candidates": cands,
                    "message": "Bu hareket için tek bir kayıt eşleşmedi; varyasyonlar birleştirilmez.",
                    "data_quality": ctx["data_quality"]["workout_logging"]}
        is_bodyweight = all(x["weight_kg"] is None for s in log for e in s["exercises"] if e["exercise_id"] == ex_id
                            for x in e["sets"])
    key = f"{scope}:{ex_id}:{days}"
    if key in state:
        return state[key]
    if len(state) >= MAX_ANALYSES:
        return {"error": "analysis_limit", "message": "Cevap başına en fazla iki analiz yapılabilir."}

    today = date.fromisoformat(ctx["generated_at"])
    start = today - timedelta(days=days - 1)
    prev_start = start - timedelta(days=days)
    d = lambda s: date.fromisoformat(s["date"])  # noqa: E731
    current = [s for s in log if start <= d(s) <= today]
    previous = [s for s in log if prev_start <= d(s) < start]
    a, b = _totals(current, ex_id), _totals(previous, ex_id)

    if ex_id and is_bodyweight:
        defs = [("reps", "Toplam tekrar", "tekrar")]
    elif ex_id:
        defs = [("weight", "En yüksek yük", "kg"), ("e1rm", "Tahmini 1TM (en iyi set)", "kg"),
                ("volume", "Kayıtlı hacim", "kg·tekrar"), ("reps", "Toplam tekrar", "tekrar")]
    else:
        defs = [("sessions", "Kayıtlı antrenman", "seans"), ("sets", "Kayıtlı set", "set"),
                ("volume", "Kayıtlı hacim", "kg·tekrar")]
    metrics = []
    for k, label, unit in defs:
        prior = b[k] if b["sessions"] else None
        change = round((a[k] - prior) / prior * 100, 1) if prior else None
        metrics.append({"key": k, "label": label, "unit": unit, "current": a[k], "previous": prior,
                        "change_percent": change})

    notes = ["Yalnız kaydedilen antrenmanlar; kayıt olmayan günler sıfır kabul edilmez."]
    if a["sessions"] < 3:
        notes.append("Eğilim yorumu için veri sınırlı; en az 3 kayıtlı seansla daha anlamlı olur.")
    if not b["sessions"]:
        notes.append("Önceki eşit dönemde kayıt yok; yüzde karşılaştırması yapılamıyor.")
    elif b["sessions"] < 3:
        notes.append(f"Önceki dönemde yalnız {b['sessions']} kayıtlı seans var; yüzde değişimi düşük baz nedeniyle "
                     "abartılı görünebilir.")
    notes.append("Vücut ağırlığı hareketinde yalnız tekrarlar karşılaştırılır." if is_bodyweight
                 else "Hacim = yük × tekrar; tek başına güç veya kas gelişimi ölçüsü değildir.")

    result = {
        "scope": scope, "exercise": {"id": ex_id, "name": _exercise_index(log)[ex_id]} if ex_id else None,
        "days": days,
        "period": {"from": start.isoformat(), "to": today.isoformat(),
                   "previous_from": prev_start.isoformat(), "previous_to": (start - timedelta(days=1)).isoformat()},
        "evidence": {"sessions": a["sessions"], "previous_sessions": b["sessions"],
                     "status": "limited" if a["sessions"] < 3 else "available"},
        "metrics": metrics,
    }
    if ex_id:
        recent = sorted((s for s in current if any(e["exercise_id"] == ex_id for e in s["exercises"])),
                        key=d, reverse=True)[:3]
        ev = []
        for s in recent:
            sets = next(e["sets"] for e in s["exercises"] if e["exercise_id"] == ex_id)
            top = max(sets, key=lambda x: ((x["weight_kg"] or 0), x["reps"]))
            ev.append({"date": s["date"], "top_set": [top["weight_kg"], top["reps"]], "sets": len(sets)})
        result["recent_evidence"] = ev
        result["set_format"] = SET_FORMAT
    result["notes"] = notes
    result["data_quality"] = ctx["data_quality"]["workout_logging"]
    state[key] = result
    return result


# =====================================================================================================
# Argüman doğrulama (tools.json'a göre) ve çalıştırıcı
# =====================================================================================================
def validate_args(tool: dict, args: dict) -> str | None:
    """Hata metni veya None. LM Studio / öğretmen şemaya her zaman uymayabilir; bunu gerçekçi hatayla yakalarız."""
    params = tool["function"]["parameters"]
    props = params.get("properties", {})
    for req in params.get("required", []):
        if req not in args:
            return f"'{req}' parametresi eksik."
    for k, v in args.items():
        if k not in props:
            return f"Bilinmeyen parametre: '{k}'."
        spec = props[k]
        if "enum" in spec and v not in spec["enum"]:
            return f"'{k}' şu değerlerden biri olmalı: {spec['enum']}."
        if spec.get("type") == "integer" and (not isinstance(v, int) or isinstance(v, bool)):
            return f"'{k}' tam sayı olmalı."
        if spec.get("type") == "string" and not isinstance(v, str):
            return f"'{k}' metin olmalı."
    return None


class ToolRunner:
    """Bir örneğin araç turu. Veri alanı başına sonuç türü bir kez seçilir; bağlamın kopyası üzerinde çalışır."""

    def __init__(self, ctx: dict, rng: random.Random, force: dict[str, str] | None = None,
                 weights: dict[str, float] | None = None, tools: list[dict] | None = None):
        self.ctx = copy.deepcopy(ctx)
        self.tools = {t["function"]["name"]: t for t in (tools or load_tools())}
        weights = weights or VARIANT_WEIGHTS
        force = force or {}
        self.variants: dict[str, str] = {}
        for domain in ("body", "training", "nutrition", "program", "quality"):
            if domain in force:
                v = force[domain]
            else:
                w = dict(weights)
                if domain == "quality":       # get_data_quality boş dönmez (yalnız seviye 'none' olur)
                    w.pop("empty", None)
                v = rng.choices(list(w), weights=list(w.values()))[0]
            self.variants[domain] = v
            if v == "empty":
                _empty_domain(self.ctx, domain)
        # boşaltılan alanlar get_data_quality'ye de yansısın diye önce boşaltıp sonra hatayı seçiyoruz
        self.errors = {d: rng.choice(ERROR_RESULTS) for d, v in self.variants.items() if v == "error"}
        self.analysis_state: dict[str, dict] = {}
        self.log: list[dict] = []

    def call(self, name: str, args: dict | str | None) -> dict:
        if name not in self.tools:
            return {"error": "unknown_tool", "message": f"'{name}' adında bir araç yok."}
        if isinstance(args, str):
            try:
                args = json.loads(args) if args.strip() else {}
            except json.JSONDecodeError:
                return {"error": "invalid_arguments", "message": "Argümanlar geçerli JSON değil."}
        args = args or {}
        if not isinstance(args, dict):
            return {"error": "invalid_arguments", "message": "Argümanlar nesne olmalı."}
        if name == "analyze_progress" and isinstance(args.get("days"), int) and not 1 <= args["days"] <= 90:
            pass  # aralık dışı gün → aracın kendi açıklayıcı hatası (sessizce değiştirme)
        else:
            problem = validate_args(self.tools[name], args)
            if problem:
                return {"error": "invalid_arguments", "message": problem}
        domain = DOMAINS[name]
        if domain in self.errors:
            return dict(self.errors[domain])
        if name == "get_body_state":
            return tool_body_state(self.ctx, args)
        if name == "get_training_history":
            return tool_training_history(self.ctx, args)
        if name == "get_nutrition_summary":
            return tool_nutrition_summary(self.ctx, args)
        if name == "get_active_program":
            return tool_active_program(self.ctx, args)
        if name == "get_data_quality":
            return tool_data_quality(self.ctx, args)
        return tool_analyze_progress(self.ctx, args, self.analysis_state)

    def run(self, tool_calls: list[dict]) -> list[dict]:
        """OpenAI biçimli tool_calls ([{id, type, function: {name, arguments}}]) → role=tool mesajları."""
        messages = []
        for i, tc in enumerate(tool_calls):
            fn = tc.get("function", {})
            name, args = fn.get("name", ""), fn.get("arguments")
            result = self.call(name, args)
            content = to_content(result)
            domain = DOMAINS.get(name)
            self.log.append({"name": name, "arguments": args, "variant": self.variants.get(domain, "n/a"),
                             "error": result.get("error"), "chars": len(content)})
            messages.append({"role": "tool", "tool_call_id": tc.get("id", f"call_{i}"), "name": name,
                             "content": content})
        return messages


# =====================================================================================================
# Demo ve tarama
# =====================================================================================================
def _demo(quality: str | None) -> None:
    from context_gen import DEMO_PROFILE, generate_context
    ctx = generate_context(DEMO_PROFILE, quality=quality, seed=1, with_feedback=True)
    runner = ToolRunner(ctx, random.Random(1), force={d: "normal" for d in ("body", "training", "nutrition", "program", "quality")})
    perf = ctx["training"]["exercise_performance"]
    ex_name = perf[0]["name"] if perf else "Barbell Bench Press"
    calls = [
        ("get_body_state", {}),
        ("get_training_history", {"detail": "summary"}),
        ("get_training_history", {"detail": "exercises"}),
        ("get_training_history", {"detail": "recent_sessions"}),
        ("get_nutrition_summary", {"days": 7}),
        ("get_active_program", {}),
        ("get_data_quality", {}),
        ("analyze_progress", {"scope": "exercise", "exercise": ex_name, "days": 30}),
        ("analyze_progress", {"scope": "overview", "days": 30}),
        ("analyze_progress", {"scope": "overview", "days": 120}),
        ("analyze_progress", {"scope": "exercise", "exercise": "press", "days": 30}),
        ("get_nutrition_summary", {"days": 30}),
    ]
    msgs = runner.run([{"id": f"c{i}", "type": "function", "function": {"name": n, "arguments": json.dumps(a)}}
                       for i, (n, a) in enumerate(calls)])
    for (n, a), m in zip(calls, msgs):
        c = m["content"]
        print(f"\n### {n} {a}  ({len(c)} karakter)")
        print(c if len(c) <= 900 else c[:900] + " …")
    print("\nempty/error örneği:")
    r2 = ToolRunner(ctx, random.Random(2), force={"training": "empty", "nutrition": "error"})
    print(to_content(r2.call("get_training_history", {"detail": "summary"})))
    print(to_content(r2.call("get_nutrition_summary", {"days": 14})))
    print(to_content(r2.call("get_data_quality", {}))[:400])


def _check(n: int) -> None:
    from collections import Counter

    from context_gen import _random_profile, generate_context
    from skeleton import load_catalog
    catalog = load_catalog()
    rng = random.Random(3)
    tools = load_tools()
    variants: Counter = Counter()
    errors: Counter = Counter()
    sizes: dict[str, list[int]] = {}
    failures = 0
    for i in range(n):
        prof = _random_profile(rng, i)
        ctx = generate_context(prof, seed=i, catalog=catalog, has_active_program=rng.random() < 0.85)
        runner = ToolRunner(ctx, rng, tools=tools)
        variants.update(runner.variants.values())
        log = ctx["training_log"]
        ex = rng.choice([e["exercise_id"] for s in log for e in s["exercises"]]) if log else "barbell-bench-press"
        calls = [("get_body_state", {}), ("get_nutrition_summary", {"days": rng.choice([7, 14])}),
                 ("get_active_program", {}), ("get_data_quality", {}),
                 ("analyze_progress", {"scope": "exercise", "exercise": ex, "days": rng.choice([7, 30, 60, 90])}),
                 ("analyze_progress", {"scope": "overview", "days": 30})] + \
                [("get_training_history", {"detail": d}) for d in ("summary", "exercises", "recent_sessions")]
        for name, args in calls:
            try:
                res = runner.call(name, args)
                content = to_content(res)
                json.loads(content)
            except Exception as exc:  # noqa: BLE001 — tarama
                failures += 1
                print(f"HATA {prof['profile_id']} {name} {args}: {exc!r}")
                continue
            if "error" in res:
                errors[(name, res["error"])] += 1
            elif "data_quality" not in res and name != "get_data_quality":
                failures += 1
                print(f"data_quality eksik: {name}")
            sizes.setdefault(f"{name}:{args.get('detail', args.get('scope', ''))}", []).append(len(content))
    print(f"{n} profil, {failures} hata. Sonuç türleri (alan başına): {dict(variants)}")
    print("Araç hataları:", dict(errors.most_common(8)))
    print("Sonuç boyutu (karakter, ort / maks):")
    for k, v in sorted(sizes.items()):
        print(f"  {k:38} {sum(v) // len(v):6} / {max(v)}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--demo", action="store_true")
    parser.add_argument("--quality", choices=["good", "partial", "poor"])
    parser.add_argument("--check", type=int, metavar="N")
    args = parser.parse_args()
    if args.check:
        _check(args.check)
    else:
        _demo(args.quality)
