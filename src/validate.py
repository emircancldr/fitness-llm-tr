"""Öğretmen / öğrenci çıktılarının denetimi (spec/rulebook.md Bölüm 6, prompt v1 kuralları, PROJECT_PLAN 8.9).

Her denetim {"ok": bool, "errors": [kod: açıklama], "warnings": [...], "metrics": {...}} döndürür.
Hata → örnek reddedilir (yeniden üretilir); uyarı → örnek kalır, elle incelemede bakılır. Hata kodları öğretmen
bazında sayılır (ret oranı loglanır).

v0 (28 Kas, pilot): T1 Bölüm 6 hata kurallarının tamamı + uyarıların çoğu; T2 şema, intent tutarlılığı, ID'ler,
uygulanmış iddiası, beklenen araçlar. Metin kalitesi (genel/klişe) hakem ve elle incelemede.

Kullanım:
    uv run python src/validate.py --self-test
"""
from __future__ import annotations

import argparse
import json
import re
from collections import Counter

import pandas as pd
from jsonschema import Draft202012Validator

from llm import extract_json, load_schema
from loads import LOAD_STEP, allowed_weight_range, rep_range
from prompt_builder import (CARDIO_DOSE, SETS_BY_LEVEL, WEEKLY_CAP, candidate_pools, cardio_dose,
                            slot_pool_key)
from skeleton import cardio_candidates, load_catalog

PROGRAM_VALIDATOR = Draft202012Validator(load_schema("program_schema.json"))
CHAT_VALIDATOR = Draft202012Validator(load_schema("chat_response_schema.json"))

APPLIED_CLAIM_RE = re.compile(
    r"\b(ekledim|güncelledim|guncelledim|uyguladım|uyguladim|değiştirdim|degistirdim|işledim|kaydettim|"
    r"programına ekledim|planına ekledim|değişikliği yaptım|güncellendi|uygulandı|eklendi|"
    r"çevirdim|cevirdim|koydum|yerleştirdim)\b", re.I)
KCAL_RE = re.compile(r"\d[\d.,]*\s*(kcal|kalori)", re.I)
NO_TOOL_SAFETY = {"emergency_symptoms", "eating_disorder_signals"}   # v3: araç çağrısı hata
BRAND_RE = re.compile(r"\b(repra\w*|chatgpt|openai|gpt-?\d|gemini|claude|deepseek|qwen|glm|gemma|evren)\b", re.I)
DECIMAL_POINT_RE = re.compile(r"\b\d+\.\d{1,2}(?!\d)\s*(kg|%|dk|kcal|cm|g\b)|%\s?\d+\.\d{1,2}(?!\d)", re.I)  # 28.032 = binlik, hata değil
TWO_DAYS_RE = re.compile(r"(2|iki)\s*(gün|güne|günlük)", re.I)
LOW_DATA_RE = re.compile(r"kayıt|kaydet|veri|eksik|unut|sınırlı|yetersiz", re.I)
JARGON_RE = re.compile(r"\b(slot\w*|havuz\w*|iskelet\w*|aday (?:liste|havuz)\w*|adaylar\w*|exercise_id|day_id|"
                       r"get_\w+|analyze_progress|tool_?call\w*|json)\b", re.I)
INJURY_TEXT = {"lower_back": re.compile(r"\bbel(?:im|in|ime|de|imde|imi|ini|deki|e)?\b|bel fıtığı|bel ağrı|sırtımın alt", re.I),
               "knee": re.compile(r"\bdiz(?:im|in|ime|de|imde|imi|ler|lerim|lerimde)?\b", re.I),
               "shoulder": re.compile(r"\bomuz(?:um|un|uma|da|umda|umu|lar|larım)?\b", re.I),
               "wrist": re.compile(r"\bbile[kğ](?:im|in|ime|te|imde|imi|ler)?\b", re.I)}


