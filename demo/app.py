"""Model karşılaştırma demosu: aynı profil ve aynı soru, seçilen modele sorulur.

Değerlendirmedeki (src/eval_run.py) prompt, araç ve denetim kodunun aynısı kullanılır.
Eğitilmiş ve eğitimsiz Gemma 4 E4B LM Studio'dan (localhost:1234), GPT-4.1 mini OpenAI API'sinden cevap verir.

Hazır profiller test setinden alındı (eğitimde görülmedi); geçmişleri kendi tohumlarıyla yeniden üretilir.
Sıfırdan profilde geçmiş yoktur: model yeni bir kullanıcıyla konuşur.
Cevap metni yerel ses servisiyle (tts/tts_server.py, localhost:8000) ya da gpt-4o-mini-tts ile dinlenebilir.

Kullanım: uv run python demo/app.py   →   http://localhost:7860
"""
import json
import os
import sys
from datetime import date
from functools import cache
from pathlib import Path

import jsonschema
import pandas as pd
import uvicorn
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, Response
from openai import OpenAI, OpenAIError

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from context_gen import data_quality, generate_context  # noqa: E402
from eval_run import MODELS, make_client, run_t1, run_t2  # noqa: E402
from llm import extract_json  # noqa: E402
from pilot import loads_input  # noqa: E402
from prompt_builder import (ACCESS_TR, AREA_TR, CARDIO_PREF_TR, GOAL_TR, INJURY_TR, ITEM_TR, LEVEL_TR,  # noqa: E402
                            STRESS_TR, build_t1, build_t2, cycle_block)
from sampler import AGE_RANGES  # noqa: E402
from skeleton import ALL_EQUIPMENT, CARDIO_PATH, build_task, load_catalog  # noqa: E402
from tools_exec import load_tools  # noqa: E402

HERE = Path(__file__).resolve().parent
CATALOG = load_catalog()
NAMES = CATALOG.set_index("id")["name"].to_dict()
GROUPS = CATALOG.set_index("id")["muscle_group"].to_dict()
CARDIO_NAMES = pd.read_csv(CARDIO_PATH, dtype=str).set_index("id")["name_tr"].to_dict()
TOOLS = load_tools()
SCHEMA = json.loads((ROOT / "spec" / "profile_schema.json").read_text(encoding="utf-8"))
SCHEMA["properties"]["profile_id"].pop("pattern")  # test profillerinin kimliği "t" ile başlar
PROFILES = {p["id"]: p for p in json.loads((HERE / "profiles.json").read_text(encoding="utf-8"))}

# Rapordaki ana karşılaştırmayla aynı ayar: JSON modu GPT'de ve eğitimsiz modelde açık, eğitilmiş modelde kapalı.
SETTINGS = {"trained": MODELS["trained"], "base": {**MODELS["base"], "json": True},
            "gpt41mini": {**MODELS["gpt41mini"], "json": True}}
# Demoda araçlar her zaman gerçek veriyi döndürür (eğitimdeki boş ve hatalı sonuç örnekleri yok).
NORMAL_TOOLS = {d: "normal" for d in ("body", "training", "nutrition", "program", "quality")}
# Ses ayarları değerlendirmedekiyle aynı (model, ses, hız). Bulut sesinin ton cümleleri uygulamaya özel olduğu için yok.
VOICES = {"yazgi": ("yazgi-tts-1", "yazgi-female-01", 1.0), "openai": ("gpt-4o-mini-tts", "alloy", 1.2)}
OPTIONAL = {"target_weight_kg": None, "body_composition": None, "available_days": [], "preferred_exercise_ids": [],
            "disliked_exercise_ids": [], "cardio_preference": None, "sleep_hours": None, "stress_level": None,
            "water_liters": None, "motivation": None, "training_history": None, "nutrition_notes": None,
            "diet_restrictions": None, "supplements": None, "lifestyle_notes": None, "text_style": "clean",
            "category_tags": []}

app = FastAPI()


@cache
def client(provider: str):
    return make_client(provider)


@cache
def speech_client(engine: str):
    if engine == "openai":
        return client("openai")
    load_dotenv(ROOT / ".env")  # ses servisi OpenAI ile aynı biçimde çağrılır, yalnız adres farklı
    return OpenAI(base_url=os.getenv("TTS_BASE_URL", "http://localhost:8000/v1"),
                  api_key=os.getenv("TTS_TOKEN") or "yerel", max_retries=0)


def complete(form: dict, base: str | None) -> dict:
    """Görüşme cevaplarını şemanın beklediği tam profile çevirir. Hazır profilde formda olmayan alanlar korunur."""
    p = {**OPTIONAL, "profile_id": "demo", **(PROFILES[base]["profile"] if base else {}), **form}
    p["age_group"] = next((g for g, (lo, hi) in AGE_RANGES.items() if lo <= p["age"] <= hi), None)
    if p["equipment_access"] in ("gym", "both"):
        p["equipment_items"] = list(ALL_EQUIPMENT)
    if len(p["available_days"]) != p["days_per_week"]:  # gün sayısı görüşmede değiştiyse eski günler geçersiz
        p["available_days"] = []
    try:
        jsonschema.validate(p, SCHEMA)
    except jsonschema.ValidationError as e:
        raise HTTPException(422, f"Profil geçersiz: {e.message}")
    return p


