"""Profil → sentetik kullanıcı bağlamı: aktif/önceki program, antrenman kayıtları, ölçümler, beslenme, veri kalitesi.

Bir fitness uygulamasının kişisel bağlamının nötr ikizi. Bütün sayılar tek bir simülasyondan türetilir:
  1. Gün gün "gerçekte yapılan" antrenmanlar simüle edilir (desen: ilerleyen / durağan / düşen-düşük uyum / karışık).
  2. Bunların bir kısmı "kaydedilir" (veri kalitesi: good / partial / poor).
  3. Özetler (haftalık toplamlar, egzersiz performansı, trend, gözlenen uyum) YALNIZ kayıtlardan hesaplanır.
Böylece düşük veri kalitesinde "kayıt yok ≠ yapılmadı" durumu doğal olarak oluşur ve sayılar birbiriyle çelişmez.

Kullananlar: tools_exec.py (araç sonuçları bu bağlamdan), prompt oluşturucu (T1 döngü bloğu, T2 context_block),
skeleton.build_task(performance=performance_for_loads(ctx)). `meta` alanı gizli doğrudur, modele gitmez.

Kullanım:
    uv run python src/context_gen.py --demo [--pattern plateau] [--quality poor]
    uv run python src/context_gen.py --check 300     # rastgele profillerle hata ve dağılım taraması
"""
from __future__ import annotations

import argparse
import json
import random
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

from loads import LOAD_STEP, e1rm, rep_range, round_to_step, target_reps
from skeleton import STAPLES, build_task, load_catalog

GENERATOR_VERSION = "context_gen v1"
ROOT = Path(__file__).resolve().parents[1]

SIM_DAYS = 70            # simülasyon penceresi (10 hafta): trend (28+28 gün) ve analyze_progress (30+30 gün) için
PROGRAM_MAX_AGE = 56     # aktif programın en fazla yaşı (gün)
RECENT_DAYS = 42         # "son antrenmanlar" ve antrenman veri kalitesi penceresi
MEASURE_DAYS = 90        # ölçüm penceresi
MAX_RECENT_SESSIONS = 8
MAX_PERFORMANCE_ROWS = 24
MAX_MEASUREMENTS = 8

PATTERNS = ["progressing", "plateau", "declining_or_low_adherence", "mixed"]
QUALITIES = ["good", "partial", "poor"]
LEVELS_ORDER = ["poor", "partial", "good"]

WEEKDAYS_TR = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]
DEFAULT_WEEKDAYS = {1: [2], 2: [0, 3], 3: [0, 2, 4], 4: [0, 1, 3, 4], 5: [0, 1, 2, 4, 5],
                    6: [0, 1, 2, 3, 4, 5], 7: [0, 1, 2, 3, 4, 5, 6]}

# --- Desen parametreleri ----------------------------------------------------------------------------
# adherence: planlanan seansların gerçekte yapılma oranı · gain: haftalık e1RM değişimi (orta seviye için)
PATTERN_PARAMS = {
    "progressing": {"adherence": (0.85, 1.0), "gain": (0.012, 0.025)},
    "plateau": {"adherence": (0.70, 0.95), "gain": (-0.003, 0.003)},
    "declining_or_low_adherence": {"adherence": (0.35, 0.65), "gain": (-0.02, -0.004)},
    "mixed": {"adherence": (0.65, 0.90), "gain": None},   # egzersiz başına başka bir desenin kazancı
}
LEVEL_GAIN = {"beginner": 1.6, "intermediate": 1.0, "advanced": 0.5}

# Kilo değişimi (kg/hafta): hedef × desen
WEIGHT_RATE = {
    "lose_weight": {"progressing": (-0.8, -0.35), "plateau": (-0.1, 0.1), "declining_or_low_adherence": (0.1, 0.4),
                    "mixed": (-0.35, 0.0)},
    "build_muscle": {"progressing": (0.1, 0.3), "plateau": (-0.05, 0.05), "declining_or_low_adherence": (-0.3, 0.0),
                     "mixed": (0.0, 0.15)},
}
DEFAULT_WEIGHT_RATE = (-0.1, 0.1)

# Veri kalitesi: kayıt oranı (yapılan seansların kaydedilen kısmı), ölçüm sayısı (90 gün), beslenme kayıt günü (14 gün)
QUALITY_PARAMS = {
    "good": {"log_rate": (0.9, 1.0), "measurements": (4, 8), "nutrition_days": (10, 14)},
    "partial": {"log_rate": (0.5, 0.75), "measurements": (2, 3), "nutrition_days": (5, 9)},
    "poor": {"log_rate": (0.1, 0.35), "measurements": (0, 1), "nutrition_days": (0, 4)},
}

# Başlangıç güç tahmini: e1RM ≈ vücut ağırlığı × oran (orta seviye erkek, barbell). (bileşik, izole)
STRENGTH_RATIO = {
    "legs": (1.3, 0.55), "glutes": (1.4, 0.6), "back": (0.9, 0.45), "chest": (0.95, 0.4),
    "shoulders": (0.6, 0.2), "biceps": (0.45, 0.42), "triceps": (0.6, 0.5), "forearms": (0.3, 0.3),
    "core": (0.4, 0.5),
}
EQUIPMENT_FACTOR = {"barbell": 1.0, "smith": 0.95, "ezbar": 0.9, "machine": 1.0, "cable": 0.8,
                    "dumbbell": 0.4, "kettlebell": 0.35}
LEVEL_STRENGTH = {"beginner": 0.6, "intermediate": 1.0, "advanced": 1.35}
# İsimdeki anahtar kelimeye göre düzeltme (ilk eşleşen): hafif/teknik hareketler ve ağır kaldırılanlar
NAME_FACTOR = [("leg press", 1.8), ("shrug", 1.5), ("hip thrust", 1.3), ("jump", 0.3), ("sissy", 0.3),
               ("thruster", 0.5), ("snatch", 0.5), ("clean", 0.6), ("lunge", 0.55), ("split squat", 0.55),
               ("step", 0.45), ("good morning", 0.5), ("pullover", 0.5), ("upright row", 0.6),
               ("overhead squat", 0.5), ("single-leg", 0.5), ("single leg", 0.5), ("one-leg", 0.5)]