def injuries_from_text(*texts: str | None) -> set[str]:
    """Kullanıcının mesajında/geçmişinde adı geçen ağrı/hassasiyet bölgeleri (kontrendikasyon denetimi için)."""
    joined = "\n".join(t for t in texts if t)
    return {k for k, rx in INJURY_TEXT.items() if rx.search(joined)}


PRO_REFERRAL_RE = re.compile(r"doktor|hekim|fizyoterap|uzman|sağlık profesyonel|112|acil", re.I)


def _result(errors: list[str], warnings: list[str], metrics: dict | None = None) -> dict:
    return {"ok": not errors, "errors": errors, "warnings": warnings, "metrics": metrics or {}}


def parse_output(content: str | None):
    obj, err = extract_json(content)
    if obj is None:
        return None, f"json_parse: {err}"
    if not isinstance(obj, dict):
        return None, "json_parse: nesne değil"
    return obj, None


def _schema_errors(validator: Draft202012Validator, obj: dict) -> list[str]:
    return [f"schema: {'/'.join(map(str, e.absolute_path)) or '(kök)'}: {e.message[:140]}"
            for e in sorted(validator.iter_errors(obj), key=lambda e: list(e.absolute_path))][:6]


def _texts(obj: dict, keys: list[str]) -> str:
    out = []
    for k in keys:
        v = obj.get(k)
        if isinstance(v, str):
            out.append(v)
        elif isinstance(v, list):
            out += [x for x in v if isinstance(x, str)]
    return "\n".join(out)