def context(profile: dict, base: str | None) -> tuple[dict, dict]:
    """Kullanıcının bağlamı ve değerlendirmedeki biçimiyle örnek tanımı (spec)."""
    if base:
        row = PROFILES[base]
        ctx = generate_context(row["profile"], cycle=row["cycle"], pattern=row["pattern"], quality=row["quality"],
                               has_active_program=row["has_active_program"], seed=row["seed"], catalog=CATALOG,
                               with_feedback=None)
        ctx["athlete"].update({k: profile[k] for k in ctx["athlete"]})  # görüşmede değiştirilen cevaplar
        return ctx, {**row, "profile": profile}
    today = date.today()
    ctx = generate_context(profile, cycle="first", seed=0, catalog=CATALOG, today=today)
    # Yeni kullanıcının ölçüm kaydı yok: kilo profilden gelir.
    ctx["body"].update(measurements=[], current_weight_source="profile", current_weight_measured_at=None)
    ctx["data_quality"] = data_quality(profile, [], ctx["body"], ctx["nutrition"], today, None)
    return ctx, {"cycle": "first", "quality": None, "seed": 0, "profile": profile}


def active_program(program: dict) -> dict:
    """Demoda oluşturulan programı (program_schema biçimi) araçların okuduğu aktif program biçimine çevirir."""
    days = [{"day_id": f"d{i}", "day_label": d["day_label"], "recovery": "Toparlanma" in d["day_label"],
             "exercises": [{**e, "name": NAMES[e["exercise_id"]], "muscle_group": GROUPS[e["exercise_id"]]}
                           for e in d["exercises"]]}
            for i, d in enumerate(program["days"], start=1)]
    return {"name": program["program_name"], "created_at": date.today().isoformat(), "cycle_number": 1, "days": days}


def result(out: dict) -> dict:
    last = out["calls"][-1]
    if not last["ok"]:
        raise HTTPException(502, f"Model cevap vermedi ({last['error']})")
    return {"ok": out["validation"]["ok"], "errors": out["validation"]["errors"],
            "seconds": round(sum(c["total_s"] for c in out["calls"]), 1),
            "json": extract_json(last["content"])[0], "raw": last["content"]}


@app.get("/")
def index():
    return FileResponse(HERE / "index.html")


@app.get("/api/setup")
def setup():
    profiles = []
    for p in PROFILES.values():
        ctx, _ = context(p["profile"], p["id"])
        profiles.append({"id": p["id"], "label": p["label"], "profile": p["profile"],
                         "history": cycle_block(ctx, CATALOG)})
    labels = {"goal": GOAL_TR, "level": LEVEL_TR, "access": ACCESS_TR, "items": ITEM_TR, "injury": INJURY_TR,
              "area": AREA_TR, "cardio": CARDIO_PREF_TR, "stress": STRESS_TR}
    return {"profiles": profiles, "names": {**NAMES, **CARDIO_NAMES}, "labels": labels}


@app.post("/api/program")
def program(req: dict):
    model = SETTINGS[req["model"]]
    profile = complete(req["profile"], req.get("base"))
    ctx, spec = context(profile, req.get("base"))
    task = build_task(profile, CATALOG, seed=spec["seed"], performance=loads_input(ctx, spec["quality"]))
    messages = build_t1(profile, ctx, task, CATALOG)["student_messages"]
    out = run_t1(client(model["provider"]), model, {"messages": messages}, {"spec": spec, "task": task}, CATALOG)
    return result(out)


@app.post("/api/chat")
def chat(req: dict):
    model = SETTINGS[req["model"]]
    profile = complete(req["profile"], req.get("base"))
    ctx, spec = context(profile, req.get("base"))
    if req.get("program"):
        ctx["training"]["active_program"] = active_program(req["program"])
    history = req.get("history", [])
    prompt = build_t2(profile, ctx, req["message"], history, catalog=CATALOG, seed=spec["seed"])
    item = {"spec": {**spec, "category": "serbest", "force_variants": NORMAL_TOOLS}, "ctx": ctx, "prompt": prompt,
            "question": {"message": req["message"], "history": history}}
    out = run_t2(client(model["provider"]), model, {"messages": prompt["student_messages"]}, item, TOOLS)
    calls = out["calls"][0].get("tool_calls") or []
    return {**result(out), "tools": [{"name": c["function"]["name"], "arguments": c["function"]["arguments"]}
                                     for c in calls]}


@app.post("/api/speech")
def speech(req: dict):
    model, voice, speed = VOICES[req["engine"]]
    try:
        audio = speech_client(req["engine"]).audio.speech.create(model=model, voice=voice, input=req["text"], speed=speed)
    except OpenAIError as e:
        raise HTTPException(502, f"Ses üretilemedi ({type(e).__name__})") from e
    return Response(audio.content, media_type="audio/mpeg")


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=7860)
