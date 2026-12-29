"""Model karşılaştırma demosu: aynı profil ve aynı soru, seçilen modele sorulur.

Değerlendirmedeki (src/eval_run.py) prompt, araç ve denetim kodunun aynısı kullanılır.
Eğitilmiş ve eğitimsiz Gemma 4 E4B LM Studio'dan (localhost:1234), GPT-4.1 mini OpenAI API'sinden cevap verir.

Hazır profiller test setinden alındı (eğitimde görülmedi); geçmişleri kendi tohumlarıyla yeniden üretilir.
Sıfırdan profilde geçmiş yoktur: model yeni bir kullanıcıyla konuşur.
Cevap metni yerel ses servisiyle (tts/tts_server.py, localhost:8000) ya da gpt-4o-mini-tts ile dinlenebilir.
Her cevap ve ses demo/kayit/ altına yazılır; canlı çağrı başarısız olursa aynı sorunun kaydı gösterilir (recording.py).

Kullanım: uv run python demo/app.py               →   http://localhost:7860
          uv run python demo/app.py --kayittan    →   hiç canlı çağrı yapmaz, yalnız kayıtları gösterir
"""
import argparse
import json
import os
import sys
import time
from datetime import date
from functools import cache
from pathlib import Path

import jsonschema
import pandas as pd
import uvicorn
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import Response
from fastapi.staticfiles import StaticFiles
from openai import OpenAI, OpenAIError, Timeout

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

import pricing  # noqa: E402
import recording  # noqa: E402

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
app.state.replay = False  # --kayittan


@cache
def client(provider: str):
    try:
        made = make_client(provider)
    except SystemExit as e:  # make_client anahtar yoksa programı kapatmak ister; demo açık kalmalı
        raise HTTPException(503, str(e)) from e
    # Bağlantı takılırsa dakikalarca beklemesin, kayda düşsün. Yerel modelin süresi olduğu gibi kalır.
    return made.with_options(timeout=Timeout(60, connect=5), max_retries=1) if provider == "openai" else made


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


def apply_change(program: dict, change: dict) -> dict:
    """Kullanıcının onayladığı öneriyi aktif programa işler. Yeni harekette kilo yoktur."""
    def new(eid, old=None):
        return {"exercise_id": eid, "name": NAMES[eid], "muscle_group": GROUPS[eid],
                "sets": old["sets"] if old else 3, "reps": old["reps"] if old else 10}
    days = []
    for d in program["days"]:
        if d["day_id"] == change["day_id"]:
            old = {e["exercise_id"]: e for e in d["exercises"]}
            if change["type"] == "swap_exercise":
                rows = [new(change["add_exercise_id"], e) if e["exercise_id"] == change["remove_exercise_id"] else e
                        for e in d["exercises"]]
            else:
                rows = [old.get(i) or new(i) for i in change["next_exercise_ids"]]
            d = {**d, "exercises": rows}
        days.append(d)
    return {**program, "days": days}


def live_or_recorded(key: list, context: dict | None, live, missing: str) -> tuple[dict, bytes | None]:
    """`live()` → (veri, ses). Başarılıysa kaydeder; sunucu tarafında hata olursa aynı anahtarın kaydını döndürür."""
    error = HTTPException(404, missing)
    if not app.state.replay:
        try:
            data, audio = live()
        except Exception as e:
            if isinstance(e, HTTPException) and e.status_code < 500:
                raise
            error = e
            print(f"Canlı çağrı olmadı, kayda bakılıyor: {getattr(e, 'detail', repr(e))}", flush=True)
        else:
            try:
                recording.save(key, context, data, audio)
            except OSError as e:  # kayıt yazılamazsa cevap yine gösterilir
                print(f"❌ Kayıt yazılamadı: {e}", flush=True)
            return data, audio
    found = recording.find(key, context)
    if not found:
        raise error
    return found


def priced(data: dict, provider: str) -> dict:
    """Maliyet kaydedilmez, her seferinde ölçümden hesaplanır: fiyat dosyası değişirse kayıtlar da yeni fiyatı gösterir."""
    return {**{k: v for k, v in data.items() if k != "calls"}, "cost": pricing.answer_cost(data["calls"], provider)}


def result(out: dict) -> dict:
    last = out["calls"][-1]
    if not last["ok"]:
        raise HTTPException(502, f"Model cevap vermedi ({last['error']})")
    return {"ok": out["validation"]["ok"], "errors": out["validation"]["errors"],
            "seconds": round(sum(c["total_s"] for c in out["calls"]), 1),
            "json": extract_json(last["content"])[0], "raw": last["content"],
            "calls": [{"total_s": c["total_s"], "usage": c.get("usage")} for c in out["calls"]]}