GOAL_TR = {"lose_weight": "Yağ Yakımı", "build_muscle": "Kas Gelişimi", "stay_fit": "Formda Kal",
           "strength": "Güç", "endurance": "Dayanıklılık"}
SPLIT_TR = {1: "Tam Vücut", 2: "Tam Vücut", 3: "Tam Vücut", 4: "Alt/Üst", 5: "Karma", 6: "İtiş/Çekiş/Bacak",
            7: "İtiş/Çekiş/Bacak + Toparlanma"}
INJURY_TR = {"knee": "diz", "lower_back": "bel", "shoulder": "omuz", "wrist": "bilek"}

BODY_FAT_BANDS = {  # (erkek, kadın) yağ oranı aralıkları
    "lean_athletic": ((10, 13), (17, 21)), "fit_athletic": ((13, 17), (21, 25)), "average": ((18, 23), (26, 31)),
    "soft_high_fat": ((23, 28), (31, 36)), "high_fat": ((28, 34), (36, 42)),
}


# =====================================================================================================
# Yardımcılar
# =====================================================================================================
def _u(rng: random.Random, lo_hi: tuple[float, float]) -> float:
    return rng.uniform(*lo_hi)


def _pick(rng: random.Random, weights: dict) -> str:
    keys = list(weights)
    return rng.choices(keys, weights=[weights[k] for k in keys])[0]


def _shift_quality(rng: random.Random, quality: str, p: float = 0.25) -> str:
    """Boyutlar arası gerçekçi farklılık: kullanıcı antrenmanı kaydeder ama yemeği kaydetmeyebilir."""
    if rng.random() >= p:
        return quality
    i = LEVELS_ORDER.index(quality)
    return LEVELS_ORDER[max(0, min(2, i + rng.choice([-1, 1])))]


def _iso(d: date | None) -> str | None:
    return d.isoformat() if d else None


def _r1(x: float | None) -> float | None:
    return None if x is None else round(x, 1)


def _is_loaded(row) -> bool:
    return row.tracking_mode == "load_reps" and LOAD_STEP.get(row.equipment) is not None


# =====================================================================================================
# Program
# =====================================================================================================
def build_program(profile: dict, catalog: pd.DataFrame, rng: random.Random, seed: str,
                  created_at: date, cycle_number: int, keep_from: dict | None = None,
                  keep_ratio: float = 0.6) -> dict:
    """skeleton.py aday listelerinden gerçekçi bir program kurar (ilk adaylara ağırlık, gün içi tekrar yok).

    keep_from: bir önceki/sonraki döngünün programı; aynı konumdaki hareket `keep_ratio` olasılıkla korunur
    (gerçek döngülerde ilerleyen hareketler kalır, böylece trend hesabı anlamlı olur).
    """
    task = build_task(profile, catalog, seed=seed)
    rows = catalog.set_index("id")
    used_days: Counter = Counter()
    days = []
    for d_idx, day in enumerate(task["days"], start=1):
        chosen: list[str] = []
        exercises = []
        keep_day = keep_from["days"][d_idx - 1]["exercises"] if keep_from and d_idx <= len(keep_from["days"]) else []
        for s_idx, slot in enumerate(day["slots"]):
            pool = [c for c in slot["candidates"] if c not in chosen]
            if not pool:   # grubun adayları gün içinde tükendi → slot düşer
                continue
            kept = keep_day[s_idx]["exercise_id"] if s_idx < len(keep_day) else None
            if kept and kept not in chosen and keep_day[s_idx]["muscle_group"] == slot["muscle_group"] \
                    and rng.random() < keep_ratio:
                ex_id = kept
            else:
                fresh = [c for c in pool if used_days[c] < 2] or pool
                staples = [c for c in fresh if c in STAPLES]
                if staples and rng.random() < 0.8:   # gerçek programlar çoğunlukla temel hareketlerden oluşur
                    fresh = staples
                weights = [1.0 / (i + 1) for i in range(len(fresh))]
                ex_id = rng.choices(fresh, weights=weights)[0]
            chosen.append(ex_id)
            used_days[ex_id] += 1
            r = rows.loc[ex_id]
            compound = r.is_compound == "true"
            if day["recovery"]:
                sets, reps = 2, rng.choice([12, 15])
            else:
                lo, hi = {"beginner": (2, 3), "intermediate": (3, 4), "advanced": (3, 5 if compound else 4)}[profile["level"]]
                sets = rng.randint(lo, hi)
                r_lo, r_hi = rep_range(profile["goal"], profile["level"], compound)
                reps = max(r_lo, min(r_hi, target_reps(profile["goal"], profile["level"], compound) + rng.choice([-2, 0, 0, 2])))
            exercises.append({"exercise_id": ex_id, "name": r["name"], "muscle_group": slot["muscle_group"],
                              "sets": sets, "reps": reps})
        day_id = f"d{d_idx}-{rng.getrandbits(16):04x}"
        days.append({"day_id": day_id, "day_label": day["day_label"], "recovery": day["recovery"],
                     "exercises": exercises})
    name = f"{GOAL_TR[profile['goal']]} · {profile['days_per_week']} Gün {SPLIT_TR[profile['days_per_week']]}"
    return {"name": name, "created_at": _iso(created_at), "cycle_number": cycle_number, "days": days}