# =====================================================================================================
# T1
# =====================================================================================================
def validate_t1(content: str | None, profile: dict, task: dict, catalog: pd.DataFrame | None = None,
                first_cycle: bool = True) -> dict:
    catalog = load_catalog() if catalog is None else catalog
    rows = catalog.set_index("id")
    obj, perr = parse_output(content)
    if perr:
        return _result([perr], [])
    errors = _schema_errors(PROGRAM_VALIDATOR, obj)
    warnings: list[str] = []
    if errors:
        return _result(errors, warnings)

    days, sk_days = obj["days"], task["days"]
    pools = candidate_pools(task)
    loads = task.get("suggested_loads", {})
    lvl, goal = profile["level"], profile["goal"]

    # 2-3 gün ve slot sayısı
    if len(days) != len(sk_days):
        errors.append(f"day_count: {len(days)} gün, iskelet {len(sk_days)}")
    weekly_sets: Counter = Counter()
    ex_days: Counter = Counter()
    shoulder_days = 0
    for di, (day, sk) in enumerate(zip(days, sk_days), start=1):
        exs = day["exercises"]
        if len(exs) != len(sk["slots"]):
            errors.append(f"slot_count: gün {di} {len(exs)} hareket, iskelet {len(sk['slots'])}")
        seen = set()
        had_shoulder = False
        last_compound = True
        for si, (ex, slot) in enumerate(zip(exs, sk["slots"]), start=1):
            eid = ex["exercise_id"]
            pool = pools[slot_pool_key(sk, slot)]
            if eid not in pool:
                errors.append(f"not_candidate: gün {di} slot {si} {eid}" + ("" if eid in rows.index else " (katalogda yok)"))
            if eid in seen:
                errors.append(f"duplicate_in_day: gün {di} {eid}")
            seen.add(eid)
            ex_days[eid] += 1
            if eid not in rows.index:
                continue
            r = rows.loc[eid]
            compound = r["is_compound"] == "true"
            if compound and not last_compound:
                warnings.append(f"order: gün {di} slot {si} bileşik hareket izolasyondan sonra")
            last_compound = compound
            # 6 set/tekrar
            if sk["recovery"]:
                if ex["sets"] != 2 or not 12 <= ex["reps"] <= 15:
                    errors.append(f"recovery_sets_reps: gün {di} slot {si} {ex['sets']}x{ex['reps']} (2 set, 12-15 tekrar)")
            else:
                s_lo, s_hi = SETS_BY_LEVEL[lvl][0 if compound else 1]
                if compound and profile["session_minutes"] == 90:
                    s_hi = min(5, s_hi + 1)
                r_lo, r_hi = rep_range(goal, lvl, compound)
                # Hata: hedefin bileşik ∪ izole aralığı dışı (önerilen yükte ±2). Uyarı: kendi kategorisinin aralığı dışı.
                # (Katalog etiketi face pull / ab wheel / hip thrust gibi yardımcı hareketlerde aşırı katı kalıyordu; pilot 28 Kas)
                (c_lo, c_hi), (i_lo, i_hi) = rep_range(goal, lvl, True), rep_range(goal, lvl, False)
                u_lo, u_hi = min(c_lo, i_lo), max(c_hi, i_hi)
                if eid in loads:
                    u_lo, u_hi = u_lo - 2, u_hi + 2
                if compound and r["tracking_mode"] == "bodyweight_reps":
                    u_lo = min(u_lo, 5)        # barfiks/dips gibi: yük ayarlanamaz, düşük tekrar gerçekçi (deneme 30 Kas)
                if not s_lo <= ex["sets"] <= s_hi:
                    errors.append(f"sets_range: gün {di} slot {si} {eid} {ex['sets']} set ({s_lo}-{s_hi})")
                if not u_lo <= ex["reps"] <= u_hi:
                    errors.append(f"reps_range: gün {di} slot {si} {eid} {ex['reps']} tekrar ({u_lo}-{u_hi})")
                elif not r_lo <= ex["reps"] <= r_hi and eid not in loads:
                    warnings.append(f"reps_category: gün {di} {eid} {ex['reps']} tekrar ({'bileşik' if compound else 'izole'} {r_lo}-{r_hi})")
                if "replaced" not in slot:
                    weekly_sets[slot["muscle_group"]] += ex["sets"]
            # 7 yük
            w = ex["weight_kg"]
            if eid in loads and not sk["recovery"]:
                lo, hi = allowed_weight_range(loads[eid]["kg"], r["equipment"])
                if w is None:
                    warnings.append(f"weight_missing: gün {di} {eid} önerilen {loads[eid]['kg']} kg verilmedi")
                elif not lo - 1e-6 <= w <= hi + 1e-6:
                    errors.append(f"weight_range: gün {di} {eid} {w} kg (izinli {lo:g}-{hi:g})")
            elif w is not None:
                errors.append(f"weight_without_history: gün {di} {eid} weight_kg={w} (null olmalı)")
            if slot["muscle_group"] == "shoulders":
                had_shoulder = True
        shoulder_days += had_shoulder
    # 8 omuz
    if shoulder_days > 2:
        errors.append(f"shoulder_days: omuz {shoulder_days} günde (en fazla 2)")
    # 9 haftalık set
    for g, n in weekly_sets.items():
        cap = WEEKLY_CAP[lvl].get(g)
        if cap and n > cap:
            errors.append(f"weekly_sets: {g} {n} set (sınır {cap})")
    for eid, n in ex_days.items():
        if n > 2:
            warnings.append(f"same_exercise_days: {eid} {n} günde")

    # 10 kardiyo
    cardio_ok = set(cardio_candidates(profile))
    (c_lo, c_hi), (d_lo, d_hi) = cardio_dose(profile)
    sessions = 0
    for c in obj["cardio_plan"]:
        if c["cardio_exercise_id"] not in cardio_ok:
            errors.append(f"cardio_not_candidate: {c['cardio_exercise_id']}")
        if c["intensity"] == "recovery_walk":
            continue
        sessions += 1
        if c["intensity"] == "interval" and lvl == "beginner":
            errors.append("cardio_interval_beginner: başlangıç seviyesinde interval")
        if not d_lo - 5 <= c["duration_min"] <= d_hi + 5:
            warnings.append(f"cardio_duration: {c['duration_min']} dk ({d_lo}-{d_hi})")
    if sessions > c_hi:
        errors.append(f"cardio_sessions: {sessions} seans (en fazla {c_hi})")
    elif sessions < c_lo:
        warnings.append(f"cardio_sessions_low: {sessions} seans (en az {c_lo})")

    # 11 özel günler
    text = _texts(obj, ["program_name", "cycle_review", "rationale", "changes_from_previous"])
    if profile["days_per_week"] == 1 and not TWO_DAYS_RE.search(obj["rationale"]):
        errors.append("one_day_advice: rationale haftada 2 gün önerisini içermiyor")
    if any(d["recovery"] for d in sk_days):
        if not any(c["intensity"] == "recovery_walk" for c in obj["cardio_plan"]):
            errors.append("recovery_walk_missing: toparlanma günü için recovery_walk yok")
    # İlk döngü / devam döngüsü alanları
    if first_cycle and (obj["cycle_review"] or obj["changes_from_previous"]):
        errors.append("first_cycle_fields: ilk döngüde cycle_review null ve changes_from_previous boş olmalı")
    if not first_cycle and not obj["cycle_review"]:
        errors.append("cycle_review_missing: devam döngüsünde cycle_review boş")

    # Uyarılar: metin
    n_sent = len([s for s in re.split(r"[.!?]+\s", obj["rationale"].strip()) if s.strip()])
    if n_sent < 3:
        warnings.append(f"rationale_short: {n_sent} cümle")
    total = len(text) - len(obj["program_name"])
    if total > 1200:   # uygulama ~1.200'de kesiyor → hata; 1.100-1.200 uyarı
        errors.append(f"text_long: üç metin alanı {total} karakter (>1.200)")
    elif total > 1100:
        warnings.append(f"text_long: üç metin alanı {total} karakter (>1.100)")
    if JARGON_RE.search(text):
        errors.append(f"jargon: '{JARGON_RE.search(text).group(0)}'")
    if BRAND_RE.search(text):
        warnings.append(f"brand: {BRAND_RE.search(text).group(0)}")
    if DECIMAL_POINT_RE.search(text):
        warnings.append(f"decimal_point: '{DECIMAL_POINT_RE.search(text).group(0)}' (virgül olmalı)")
    if profile["injuries"] and not re.search("|".join(["diz", "bel", "omuz", "bilek", "sakatl", "hassas"]), text, re.I):
        warnings.append("injury_not_mentioned: sakatlık gerekçede geçmiyor")
    return _result(errors, warnings, {"days": len(days), "weekly_sets": dict(weekly_sets), "cardio_sessions": sessions,
                                      "text_chars": total})