@app.get("/api/setup")
def setup():
    profiles = []
    for p in PROFILES.values():
        ctx, _ = context(p["profile"], p["id"])
        profiles.append({"id": p["id"], "label": p["label"], "profile": p["profile"],
                         "history": cycle_block(ctx, CATALOG), "active_program": ctx["training"]["active_program"]})
    labels = {"goal": GOAL_TR, "level": LEVEL_TR, "access": ACCESS_TR, "items": ITEM_TR, "injury": INJURY_TR,
              "area": AREA_TR, "cardio": CARDIO_PREF_TR, "stress": STRESS_TR}
    return {"profiles": profiles, "names": {**NAMES, **CARDIO_NAMES}, "labels": labels, "cost": pricing.setup()}


@app.post("/api/program")
def program(req: dict):
    model, base = SETTINGS[req["model"]], req.get("base")
    profile = complete(req["profile"], base)

    def live():
        ctx, spec = context(profile, base)
        task = build_task(profile, CATALOG, seed=spec["seed"], performance=loads_input(ctx, spec["quality"]))
        messages = build_t1(profile, ctx, task, CATALOG)["student_messages"]
        out = run_t1(client(model["provider"]), model, {"messages": messages}, {"spec": spec, "task": task}, CATALOG)
        r = result(out)
        return {**r, "active_program": active_program(r["json"]) if r["ok"] else None}, None

    data, _ = live_or_recorded(["program", req["model"], base, profile], None, live, "Bu profil için kayıtlı program yok.")
    return priced(data, model["provider"])


@app.post("/api/apply")
def apply(req: dict):
    try:
        new = apply_change(req["active_program"], req["change"])
    except KeyError as e:
        raise HTTPException(422, f"Katalogda olmayan hareket: {e}") from e
    if new == req["active_program"]:  # gün ya da çıkarılacak hareket programda yok (ör. öneri daha önce uygulandı)
        raise HTTPException(422, "Öneri programda bir şey değiştirmiyor")
    return new


@app.post("/api/chat")
def chat(req: dict):
    model, base = SETTINGS[req["model"]], req.get("base")
    profile = complete(req["profile"], base)
    history, program = req.get("history", []), req.get("active_program")

    def live():
        ctx, spec = context(profile, base)
        if program:
            ctx["training"]["active_program"] = program
        prompt = build_t2(profile, ctx, req["message"], history, catalog=CATALOG, seed=spec["seed"])
        item = {"spec": {**spec, "category": "serbest", "force_variants": NORMAL_TOOLS}, "ctx": ctx, "prompt": prompt,
                "question": {"message": req["message"], "history": history}}
        out = run_t2(client(model["provider"]), model, {"messages": prompt["student_messages"]}, item, TOOLS)
        calls = out["calls"][0].get("tool_calls") or []
        return {**result(out), "tools": [{"name": c["function"]["name"], "arguments": c["function"]["arguments"]}
                                         for c in calls]}, None

    data, _ = live_or_recorded(["chat", req["model"], base, profile, recording.words(req["message"])],
                               {"history": history, "days": program["days"] if program else None}, live,
                               "Bu sorunun kaydı yok. Kayıttan modunda yalnız kaydedilmiş sorular cevaplanır.")
    return priced(data, model["provider"])


@app.post("/api/speech")
def speech(req: dict):
    engine, text = req["engine"], req["text"]
    model, voice, speed = VOICES[engine]

    def live():
        t0 = time.perf_counter()
        try:
            audio = speech_client(engine).audio.speech.create(model=model, voice=voice, input=text, speed=speed).content
        except OpenAIError as e:
            raise HTTPException(502, f"Ses üretilemedi ({type(e).__name__})") from e
        return {"seconds": time.perf_counter() - t0}, audio

    data, audio = live_or_recorded(["speech", engine, text], None, live, "Bu sesin kaydı yok.")
    tl = pricing.cloud_speech_tl(len(text)) if engine == "openai" else dict.fromkeys(pricing.PERIODS, pricing.local_tl(data["seconds"]))
    return Response(audio, media_type="audio/mpeg",
                    headers={"X-Seconds": f"{data['seconds']:.2f}", "X-Recorded-At": data.get("recorded_at", ""),
                             **{f"X-Cost-{p}": f"{v:.6f}" for p, v in tl.items()}})


app.mount("/", StaticFiles(directory=HERE / "web" / "dist", html=True))  # derlenmiş arayüz; API yollarından sonra gelmeli


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Model karşılaştırma demosu")
    ap.add_argument("--kayittan", action="store_true", help="canlı çağrı yapma, yalnız demo/kayit/ altındaki kayıtları göster")
    app.state.replay = ap.parse_args().kayittan
    uvicorn.run(app, host="127.0.0.1", port=7860)