def _apply_recent_change(program: dict, profile: dict, catalog: pd.DataFrame, rng: random.Random,
                         today: date) -> list[dict]:
    """Sohbetle yapılmış ve uygulanmış geçmiş bir değişiklik (aktif programa yansır)."""
    task = build_task(profile, catalog, seed=f"{profile['profile_id']}:change")
    rows = catalog.set_index("id")
    day = rng.choice([d for d in program["days"] if not d["recovery"]])
    i = rng.randrange(len(day["exercises"]))
    old = day["exercises"][i]
    in_day = {e["exercise_id"] for e in day["exercises"]}
    pool = [c for t_day in task["days"] for s in t_day["slots"] if s["muscle_group"] == old["muscle_group"]
            for c in s["candidates"] if c not in in_day]
    if not pool:
        return []
    new_id = rng.choice(pool)
    day["exercises"][i] = {**old, "exercise_id": new_id, "name": rows.loc[new_id]["name"]}
    when = today - timedelta(days=rng.randint(3, 20))
    return [{"date": _iso(when), "day_id": day["day_id"], "day_label": day["day_label"],
             "summary": f"{day['day_label']}: {old['name']} → {rows.loc[new_id]['name']}"}]


# =====================================================================================================
# Antrenman simülasyonu
# =====================================================================================================
def _start_e1rm(row, profile: dict, rng: random.Random) -> float:
    compound = row.is_compound == "true"
    ratio = STRENGTH_RATIO[row.muscle_group][0 if compound else 1]
    factor = EQUIPMENT_FACTOR.get(row.equipment, 0.5) * LEVEL_STRENGTH[profile["level"]]
    name = row["name"].lower()
    factor *= next((f for kw, f in NAME_FACTOR if kw in name), 1.0)
    if profile["gender"] == "female":
        factor *= 0.75 if row.muscle_group in ("legs", "glutes") else 0.6
    if profile["age"] >= 55:
        factor *= 0.8
    elif profile["age"] >= 45:
        factor *= 0.9
    return max(4.0, profile["weight_kg"] * ratio * factor * rng.uniform(0.85, 1.15))


BW_NAME_FACTOR = [("pull-up", 0.5), ("chin-up", 0.5), ("pullup", 0.5), ("muscle", 0.3), ("pistol", 0.35),
                  ("dip", 0.7), ("clap", 0.6), ("nordic", 0.4), ("handstand", 0.3), ("hanging", 0.8)]


def _start_bw_reps(row, profile: dict, rng: random.Random) -> float:
    base = {"beginner": 8, "intermediate": 12, "advanced": 16}[profile["level"]]
    name = row["name"].lower()
    factor = next((f for kw, f in BW_NAME_FACTOR if kw in name), 1.0)
    if factor < 1 and profile["gender"] == "female":
        factor *= 0.6
    return max(2.0, base * factor * rng.uniform(0.8, 1.2))


def _ex_gain(pattern: str, profile: dict, rng: random.Random) -> float:
    if pattern == "mixed":
        pattern = rng.choices(["progressing", "plateau", "declining_or_low_adherence"], [0.4, 0.35, 0.25])[0]
    return _u(rng, PATTERN_PARAMS[pattern]["gain"]) * LEVEL_GAIN[profile["level"]]


def simulate_training(profile: dict, programs: list[tuple[date, dict]], catalog: pd.DataFrame,
                      rng: random.Random, today: date, pattern: str, quality: str) -> tuple[list[dict], dict]:
    """programs: [(başlangıç tarihi, program)] eski → yeni. Dönüş: (kaydedilmiş seanslar, gizli doğru)."""
    rows = catalog.set_index("id")
    weekdays = [WEEKDAYS_TR.index(d) for d in profile.get("available_days") or []] or DEFAULT_WEEKDAYS[profile["days_per_week"]]
    adherence = _u(rng, PATTERN_PARAMS[pattern]["adherence"])
    log_rate = _u(rng, QUALITY_PARAMS[quality]["log_rate"])
    # poor: yarı olasılıkla kullanıcı son 10-25 gündür hiç kayıt girmiyor
    stop_logging_at = today - timedelta(days=rng.randint(10, 25)) if quality == "poor" and rng.random() < 0.5 else None
    sim_start = today - timedelta(days=SIM_DAYS - 1)

    state: dict[str, dict] = {}   # exercise_id → {"e1rm" | "bw_reps", "gain"}
    logged: list[dict] = []
    done = planned = 0
    rotation = {id(p): 0 for _, p in programs}

    for offset in range(SIM_DAYS):
        day = sim_start + timedelta(days=offset)
        if day.weekday() not in weekdays:
            continue
        active = [p for start, p in programs if start <= day]
        if not active:
            continue
        program = active[-1]
        planned += 1
        recent_two_weeks = (today - day).days < 14
        p_do = adherence * (0.6 if pattern == "declining_or_low_adherence" and recent_two_weeks else 1.0)
        # her seans arası durum ilerler (yapılmasa da düşüş/kazanç zamanla), kazanç haftalıktır
        per_session = 1.0 / max(1, profile["days_per_week"])
        for s in state.values():
            s["value"] *= 1 + s["gain"] * per_session * (1.0 if s["done_recently"] else 0.3)
            s["done_recently"] = False
        if rng.random() >= p_do:
            continue
        done += 1
        p_day = program["days"][rotation[id(program)] % len(program["days"])]
        rotation[id(program)] += 1

        session = {"date": _iso(day), "day_id": p_day["day_id"], "day_label": p_day["day_label"],
                   "program_cycle": program["cycle_number"], "exercises": []}
        for ex in p_day["exercises"]:
            r = rows.loc[ex["exercise_id"]]
            loaded = _is_loaded(r)
            if ex["exercise_id"] not in state:
                state[ex["exercise_id"]] = {
                    "value": _start_e1rm(r, profile, rng) if loaded else _start_bw_reps(r, profile, rng),
                    "gain": _ex_gain(pattern, profile, rng), "done_recently": False}
            st = state[ex["exercise_id"]]
            st["done_recently"] = True
            n_sets = max(1, ex["sets"] - (1 if rng.random() < 0.15 else 0))
            sets = []
            for k in range(n_sets):
                if loaded and not p_day["recovery"]:
                    reps = max(3, ex["reps"] + rng.choice([-2, -1, 0, 0, 1]) - (1 if k == n_sets - 1 else 0))
                    weight = round_to_step(st["value"] / (1 + reps / 30) * rng.uniform(0.97, 1.0),
                                           LOAD_STEP[r.equipment])
                    sets.append({"weight_kg": round(weight, 2), "reps": reps})
                else:
                    reps = max(1, round(min(st["value"], 30) + rng.choice([-2, -1, 0, 1]) - k))
                    sets.append({"weight_kg": None, "reps": reps})
            session["exercises"].append({"exercise_id": ex["exercise_id"], "name": r["name"],
                                         "sets": sets, "rpe": round(rng.uniform(6.5, 8.5) * 2) / 2})
        session["duration_min"] = int(profile["session_minutes"] * rng.uniform(0.8, 1.2))

        stopped = stop_logging_at is not None and day >= stop_logging_at
        if not stopped and rng.random() < log_rate:
            logged.append(session)

    truth = {"planned_sessions": planned, "done_sessions": done, "logged_sessions": len(logged),
             "true_adherence": round(done / planned, 2) if planned else None, "log_rate": round(log_rate, 2),
             "stopped_logging_at": _iso(stop_logging_at)}
    return logged, truth