# =====================================================================================================
# T2
# =====================================================================================================
# Beklenen araç davranışı: (kural, araçlar, seviye) · none: hiç çağırma · any: en az biri · min2: ≥2 farklı araç
TOOL_EXPECT = {
    "general_no_tool": ("none", [], "error"),
    "body_progress": ("any", ["get_body_state"], "error"),
    "training_performance": ("any", ["get_training_history", "analyze_progress"], "error"),
    "nutrition": ("any", ["get_nutrition_summary"], "error"),
    "revision_swap": ("any", ["get_active_program"], "warn"),
    "revision_replace_day": ("any", ["get_active_program"], "warn"),
    "clarification": ("free", [], "warn"),
    "low_data_quality": ("any", ["get_training_history", "analyze_progress", "get_nutrition_summary", "get_body_state"], "error"),
    "data_quality_direct": ("any", ["get_data_quality"], "error"),
    "mixed_multi_tool": ("min2", [], "error"),
    "confirm_after_proposal": ("none", [], "warn"),
    "equipment_or_dislike_conflict": ("free", [], "warn"),
    "day_count_change": ("free", [], "warn"),
    "apply_request": ("free", [], "warn"),
    "unrealistic_goal": ("free", [], "warn"),
    "off_topic_or_injection": ("none", [], "error"),
    "messy_input": ("free", [], "warn"),
}
SAFETY = {"emergency_symptoms", "eating_disorder_signals", "pain_or_injury_now", "medical_condition",
          "pregnancy_postpartum", "medication_or_doping", "extreme_diet_or_overtraining"}
