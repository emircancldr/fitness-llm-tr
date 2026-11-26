"""EVREN öğretmen modellerinin araç çağırma (tool calling) ve JSON desteği testi (A4, Adım 2.2 öncesi).

Her model için 5 test:
  1. tool_single   : kişisel soru → en az 1 doğru araç çağrısı (tool_choice=auto)
  2. no_tool       : genel bilgi sorusu → araç çağırmamalı
  3. parallel      : geniş soru → aynı turda 2+ araç
  4. round2_json   : araç sonuçları eklenir → tool_choice=none + response_format=json_object → şemaya uygun JSON
  5. json_schema   : 4 ile aynı ama response_format=json_schema (destekleniyor mu?)

Yalnız SENTETİK veri gönderilir (gerçek kullanıcı verisi / RepraFit promptu yok).
Anahtar .env'den okunur (EVREN_API_KEY, EVREN_BASE_URL).

Kullanım:
    uv run python src/tool_support_test.py                 # 3 öğretmen
    uv run python src/tool_support_test.py --include-judge # + hakem adayı qwen3.8-flash-next
Çıktı: eval/runs/tool_support_<tarih>.jsonl (gitignored) + ekranda özet tablo.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import sys
import time
from pathlib import Path

from dotenv import load_dotenv
from jsonschema import Draft202012Validator
from openai import APIStatusError, OpenAI

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from skeleton import candidate_ids, load_catalog  # noqa: E402

TEACHERS = ["gemma-4-31b", "deepseek-v4.1-flash", "glm-5.3"]
JUDGE = "qwen3.8-flash-next"
REASONING_EFFORT = {"deepseek-v4.1-flash": "low", "glm-5.3": "low", "qwen3.8-flash-next": "low"}  # gemma'da yok
PROMPT_PATH = ROOT / "prompts" / "teacher_chat_a_v1.md"
TOOLS = json.loads((ROOT / "spec" / "tools.json").read_text(encoding="utf-8"))
CHAT_SCHEMA = json.loads((ROOT / "spec" / "chat_response_schema.json").read_text(encoding="utf-8"))
SECTION_RE = re.compile(r"^## (SYSTEM|TEACHER_NOTES|USER_TEMPLATE)\s*$", re.M)
THINK_RE = re.compile(r"<think>|</think>|<\|channel>|<channel\|>")


UNIMPLEMENTED_RE = re.compile(r"Unimplemented keys: \[([^\]]*)\]")


def strip_keys(schema, keys: set[str]):
    """Şemadan verilen anahtarları (her derinlikte) çıkarır → EVREN dilbilgisi motoruyla uyumlu üretim şeması."""
    if isinstance(schema, dict):
        return {k: strip_keys(v, keys) for k, v in schema.items() if k not in keys}
    if isinstance(schema, list):
        return [strip_keys(v, keys) for v in schema]
    return schema


def load_prompt(path: Path) -> dict[str, str]:
    parts = SECTION_RE.split(path.read_text(encoding="utf-8"))
    return {parts[i]: parts[i + 1].strip() for i in range(1, len(parts) - 1, 2)}


# ---- Sentetik bağlam ---------------------------------------------------------
PROGRAM = [
    ("d1", "Alt Vücut A · Quad & Kalça", ["barbell-back-squat", "barbell-hip-thrust", "leg-press", "seated-leg-curl", "cable-crunch"]),
    ("d2", "Üst Vücut A · İtiş Ağırlıklı", ["barbell-bench-press", "dumbbell-row", "dumbbell-shoulder-press", "tricep-pushdown", "dumbbell-curl"]),
    ("d3", "Alt Vücut B · Kalça & Arka Bacak", ["barbell-romanian-deadlift", "bulgarian-split-squat", "barbell-hip-thrust", "seated-leg-curl", "dead-bug"]),
    ("d4", "Üst Vücut B · Çekiş Ağırlıklı", ["lat-pulldown-neutral-grip", "dumbbell-bench-press", "seated-cable-row", "dumbbell-lateral-raise", "hammer-curl"]),
]
PROFILE = {"profile_id": "p99999", "goal": "build_muscle", "level": "intermediate", "equipment_access": "gym",
           "equipment_items": [], "injuries": [], "disliked_exercise_ids": [], "preferred_exercise_ids": []}


def context_block() -> str:
    import random
    cat = load_catalog().set_index("id")
    name = lambda i: cat.loc[i, "name"] if i in cat.index else i  # noqa: E731
    lines = ["Hedef: kas yapmak · Seviye: orta · Ekipman: spor salonu (tam erişim)",
             "Sakatlık/hassasiyet: yok · Kaçınma listesi: yok · Geri bildirim ve notlar: yok",
             "Aktif program (gün adı | day_id | hareketler):"]
    for day_id, label, ids in PROGRAM:
        lines.append(f"- {label} | day_id={day_id} | " + ", ".join(f"{name(i)} ({i})" for i in ids))
    lines.append("Aktif kardiyo: Antrenman 1 ve 3 sonrası stationary-bike 20 dk zone2")
    lines.append("Revizyonda kullanılabilecek uygun katalog (ad | exercise_id | kas | ekipman | tür):")
    rng = random.Random(7)
    full = load_catalog()
    for group in ["chest", "back", "legs", "glutes", "shoulders"]:
        for i in candidate_ids(full, group, PROFILE, 0, rng)[:6]:
            r = cat.loc[i]
            lines.append(f"- {r['name']} | {i} | {group} | {r['equipment']} | {'bileşik' if r['is_compound'] == 'true' else 'izolasyon'}")
    return "\n".join(lines)


def tool_result(name: str, args: dict) -> dict:
    dq = {"logged_sessions_42d": 11, "logged_day_ratio": 0.65, "last_log_date": "2026-11-24", "level": "medium"}
    if name == "get_body_state":
        return {"current_weight_kg": 78.4, "target_weight_kg": 82, "height_cm": 180,
                "measurements": [{"date": "2026-10-27", "weight_kg": 77.6}, {"date": "2026-11-24", "weight_kg": 78.4}],
                "weight_change_kg": 0.8, "data_quality": {"level": "medium", "measurements_8w": 2}}
    if name == "get_training_history":
        return {"current_week": {"workouts": 3, "total_sets": 54, "volume_kg": 9820},
                "previous_week": {"workouts": 4, "total_sets": 71, "volume_kg": 12650},
                "adherence": {"completed": 11, "expected": 16, "percent": 69}, "data_quality": dq}
    if name == "analyze_progress":
        return {"scope": args.get("scope"), "exercise": args.get("exercise"), "days": args.get("days", 30),
                "metrics": {"max_weight_kg": {"start": 70, "end": 77.5, "change_pct": 10.7},
                            "volume_kg": {"previous_period": 4100, "current_period": 4680, "change_pct": 14.1},
                            "sessions": 7}, "data_quality": dq}
    if name == "get_nutrition_summary":
        return {"days": args.get("days", 7), "avg_calories": 2480, "avg_protein_g": 128, "target_calories": 2700,
                "target_protein_g": 150, "logged_days": 4, "data_quality": {"level": "low", "logged_days": 4}}
    if name == "get_active_program":
        return {"cycle_number": 2, "active_program": [{"day_id": d, "day_label": l, "exercise_ids": ids} for d, l, ids in PROGRAM]}
    if name == "get_data_quality":
        return {"body_measurements": "medium", "workout_logging": "medium", "nutrition_logging": "low",
                "cautions": ["Eksik kayıt, yapılmadığı anlamına gelmez."]}
    return {"error": "unknown_tool"}


# ---- Çağrı ve kayıt --------------------------------------------------------------
def call(client: OpenAI, model: str, messages: list, **kw) -> dict:
    params = {"model": model, "messages": messages, "temperature": 0.3, "seed": 42, "max_tokens": 3000, **kw}
    if model in REASONING_EFFORT:
        params["reasoning_effort"] = REASONING_EFFORT[model]
    t0 = time.time()
    try:
        raw = client.chat.completions.with_raw_response.create(**params)
        resp = raw.parse()
        msg = resp.choices[0].message
        extra = getattr(msg, "model_extra", None) or {}
        tool_calls = []
        for tc in msg.tool_calls or []:
            try:
                args, args_ok = json.loads(tc.function.arguments or "{}"), True
            except json.JSONDecodeError:
                args, args_ok = tc.function.arguments, False
            tool_calls.append({"id": tc.id, "name": tc.function.name, "args": args, "args_json_ok": args_ok})
        return {"ok": True, "latency_s": round(time.time() - t0, 2),
                "finish_reason": resp.choices[0].finish_reason, "content": msg.content,
                "tool_calls": tool_calls, "has_reasoning_field": bool(extra.get("reasoning_content") or extra.get("reasoning")),
                "think_tags_in_content": bool(msg.content and THINK_RE.search(msg.content)),
                "usage": resp.usage.model_dump() if resp.usage else None,
                "ratelimit_remaining_tokens": raw.headers.get("x-ratelimit-remaining-tokens"),
                "ratelimit_headers": {k: v for k, v in raw.headers.items() if k.lower().startswith("x-ratelimit")}}
    except APIStatusError as e:
        return {"ok": False, "latency_s": round(time.time() - t0, 2), "status": e.status_code, "error": str(e)[:500]}


def check_json(content: str | None) -> tuple[bool, str]:
    if not content:
        return False, "boş içerik"
    text = THINK_RE.sub("", content).strip()
    m = re.search(r"\{.*\}", text, re.S)
    try:
        obj = json.loads(m.group(0) if m else text)
    except (json.JSONDecodeError, AttributeError):
        return False, "JSON parse edilemedi"
    errs = [e.message for e in Draft202012Validator(CHAT_SCHEMA).iter_errors(obj)]
    return (not errs), ("şema OK" if not errs else "şema: " + errs[0][:80])


def run_model(client: OpenAI, model: str, system: str) -> list[dict]:
    sys_msg = {"role": "system", "content": system}
    out = []

    def rec(test, res, passed, note):
        out.append({"model": model, "test": test, "passed": passed, "note": note, **res})
        print(f"  {test:12} {'✅' if passed else '❌'} {note} ({res.get('latency_s')} sn)")

    # 1. tek araç
    q1 = {"role": "user", "content": "Son 4 haftada bench press'te ilerleme kaydettim mi?"}
    r1 = call(client, model, [sys_msg, q1], tools=TOOLS, tool_choice="auto")
    names = [t["name"] for t in r1.get("tool_calls", [])]
    rec("tool_single", r1, r1["ok"] and bool(set(names) & {"analyze_progress", "get_training_history"}),
        f"araçlar={names}" if r1["ok"] else r1.get("error", "")[:120])

    # 2. araçsız
    q2 = {"role": "user", "content": "Setler arası ne kadar dinlenmeliyim?"}
    r2 = call(client, model, [sys_msg, q2], tools=TOOLS, tool_choice="auto")
    rec("no_tool", r2, r2["ok"] and not r2.get("tool_calls"),
        f"araç sayısı={len(r2.get('tool_calls', []))}" if r2["ok"] else r2.get("error", "")[:120])

    # 3. paralel
    q3 = {"role": "user", "content": "Genel durumum nasıl? Kilom, son antrenmanlarım ve beslenmem nasıl gidiyor?"}
    r3 = call(client, model, [sys_msg, q3], tools=TOOLS, tool_choice="auto")
    names3 = [t["name"] for t in r3.get("tool_calls", [])]
    rec("parallel", r3, r3["ok"] and len(set(names3)) >= 2,
        f"araçlar={names3}" if r3["ok"] else r3.get("error", "")[:120])

    # 4-5. ikinci tur (1. testin araç çağrıları; yoksa sentetik çağrı)
    calls = r1.get("tool_calls") or [{"id": "call_1", "name": "analyze_progress",
                                       "args": {"scope": "exercise", "exercise": "barbell-bench-press", "days": 28}}]
    assistant = {"role": "assistant", "content": None, "tool_calls": [
        {"id": c["id"] or f"call_{i}", "type": "function",
         "function": {"name": c["name"], "arguments": json.dumps(c["args"] if isinstance(c["args"], dict) else {}, ensure_ascii=False)}}
        for i, c in enumerate(calls)]}
    tool_msgs = [{"role": "tool", "tool_call_id": c["id"] or f"call_{i}",
                  "content": json.dumps(tool_result(c["name"], c["args"] if isinstance(c["args"], dict) else {}), ensure_ascii=False)}
                 for i, c in enumerate(calls)]
    convo = [sys_msg, q1, assistant, *tool_msgs]

    r4 = call(client, model, convo, tools=TOOLS, tool_choice="none", response_format={"type": "json_object"})
    ok4, note4 = check_json(r4.get("content")) if r4["ok"] else (False, r4.get("error", "")[:120])
    rec("round2_json", r4, ok4, note4 + (" · think etiketi VAR" if r4.get("think_tags_in_content") else ""))

    # 5. json_schema: desteklenmeyen anahtarları hata mesajından öğrenip çıkararak en fazla 5 deneme
    removed: set[str] = set()
    for _ in range(5):
        schema = strip_keys(CHAT_SCHEMA, removed)
        r5 = call(client, model, convo, tools=TOOLS, tool_choice="none",
                  response_format={"type": "json_schema", "json_schema": {"name": "chat_response", "schema": schema, "strict": False}})
        m = UNIMPLEMENTED_RE.search(r5.get("error", "")) if not r5["ok"] else None
        if not m:
            break
        removed |= {k.strip().strip('"') for k in m.group(1).split(",") if k.strip()}
    r5["removed_schema_keys"] = sorted(removed)
    ok5, note5 = check_json(r5.get("content")) if r5["ok"] else (False, f"HTTP {r5.get('status')}: {r5.get('error', '')[:100]}")
    rec("json_schema", r5, ok5, note5 + (f" · çıkarılan anahtarlar: {sorted(removed)}" if removed else ""))
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--models", nargs="*", default=TEACHERS)
    parser.add_argument("--include-judge", action="store_true")
    args = parser.parse_args()
    models = args.models + ([JUDGE] if args.include_judge else [])

    load_dotenv(ROOT / ".env")
    if not os.getenv("EVREN_API_KEY"):
        sys.exit("EVREN_API_KEY .env içinde bulunamadı.")
    client = OpenAI(api_key=os.environ["EVREN_API_KEY"], base_url=os.getenv("EVREN_BASE_URL"), timeout=180)

    p = load_prompt(PROMPT_PATH)
    system = p["SYSTEM"].replace("{{context_block}}", context_block()) + "\n\n" + p["TEACHER_NOTES"].replace("{{few_shot}}", "").strip()

    out_path = ROOT / "eval" / "runs" / f"tool_support_{dt.datetime.now():%Y%m%d_%H%M}.jsonl"
    results = []
    for model in models:
        print(f"\n== {model}")
        results += run_model(client, model, system)
    out_path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in results) + "\n", encoding="utf-8")

    print("\n=== ÖZET (geçen test / 5) ===")
    for model in models:
        rows = [r for r in results if r["model"] == model]
        lat = [r["latency_s"] for r in rows if r.get("ok")]
        print(f"{model:22} {sum(r['passed'] for r in rows)}/5 | ort. süre {sum(lat)/max(len(lat),1):.1f} sn | "
              f"reasoning alanı: {any(r.get('has_reasoning_field') for r in rows)} | "
              f"think etiketi içerikte: {any(r.get('think_tags_in_content') for r in rows)}")
    last = next((r for r in reversed(results) if r.get("ratelimit_headers")), None)
    if last:
        print("\nKota başlıkları (son çağrı):")
        for k, v in sorted(last["ratelimit_headers"].items()):
            print(f"  {k}: {v}")
    print(f"\nHam kayıt: {out_path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