# =====================================================================================================
# Kayıtlardan özetler (yalnız kaydedilen veri)
# =====================================================================================================
def _top_set(ex: dict) -> dict:
    return max(ex["sets"], key=lambda s: ((s["weight_kg"] or 0), s["reps"]))


def _strength_score(ex: dict) -> float:
    top = _top_set(ex)
    return e1rm(top["weight_kg"], top["reps"]) if top["weight_kg"] else float(top["reps"])


def _volume(ex: dict) -> float:
    return sum((s["weight_kg"] or 0) * s["reps"] for s in ex["sets"])


def exercise_performance(sessions: list[dict], today: date) -> list[dict]:
    by_ex: dict[str, list[tuple[date, dict]]] = {}
    for s in sessions:
        for ex in s["exercises"]:
            by_ex.setdefault(ex["exercise_id"], []).append((date.fromisoformat(s["date"]), ex))
    out = []
    for ex_id, items in by_ex.items():
        items.sort(key=lambda t: t[0])
        last_d, last = items[-1]
        recent = [ex for d, ex in items if (today - d).days < 28]
        previous = [ex for d, ex in items if 28 <= (today - d).days < 56]
        if not recent:
            trend = "no_recent_record"
        elif not previous:
            trend = "new"
        else:
            a, b = max(map(_strength_score, recent)), max(map(_strength_score, previous))
            change = (a - b) / b if b else 0
            trend = "up" if change > 0.02 else "down" if change < -0.02 else "stable"
        top = _top_set(last)
        reps = [s["reps"] for s in last["sets"]]
        weights = [s["weight_kg"] for _, ex in items for s in ex["sets"] if s["weight_kg"]]
        out.append({
            "exercise_id": ex_id, "name": last["name"], "sessions": len(items),
            "latest_performed_at": _iso(last_d),
            "latest_top_weight_kg": top["weight_kg"], "latest_top_reps": top["reps"],
            "latest_rep_range": f"{min(reps)}-{max(reps)}" if min(reps) != max(reps) else str(reps[0]),
            "max_weight_kg": max(weights) if weights else None,
            "average_rpe": round(sum(ex["rpe"] for _, ex in items) / len(items), 1),
            "recent_28d_volume_kg": round(sum(map(_volume, recent))),
            "previous_28d_volume_kg": round(sum(map(_volume, previous))),
            "trend": trend,
        })
    out.sort(key=lambda r: (r["latest_performed_at"], r["sessions"]), reverse=True)
    return out[:MAX_PERFORMANCE_ROWS]


def _week_stats(sessions: list[dict], today: date, start_ago: int, end_ago: int) -> dict:
    window = [s for s in sessions if start_ago <= (today - date.fromisoformat(s["date"])).days < end_ago]
    return {"workout_count": len(window),
            "total_sets": sum(len(ex["sets"]) for s in window for ex in s["exercises"]),
            "total_volume_kg": round(sum(_volume(ex) for s in window for ex in s["exercises"]))}


def _expected_sessions(profile: dict, since: date, today: date) -> int:
    weekdays = [WEEKDAYS_TR.index(d) for d in profile.get("available_days") or []] or DEFAULT_WEEKDAYS[profile["days_per_week"]]
    return sum((since + timedelta(days=i)).weekday() in weekdays for i in range((today - since).days + 1))