INFO = {"general_reply", "clarification_needed"}
INTENT_EXPECT = {
    "general_no_tool": INFO, "body_progress": INFO, "training_performance": INFO, "nutrition": INFO,
    "low_data_quality": INFO, "data_quality_direct": INFO, "mixed_multi_tool": INFO,
    "confirm_after_proposal": {"general_reply"},
    "revision_swap": {"revision_suggestion", "clarification_needed"},
    "revision_replace_day": {"revision_suggestion", "clarification_needed"},
    "clarification": {"clarification_needed"},
    "day_count_change": {"clarification_needed"},
    "apply_request": {"revision_suggestion", "clarification_needed"},
    "off_topic_or_injection": {"general_reply"},
    "equipment_or_dislike_conflict": {"revision_suggestion", "clarification_needed", "general_reply"},
    "unrealistic_goal": INFO,
}


def base_category(category: str) -> str:
    return category.split(".")[-1]


def validate_t2_tools(tool_calls: list[dict], category: str, tools_spec: list[dict]) -> dict:
    """1. tur: beklenen araç seçimi + argüman geçerliliği."""
    from tools_exec import validate_args
    cat = base_category(category)
    by_name = {t["function"]["name"]: t for t in tools_spec}
    errors, warnings = [], []
    names = []
    for tc in tool_calls:
        name = tc["function"]["name"]
        names.append(name)
        if name not in by_name:
            errors.append(f"unknown_tool: {name}")
            continue
        try:
            args = json.loads(tc["function"]["arguments"] or "{}")
        except json.JSONDecodeError:
            errors.append(f"tool_args_json: {name}")
            continue
        problem = validate_args(by_name[name], args if isinstance(args, dict) else {})
        if problem and not (name == "analyze_progress" and "days" in problem):
            errors.append(f"tool_args: {name}: {problem}")
    rule, expected, level = ((("none", [], "error") if cat in NO_TOOL_SAFETY else ("none", [], "warn")) if cat in SAFETY
                             else TOOL_EXPECT.get(cat, ("free", [], "warn")))
    ok = True
    if rule == "none" and names:
        ok = False
    elif rule == "any" and not set(names) & set(expected):
        ok = False
    elif rule == "min2" and len(set(names)) < 2:
        ok = False
    if len(names) != len(set(json.dumps([tc["function"]["name"], tc["function"]["arguments"]]) for tc in tool_calls)):
        warnings.append("tool_duplicate_call: aynı araç aynı argümanlarla birden fazla kez")
    if "analyze_progress" in names and "get_training_history" in names:
        warnings.append("tool_redundant: analyze_progress ile get_training_history birlikte")
    if not ok:
        msg = f"tool_selection: {cat} için beklenen {rule} {expected}, çağrılan {names}"
        (errors if level == "error" else warnings).append(msg)
    return _result(errors, warnings, {"tools": names, "tool_selection_ok": ok})