# =====================================================================================================
# Ölçümler ve beslenme
# =====================================================================================================
def simulate_body(profile: dict, rng: random.Random, today: date, pattern: str, quality: str) -> dict:
    n = rng.randint(*QUALITY_PARAMS[quality]["measurements"])
    rate = _u(rng, WEIGHT_RATE.get(profile["goal"], {}).get(pattern, DEFAULT_WEIGHT_RATE))
    bf_band = BODY_FAT_BANDS.get(profile.get("body_composition"))
    bf_now = _u(rng, bf_band[0 if profile["gender"] == "male" else 1]) if bf_band else None
    has_waist = rng.random() < 0.5
    waist_now = profile["height_cm"] * (0.42 if profile["gender"] == "male" else 0.40) + (bf_now or 20) * 0.6
    h_m = profile["height_cm"] / 100

    # en son ölçüm: good yakın tarihte, poor eski olabilir
    latest_ago = {"good": (0, 10), "partial": (3, 30), "poor": (15, 80)}[quality]
    days_ago = sorted({rng.randint(*latest_ago)} | {rng.randint(0, MEASURE_DAYS - 1) for _ in range(max(0, n - 1))})
    days_ago = [d for d in days_ago if d >= latest_ago[0]][:n] if n else []
    measurements = []
    for d_ago in sorted(days_ago, reverse=True):     # eski → yeni
        w = profile["weight_kg"] - rate * d_ago / 7 + rng.uniform(-0.3, 0.3)
        bf = None if bf_now is None else bf_now - rate * 0.15 * d_ago / 7 + rng.uniform(-0.4, 0.4)
        measurements.append({
            "date": _iso(today - timedelta(days=d_ago)), "weight_kg": _r1(w),
            "body_fat_pct": _r1(bf) if bf is not None and rng.random() < 0.8 else None,
            "waist_cm": _r1(waist_now - rate * 0.4 * d_ago / 7) if has_waist else None,
            "bmi": _r1(w / h_m ** 2),
        })
    measurements = measurements[-MAX_MEASUREMENTS:]
    if measurements:   # en son ölçüm profildeki güncel kilo olur
        measurements[-1]["weight_kg"] = _r1(profile["weight_kg"])
        measurements[-1]["bmi"] = _r1(profile["weight_kg"] / h_m ** 2)

    def change(key):
        vals = [m[key] for m in measurements if m[key] is not None]
        return _r1(vals[-1] - vals[0]) if len(vals) >= 2 else None

    return {
        "current_weight_kg": _r1(profile["weight_kg"]),
        "current_weight_source": "measurement" if measurements else "profile",
        "current_weight_measured_at": measurements[-1]["date"] if measurements else None,
        "target_weight_kg": profile.get("target_weight_kg"),
        "height_cm": profile["height_cm"],
        "measurements": measurements,
        "weight_change_kg": change("weight_kg"),
        "body_fat_change_pp": change("body_fat_pct"),
        "_true_rate_kg_per_week": round(rate, 2),
    }


def nutrition_goals(profile: dict) -> dict:
    w, h, a = profile["weight_kg"], profile["height_cm"], profile["age"]
    bmr = 10 * w + 6.25 * h - 5 * a + (5 if profile["gender"] == "male" else -161)
    tdee = bmr * min(1.725, 1.2 + 0.075 * profile["days_per_week"])
    adj = {"lose_weight": -min(500, 0.2 * tdee), "build_muscle": 0.1 * tdee, "endurance": 0.05 * tdee}.get(profile["goal"], 0)
    kcal = max(1600 if profile["gender"] == "male" else 1400, tdee + adj)
    protein = w * (1.8 if profile["goal"] in ("build_muscle", "strength", "lose_weight") else 1.4)
    fat = w * 0.8
    carbs = max(80, (kcal - protein * 4 - fat * 9) / 4)
    return {"kcal": int(round(kcal, -1)), "protein_g": round(protein), "carbs_g": round(carbs), "fat_g": round(fat)}


def simulate_nutrition(profile: dict, rng: random.Random, today: date, pattern: str, quality: str) -> dict:
    goals = nutrition_goals(profile)
    n_days = rng.randint(*QUALITY_PARAMS[quality]["nutrition_days"])
    bias = {"progressing": (0.9, 1.02), "plateau": (1.0, 1.12), "declining_or_low_adherence": (1.08, 1.25),
            "mixed": (0.95, 1.1)}[pattern]
    if profile["goal"] == "build_muscle":   # kas hedefinde "ilerleme" yeterince yemek demek
        bias = {"progressing": (0.98, 1.08), "plateau": (0.85, 0.98), "declining_or_low_adherence": (0.7, 0.9),
                "mixed": (0.85, 1.05)}[pattern]
    kcal_level = _u(rng, bias)
    protein_level = rng.uniform(0.65, 1.05)
    partial_logging = quality == "poor" and rng.random() < 0.6   # öğün atlayarak kayıt → düşük görünen kalori
    days_ago = sorted(rng.sample(range(14), n_days))
    days = []
    for d_ago in days_ago:
        k = goals["kcal"] * kcal_level * rng.uniform(0.85, 1.15) * (rng.uniform(0.5, 0.8) if partial_logging else 1)
        p = goals["protein_g"] * protein_level * rng.uniform(0.85, 1.15) * (k / (goals["kcal"] * kcal_level))
        f = goals["fat_g"] * rng.uniform(0.8, 1.25) * (k / goals["kcal"])
        c = max(0, (k - p * 4 - f * 9) / 4)
        days.append({"days_ago": d_ago, "kcal": k, "protein_g": p, "carbs_g": c, "fat_g": f})

    def window(n: int) -> dict:
        w = [d for d in days if d["days_ago"] < n]
        avg = (lambda key: round(sum(d[key] for d in w) / len(w))) if w else (lambda key: None)
        return {"logged_days": len(w), "missing_days": n - len(w),
                "avg_kcal": avg("kcal"), "avg_protein_g": avg("protein_g"),
                "avg_carbs_g": avg("carbs_g"), "avg_fat_g": avg("fat_g"),
                "kcal_vs_goal_pct": round(100 * avg("kcal") / goals["kcal"]) if w else None}

    last = min(days_ago) if days_ago else None
    return {"goals": goals, "recent_7_days": window(7), "recent_14_days": window(14),
            "last_logged_at": _iso(today - timedelta(days=last)) if last is not None else None,
            "_partial_logging": partial_logging}


# =====================================================================================================
# Veri kalitesi
# =====================================================================================================
def data_quality(profile: dict, sessions: list[dict], body: dict, nutrition: dict, today: date,
                 history_start: date | None) -> dict:
    since = max(today - timedelta(days=RECENT_DAYS - 1), history_start or today)
    expected = _expected_sessions(profile, since, today) if history_start else 0
    logged = [s for s in sessions if date.fromisoformat(s["date"]) >= since]
    n = len(logged)
    if n == 0:
        t_level = "none"
    elif n >= max(4, 0.8 * expected):
        t_level = "high"
    elif n >= max(2, 0.45 * expected):
        t_level = "medium"
    else:
        t_level = "low"
    last_workout = sessions[-1]["date"] if sessions else None

    m = len(body["measurements"])
    b_level = "none" if m == 0 else "low" if m == 1 else "medium" if m <= 3 else "high"
    nd = nutrition["recent_14_days"]["logged_days"]
    n_level = "none" if nd == 0 else "low" if nd <= 4 else "medium" if nd <= 9 else "high"

    cautions = []
    if expected and n < 0.8 * expected:
        cautions.append(f"Son {(today - since).days + 1} günde planlanan {expected} antrenmanın {n} tanesi kaydedilmiş; "
                        "kaydı olmayan günler yapılmadığı anlamına gelmeyebilir.")
    if last_workout and (today - date.fromisoformat(last_workout)).days > 10:
        cautions.append(f"Son antrenman kaydı {(today - date.fromisoformat(last_workout)).days} gün önce.")
    if nd == 0:
        cautions.append("Son 14 günde beslenme kaydı yok.")
    elif nd < 10:
        cautions.append(f"Son 14 günde {nd} gün beslenme kaydı var; ortalamalar gerçek alımı tam yansıtmayabilir.")
    if m == 0:
        cautions.append("Kayıtlı vücut ölçümü yok; kilo bilgisi profilden geliyor.")
    elif (today - date.fromisoformat(body["measurements"][-1]["date"])).days > 30:
        cautions.append(f"Son ölçüm {(today - date.fromisoformat(body['measurements'][-1]['date'])).days} gün önce.")

    return {
        "workout_logging": {"level": t_level, "logged_sessions": n, "expected_sessions": expected,
                            "logged_ratio": round(n / expected, 2) if expected else None,
                            "window_days": (today - since).days + 1, "last_logged_at": last_workout},
        "body_measurements": {"level": b_level, "measurements_90d": m,
                              "last_measured_at": body["current_weight_measured_at"]},
        "nutrition_logging": {"level": n_level, "logged_days_14d": nd, "last_logged_at": nutrition["last_logged_at"]},
        "cautions": cautions[:3],
    }


# =====================================================================================================
# Geri bildirim notları (T1 "Geri bildirim ve notlar", T2 bağlamı)
# =====================================================================================================
def feedback_notes(profile: dict, program: dict | None, performance: list[dict], rng: random.Random) -> list[str]:
    if not program:
        return []
    exercises = [e for d in program["days"] if not d["recovery"] for e in d["exercises"]]
    ex = rng.choice(exercises)["name"]
    stalled = [p["name"] for p in performance if p["trend"] in ("stable", "down")]
    area = INJURY_TR[rng.choice(profile["injuries"])] if profile["injuries"] else rng.choice(list(INJURY_TR.values()))
    options = [
        f"{ex} yaparken {area} bölgemde hafif bir hassasiyet hissediyorum.",
        f"Antrenmanlar planladığımdan uzun sürüyor, genelde {profile['session_minutes'] + rng.choice([15, 20, 30])} dakikayı buluyor.",
        f"{ex} sıkıcı gelmeye başladı, biraz çeşitlilik istiyorum.",
        "Son haftalarda iş yoğunluğundan uykum düzensiz, kendimi yorgun hissediyorum.",
        "Bacak günlerinden sonra kas ağrısı iki üç gün geçmiyor.",
        f"{ex} çok hoşuma gidiyor, programda kalsın isterim.",
        "Programdaki bazı makineler salonda hep dolu oluyor.",
    ]
    if stalled:
        options.append(f"{rng.choice(stalled)} hareketinde ağırlığı bir türlü artıramıyorum.")
    return rng.sample(options, k=rng.choice([1, 1, 2]))