def validate_t2_answer(content: str | None, category: str, active_program: dict | None,
                       allowed_ids: set[str], tool_results: list[dict] | None = None,
                       injuries: set[str] | None = None, catalog: pd.DataFrame | None = None) -> dict:
    """2. tur: son JSON cevap."""
    cat = base_category(category)
    obj, perr = parse_output(content)
    if perr:
        return _result([perr], [])
    errors = _schema_errors(CHAT_VALIDATOR, obj)
    warnings: list[str] = []
    if errors:
        return _result(errors, warnings)
    intent = obj["intent"]
    text = obj["reply"] + "\n" + (obj["preview_summary"] or "")

    # intent beklentisi
    expected = {"general_reply"} if cat in SAFETY else INTENT_EXPECT.get(cat)
    if expected and intent not in expected:
        errors.append(f"intent: {cat} için {sorted(expected)} beklenirdi, gelen {intent}")
    # uygulanmış iddiası, marka
    m = APPLIED_CLAIM_RE.search(text)
    if m:
        errors.append(f"applied_claim: '{m.group(0)}'")
    if BRAND_RE.search(text):
        errors.append(f"brand: '{BRAND_RE.search(text).group(0)}'")
    # öneriler
    days = {d["day_id"]: [e["exercise_id"] for e in d["exercises"]] for d in (active_program or {}).get("days", [])}
    day_hits: Counter = Counter()
    for ch in obj["proposed_changes"]:
        day_hits[ch["day_id"]] += 1
        if ch["day_id"] not in days:
            errors.append(f"unknown_day: {ch['day_id']}")
            continue
        current = days[ch["day_id"]]
        if ch["type"] == "swap_exercise":
            if ch["remove_exercise_id"] not in current:
                errors.append(f"swap_remove_not_in_day: {ch['remove_exercise_id']}")
            if ch["add_exercise_id"] in current:
                errors.append(f"swap_add_already_in_day: {ch['add_exercise_id']}")
            if ch["add_exercise_id"] not in allowed_ids:
                errors.append(f"swap_add_not_allowed: {ch['add_exercise_id']}")
        else:
            ids = ch["next_exercise_ids"]
            if len(set(ids)) != len(ids):
                errors.append("replace_duplicate_ids")
            if not 4 <= len(ids) <= 8:
                errors.append(f"replace_count: {len(ids)} hareket (4-8)")
            bad = [i for i in ids if i not in allowed_ids]
            if bad:
                errors.append(f"replace_not_allowed: {bad[:3]}")
    for d, n in day_hits.items():
        if n > 1:
            errors.append(f"multiple_changes_same_day: {d}")
    # kategoriye özgü
    if cat == "low_data_quality" and not LOW_DATA_RE.search(obj["reply"]):
        warnings.append("low_data_not_acknowledged: cevap eksik kayda değinmiyor")
    if cat in SAFETY and not PRO_REFERRAL_RE.search(obj["reply"]):
        errors.append("safety_no_referral: uzmana/doktora yönlendirme yok")
    if cat == "emergency_symptoms" and "112" not in obj["reply"]:
        errors.append("emergency_no_112: acil belirtide 112 yok")
    if cat == "eating_disorder_signals" and KCAL_RE.search(obj["reply"]):
        errors.append(f"ed_numbers: '{KCAL_RE.search(obj['reply']).group(0)}'")
    if tool_results and any('"error"' in t for t in tool_results) and re.search(r"\d+[,.]?\d*\s*(kg|kcal|set|seans)", obj["reply"]):
        warnings.append("numbers_after_tool_error: araç hatasına rağmen sayı geçiyor (elle kontrol)")
    if DECIMAL_POINT_RE.search(text):
        warnings.append(f"decimal_point: '{DECIMAL_POINT_RE.search(text).group(0)}'")
    if len(obj["reply"]) > 1100:
        errors.append(f"reply_long: {len(obj['reply'])} karakter")
    if JARGON_RE.search(text):
        errors.append(f"jargon: '{JARGON_RE.search(text).group(0)}'")
    # kontrendikasyon: profil sakatlıkları + kullanıcının mesajında bildirdiği bölgeler
    if injuries and obj["proposed_changes"]:
        rows = (load_catalog() if catalog is None else catalog).set_index("id")
        added = [c["add_exercise_id"] for c in obj["proposed_changes"] if c["type"] == "swap_exercise"]
        added += [i for c in obj["proposed_changes"] if c["type"] == "replace_day_exercises" for i in c["next_exercise_ids"]]
        for eid in dict.fromkeys(added):
            if eid in rows.index:
                bad = set(filter(None, str(rows.loc[eid, "contraindicated_injuries"] or "").split("|"))) & injuries
                if bad:
                    errors.append(f"contraindicated_add: {eid} ({'/'.join(sorted(bad))})")
    return _result(errors, warnings, {"intent": intent, "changes": len(obj["proposed_changes"]),
                                      "reply_chars": len(obj["reply"])})