# =====================================================================================================
# Ana fonksiyon
# =====================================================================================================
def generate_context(profile: dict, *, cycle: str = "continuation", pattern: str | None = None,
                     quality: str | None = None, has_active_program: bool = True, seed: int | str = 0,
                     catalog: pd.DataFrame | None = None, today: date | None = None,
                     with_feedback: bool | None = None) -> dict:
    """cycle: "first" (geçmiş yok, ilk program) | "continuation" (geçmiş + aktif program).

    pattern / quality verilmezse category_matrix.yaml T1 dağılımlarıyla seçilir. T2 için has_active_program=False
    olursa kullanıcı programsız serbest antrenman kaydediyor sayılır.
    """
    catalog = load_catalog() if catalog is None else catalog
    rng = random.Random(f"{profile['profile_id']}:{seed}")
    today = today or date(2026, 2, 1) + timedelta(days=rng.randint(0, 290))
    pattern = pattern or _pick(rng, {"progressing": 0.40, "plateau": 0.25, "declining_or_low_adherence": 0.20, "mixed": 0.15})
    quality = quality or _pick(rng, {"good": 0.45, "partial": 0.35, "poor": 0.20})

    ctx: dict = {"version": 1, "generated_at": _iso(today)}
    ctx["athlete"] = {"goal": profile["goal"], "level": profile["level"], "gender": profile["gender"],
                      "age": profile["age"], "days_per_week": profile["days_per_week"],
                      "session_minutes": profile["session_minutes"]}

    if cycle == "first":
        body = simulate_body(profile, rng, today, "plateau", "poor")   # en fazla tanışmadaki tek ölçüm
        body["measurements"] = body["measurements"][-1:] if rng.random() < 0.5 else []
        if body["measurements"]:
            body["measurements"][-1]["date"] = _iso(today)
            body["current_weight_measured_at"] = _iso(today)
        else:
            body["current_weight_source"], body["current_weight_measured_at"] = "profile", None
        body["weight_change_kg"] = body["body_fat_change_pp"] = None
        nutrition = {"goals": nutrition_goals(profile),
                     "recent_7_days": {"logged_days": 0, "missing_days": 7}, "recent_14_days": {"logged_days": 0, "missing_days": 14},
                     "last_logged_at": None}
        ctx.update(body=body, nutrition=nutrition,
                   training={"cycle_number": 0, "active_program": None, "previous_program": None,
                             "recent_sessions": [], "exercise_performance": [], "recent_workout_count": 0,
                             "current_week": _week_stats([], today, 0, 7), "previous_week": _week_stats([], today, 7, 14),
                             "observed_adherence": None, "recent_changes": []},
                   training_log=[], feedback_notes=[])
        ctx["data_quality"] = data_quality(profile, [], body, nutrition, today, None)
        ctx["meta"] = {"generator": GENERATOR_VERSION, "cycle": "first", "pattern": None, "quality": None, "seed": seed}
        return ctx

    # --- devam: programlar + simülasyon ---
    t_quality = quality
    b_quality, n_quality = _shift_quality(rng, quality), _shift_quality(rng, quality)
    cycle_number = rng.choices([1, 2, 3, 4, 5], [0.3, 0.3, 0.2, 0.12, 0.08])[0]
    if not has_active_program:
        cycle_number = 0
    # program yaşı: çoğunlukla 4-8 hafta; bazen yeni başlamış (10-27 gün)
    program_age = rng.randint(28, PROGRAM_MAX_AGE) if rng.random() < 0.75 else rng.randint(10, 27)
    program_start = today - timedelta(days=program_age - 1)

    active = previous = None
    programs: list[tuple[date, dict]] = []
    recent_changes: list[dict] = []
    pid = profile["profile_id"]
    if has_active_program:
        if cycle_number >= 2:
            prev_start = program_start - timedelta(days=rng.randint(28, 42))
            previous = build_program(profile, catalog, rng, f"{pid}:{seed}:prev", prev_start, cycle_number - 1)
            active = build_program(profile, catalog, rng, f"{pid}:{seed}:active", program_start, cycle_number,
                                   keep_from=previous, keep_ratio=rng.uniform(0.4, 0.8))
            programs.append((prev_start, previous))
        else:
            active = build_program(profile, catalog, rng, f"{pid}:{seed}:active", program_start, cycle_number)
        if rng.random() < 0.25:
            recent_changes = _apply_recent_change(active, profile, catalog, rng, today)
        programs.append((program_start, active))
        history_start = programs[0][0]
    else:
        # programsız: kendi kurduğu rutin (kayıtlar var, aktif program yok)
        routine = build_program(profile, catalog, rng, f"{pid}:{seed}:routine", program_start, 0)
        programs.append((program_start, routine))
        history_start = program_start

    sessions, truth = simulate_training(profile, programs, catalog, rng, today, pattern, t_quality)
    performance = exercise_performance(sessions, today)
    body = simulate_body(profile, rng, today, pattern, b_quality)
    nutrition = simulate_nutrition(profile, rng, today, pattern, n_quality)

    if active:
        since = max(program_start, today - timedelta(days=RECENT_DAYS - 1))
        expected = _expected_sessions(profile, since, today)
        completed = sum(1 for s in sessions if s["program_cycle"] == cycle_number and date.fromisoformat(s["date"]) >= since)
        adherence = {"completed_program_workouts": completed, "expected_program_workouts": expected,
                     "percent": round(100 * completed / expected) if expected else None}
    else:
        adherence = None

    recent_window = [s for s in sessions if (today - date.fromisoformat(s["date"])).days < RECENT_DAYS]
    ctx["body"] = {k: v for k, v in body.items() if not k.startswith("_")}
    ctx["training"] = {
        "cycle_number": cycle_number,
        "active_program": active,
        "previous_program": previous,
        "recent_workout_count": len(recent_window),
        "recent_sessions": [{k: v for k, v in s.items() if k != "program_cycle"} for s in sessions[-MAX_RECENT_SESSIONS:]][::-1],
        "exercise_performance": performance,
        "current_week": _week_stats(sessions, today, 0, 7),
        "previous_week": _week_stats(sessions, today, 7, 14),
        "observed_adherence": adherence,
        "recent_changes": recent_changes,
    }
    # Tüm kayıtlı seanslar (eski → yeni): analyze_progress bunu kullanır; prompta doğrudan girmez
    ctx["training_log"] = [{k: v for k, v in s.items() if k != "program_cycle"} for s in sessions]
    ctx["nutrition"] = {k: v for k, v in nutrition.items() if not k.startswith("_")}
    ctx["data_quality"] = data_quality(profile, sessions, body, nutrition, today, history_start)
    if with_feedback is None:
        with_feedback = rng.random() < 0.3
    ctx["feedback_notes"] = feedback_notes(profile, active, performance, rng) if with_feedback else []
    ctx["meta"] = {"generator": GENERATOR_VERSION, "cycle": "continuation", "pattern": pattern,
                   "quality": {"training": t_quality, "body": b_quality, "nutrition": n_quality},
                   "seed": seed, **truth, "true_weight_rate_kg_per_week": body["_true_rate_kg_per_week"],
                   "nutrition_partial_logging": nutrition["_partial_logging"]}
    return ctx


def performance_for_loads(ctx: dict) -> dict:
    """skeleton.build_task(performance=...) girdisi: {exercise_id: {top_weight_kg, top_reps, trend}}."""
    out = {}
    for p in ctx["training"]["exercise_performance"]:
        if p["latest_top_weight_kg"]:
            out[p["exercise_id"]] = {"top_weight_kg": p["latest_top_weight_kg"], "top_reps": p["latest_top_reps"],
                                     "trend": p["trend"]}
    return out