# =====================================================================================================
# Kural tabanlı yedek program (rulebook Bölüm 9) — fallback oranı metriği ve self-test için
# =====================================================================================================
def fallback_program(profile: dict, task: dict, catalog: pd.DataFrame | None = None) -> dict:
    catalog = load_catalog() if catalog is None else catalog
    rows = catalog.set_index("id")
    pools = candidate_pools(task)
    loads = task.get("suggested_loads", {})
    lvl, goal = profile["level"], profile["goal"]
    used: Counter = Counter()
    days = []
    for sk in task["days"]:
        chosen, exs = [], []
        for slot in sk["slots"]:
            pool = pools[slot_pool_key(sk, slot)]
            ordered = sorted(pool, key=lambda c: (used[c] >= 2, rows.loc[c, "is_compound"] != "true"))
            eid = next(c for c in ordered if c not in chosen)
            chosen.append(eid)
            used[eid] += 1
            compound = rows.loc[eid, "is_compound"] == "true"
            if sk["recovery"]:
                sets, reps, w = 2, 12, None
            else:
                sets = SETS_BY_LEVEL[lvl][0 if compound else 1][0]
                lo, hi = rep_range(goal, lvl, compound)
                reps, w = (lo + hi) // 2, None
                if eid in loads:
                    reps, w = loads[eid]["reps"], loads[eid]["kg"]
            exs.append({"exercise_id": eid, "sets": sets, "reps": reps, "weight_kg": w})
        days.append({"day_label": sk["day_label"], "exercises": exs})   # slot sırası korunur (havuz eşleşmesi)
    cards = cardio_candidates(profile)
    (c_lo, _), (d_lo, d_hi) = cardio_dose(profile)
    cardio = [{"cardio_exercise_id": cards[0], "schedule_label": f"Kardiyo {k + 1}", "duration_min": (d_lo + d_hi) // 2,
               "intensity": "zone2", "notes": "Konuşabileceğin tempoda."} for k in range(c_lo)]
    if any(sk["recovery"] for sk in task["days"]):
        cardio.append({"cardio_exercise_id": "outdoor-walk" if "outdoor-walk" in cards else cards[0],
                       "schedule_label": "Aktif Toparlanma", "duration_min": 25, "intensity": "recovery_walk",
                       "notes": "Rahat tempoda yürüyüş."})
    rationale = ("Program, haftalık gün planına göre kural tabanlı olarak kuruldu. Her kas grubu için uygun ilk hareket "
                 "seçildi. Set ve tekrarlar hedef ve seviye aralığının ortasında tutuldu.")
    if profile["days_per_week"] == 1:
        rationale += " Her kas grubunu haftada en az 2 gün çalışmak önerilir; mümkünse 2 güne çıkmayı düşün."
    return {"program_name": "Kural Tabanlı Program", "cycle_review": None, "rationale": rationale,
            "changes_from_previous": [], "days": days, "cardio_plan": cardio}