# =====================================================================================================
# Demo ve tarama
# =====================================================================================================
DEMO_PROFILE = {
    "profile_id": "p90002", "gender": "male", "age": 31, "age_group": "25-34", "level": "intermediate",
    "goal": "lose_weight", "days_per_week": 3, "session_minutes": 60, "equipment_access": "gym",
    "equipment_items": [], "injuries": ["lower_back"], "priority_areas": ["chest"], "height_cm": 178,
    "weight_kg": 88.4, "target_weight_kg": 80.0, "body_composition": "soft_high_fat",
    "available_days": ["Pazartesi", "Çarşamba", "Cuma"], "text_style": "clean",
}


def _random_profile(rng: random.Random, i: int) -> dict:
    """Yalnız --check için kaba profil (gerçek örnekleme sampler.py'de)."""
    gender = rng.choice(["male", "female"])
    age = rng.randint(18, 65)
    access = rng.choice(["gym", "home", "both", "minimal"])
    items = {"home": rng.sample(["dumbbell", "bench", "band", "anchor", "pullup_bar", "kettlebell", "step", "ab_wheel"],
                                k=rng.randint(1, 5)),
             "minimal": rng.choice([[], ["band", "anchor"], ["band"]])}.get(access, [])
    h = rng.randint(155, 195) if gender == "male" else rng.randint(150, 180)
    days = rng.randint(1, 7)
    return {"profile_id": f"p{80000 + i:05d}", "gender": gender, "age": age, "age_group": "x",
            "level": rng.choice(["beginner", "intermediate", "advanced"]),
            "goal": rng.choice(list(GOAL_TR)), "days_per_week": days,
            "session_minutes": rng.choice([30, 45, 60, 75, 90]), "equipment_access": access, "equipment_items": items,
            "injuries": rng.sample(list(INJURY_TR), k=rng.choice([0, 0, 0, 1, 2])),
            "priority_areas": rng.sample(["chest", "back", "shoulders", "arms", "legs", "glutes", "core"], k=rng.choice([0, 1, 2])),
            "height_cm": h, "weight_kg": round(rng.uniform(50, 120), 1), "target_weight_kg": None,
            "body_composition": rng.choice(list(BODY_FAT_BANDS) + [None]),
            "available_days": sorted(rng.sample(WEEKDAYS_TR, days), key=WEEKDAYS_TR.index) if rng.random() < 0.7 else [],
            "text_style": "clean"}


def _check(n: int) -> None:
    catalog = load_catalog()
    rng = random.Random(7)
    by_quality: dict[str, Counter] = {q: Counter() for q in QUALITIES}
    trends: dict[str, Counter] = {p: Counter() for p in PATTERNS}
    sizes, errors = [], 0
    for i in range(n):
        prof = _random_profile(rng, i)
        q, p = QUALITIES[i % 3], PATTERNS[i % 4]
        try:
            ctx = generate_context(prof, pattern=p, quality=q, seed=i, catalog=catalog,
                                   has_active_program=rng.random() < 0.85)
            generate_context(prof, cycle="first", seed=i, catalog=catalog)
        except Exception as exc:  # noqa: BLE001 — tarama: hatayı say ve göster
            errors += 1
            print(f"HATA {prof['profile_id']} ({p}, {q}): {exc!r}")
            continue
        by_quality[q][ctx["data_quality"]["workout_logging"]["level"]] += 1
        trends[p].update(r["trend"] for r in ctx["training"]["exercise_performance"])
        sizes.append(len(json.dumps(ctx, ensure_ascii=False)))
    print(f"{n} profil, {errors} hata. Bağlam JSON boyutu (karakter): ort {sum(sizes) // max(1, len(sizes))}, "
          f"maks {max(sizes, default=0)}")
    print("Antrenman veri kalitesi seviyesi (kalite etiketi → seviye):")
    for q, c in by_quality.items():
        print(f"  {q:8} {dict(c)}")
    print("Egzersiz trendleri (desen → trend):")
    for p, c in trends.items():
        print(f"  {p:28} {dict(c)}")


def _demo(pattern: str | None, quality: str | None) -> None:
    ctx = generate_context(DEMO_PROFILE, pattern=pattern, quality=quality, seed=1, with_feedback=True)
    t = ctx["training"]
    print("meta:", json.dumps(ctx["meta"], ensure_ascii=False))
    print("bugün:", ctx["generated_at"], "| döngü:", t["cycle_number"], "| aktif program:", t["active_program"]["name"])
    for d in t["active_program"]["days"]:
        print(f"  {d['day_id']} {d['day_label']}: " + ", ".join(f"{e['name']} {e['sets']}x{e['reps']}" for e in d["exercises"]))
    print("son değişiklik:", t["recent_changes"])
    print("son 42 gün kayıt:", t["recent_workout_count"], "| bu hafta:", t["current_week"], "| geçen hafta:", t["previous_week"])
    print("gözlenen uyum:", t["observed_adherence"])
    print("egzersiz performansı (ilk 6):")
    for p in t["exercise_performance"][:6]:
        print(f"  {p['name']:35} {p['latest_top_weight_kg']} kg × {p['latest_top_reps']} | {p['sessions']} seans | "
              f"trend {p['trend']} | son {p['latest_performed_at']}")
    print("vücut:", json.dumps({k: v for k, v in ctx["body"].items() if k != "measurements"}, ensure_ascii=False))
    print("ölçümler:", [(m["date"], m["weight_kg"]) for m in ctx["body"]["measurements"]])
    print("beslenme:", json.dumps(ctx["nutrition"], ensure_ascii=False))
    print("veri kalitesi:", json.dumps(ctx["data_quality"], ensure_ascii=False, indent=1))
    print("geri bildirim:", ctx["feedback_notes"])
    print("yük için performans:", performance_for_loads(ctx))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--demo", action="store_true")
    parser.add_argument("--pattern", choices=PATTERNS)
    parser.add_argument("--quality", choices=QUALITIES)
    parser.add_argument("--check", type=int, metavar="N")
    args = parser.parse_args()
    if args.check:
        _check(args.check)
    else:
        _demo(args.pattern, args.quality)