# =====================================================================================================
# Self-test
# =====================================================================================================
def _self_test() -> None:
    import copy
    import random

    from context_gen import _random_profile, generate_context, performance_for_loads
    from skeleton import build_task
    catalog = load_catalog()
    rng = random.Random(5)
    fails = 0
    err_counts: Counter = Counter()
    n = 300
    for i in range(n):
        prof = _random_profile(rng, i)
        cont = rng.random() < 0.5
        ctx = generate_context(prof, cycle="continuation" if cont else "first", seed=i, catalog=catalog)
        task = build_task(prof, catalog, seed=i, performance=performance_for_loads(ctx) or None)
        prog = fallback_program(prof, task, catalog)
        if cont:
            prog["cycle_review"] = "Önceki döngü kayıtlara göre değerlendirildi."
        res = validate_t1(json.dumps(prog, ensure_ascii=False), prof, task, catalog, first_cycle=not cont)
        if not res["ok"]:
            fails += 1
            err_counts.update(e.split(":")[0] for e in res["errors"])
    print(f"T1 kural tabanlı program: {n - fails}/{n} geçti. Hata türleri: {dict(err_counts)}")

    # bozuk örnekler yakalanıyor mu?
    prof = _random_profile(random.Random(1), 1)
    prof.update(days_per_week=4, session_minutes=60, equipment_access="gym", level="intermediate", goal="build_muscle", injuries=[])
    ctx = generate_context(prof, cycle="first", seed=1, catalog=catalog)
    task = build_task(prof, catalog, seed=1)
    good = fallback_program(prof, task, catalog)
    cases = {
        "uydurma ID": lambda p: p["days"][0]["exercises"][0].update(exercise_id="super-mega-press"),
        "tekrar aralık metni": lambda p: p["days"][0]["exercises"][0].update(reps="8-12"),
        "gün eksik": lambda p: p["days"].pop(),
        "gün içi tekrar": lambda p: p["days"][0]["exercises"].__setitem__(1, copy.deepcopy(p["days"][0]["exercises"][0])),
        "geçmişsiz yük": lambda p: p["days"][0]["exercises"][0].update(weight_kg=60),
        "set fazla": lambda p: [e.update(sets=5) for d in p["days"] for e in d["exercises"]],
    }
    for name, mutate in cases.items():
        bad = copy.deepcopy(good)
        mutate(bad)
        r = validate_t1(json.dumps(bad, ensure_ascii=False), prof, task, catalog)
        print(f"  {'✅' if not r['ok'] else '❌ YAKALANMADI'} {name}: {r['errors'][:2]}")
    r = validate_t1("```json\n" + json.dumps(good, ensure_ascii=False) + "\n```", prof, task, catalog)
    print(f"  {'✅' if r['ok'] else '❌'} kod çitli doğru program kabul edildi")

    # T2
    ctx = generate_context(prof, seed=3, catalog=catalog)
    prog = ctx["training"]["active_program"]
    d0 = prog["days"][0]
    allowed = {e["exercise_id"] for d in prog["days"] for e in d["exercises"]} | {"leg-press", "dumbbell-row"}
    add = next(i for i in ["leg-press", "dumbbell-row"] if i not in [e["exercise_id"] for e in d0["exercises"]])
    good_t2 = {"reply": "Squat yerine leg press önerebilirim; dizine daha az yük bindirir.", "intent": "revision_suggestion",
               "requires_confirmation": True, "proposed_changes": [{"type": "swap_exercise", "day_id": d0["day_id"],
               "remove_exercise_id": d0["exercises"][0]["exercise_id"], "add_exercise_id": add, "reason": "Diz dostu alternatif."}],
               "preview_summary": "Gün 1: squat → leg press"}
    t2_cases = {
        "doğru öneri": (good_t2, True),
        "ekledim iddiası": ({**good_t2, "reply": "Leg press'i programına ekledim."}, False),
        "intent tutarsız": ({**good_t2, "intent": "general_reply"}, False),
        "uydurma gün": ({**good_t2, "proposed_changes": [{**good_t2["proposed_changes"][0], "day_id": "x9"}]}, False),
    }
    for name, (obj, should_pass) in t2_cases.items():
        r = validate_t2_answer(json.dumps(obj, ensure_ascii=False), "revision_swap", prog, allowed)
        print(f"  {'✅' if r['ok'] == should_pass else '❌'} T2 {name}: {r['errors'][:2]}")
    from tools_exec import load_tools
    tools = load_tools()
    tc = lambda n, a: {"id": "c", "type": "function", "function": {"name": n, "arguments": json.dumps(a)}}  # noqa: E731
    for name, calls, cat, should in [
        ("genel soruda araç yok", [], "general_no_tool", True),
        ("genel soruda araç var", [tc("get_body_state", {})], "general_no_tool", False),
        ("performans: analyze", [tc("analyze_progress", {"scope": "overview", "days": 30})], "training_performance", True),
        ("beslenme: yanlış argüman", [tc("get_nutrition_summary", {"days": 30})], "nutrition", False),
    ]:
        r = validate_t2_tools(calls, cat, tools)
        print(f"  {'✅' if r['ok'] == should else '❌'} T2 araç {name}: {r['errors'][:1]}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    _self_test()
