"""Geçmiş performanstan önerilen yük (suggested_kg) hesabı. spec/rulebook.md Bölüm 8.

Model yükü hesaplamaz; kod hesaplar, model aday satırındaki "önerilen X kg × N" değerini kullanır.

Algoritma:
  1. e1RM (Epley) = yük × (1 + tekrar/30)   (tekrar 12'den büyükse 12 alınır)
  2. hedef tekrar  = hedef + bileşik/izole aralığının orta noktası (Bölüm 4)
  3. temel yük     = e1RM / (1 + hedef_tekrar/30)
  4. trend ayarı   = up +%2,5 · stable %0 · down -%5 · no_recent_record -%10 · new %0
  5. tavan         = hedef tekrar ≥ son tekrar ise son yükün en fazla %5 üstü, değilse %10 üstü
  6. ekipmana göre yuvarlama (tavanı aşarsa bir adım aşağı)
"""
from __future__ import annotations

# Bölüm 4: hedefe göre tekrar aralıkları (bileşik, izole)
REP_RANGES = {
    "strength": ((4, 8), (8, 12)),
    "build_muscle": ((6, 10), (10, 15)),
    "lose_weight": ((8, 12), (12, 15)),
    "stay_fit": ((8, 12), (10, 15)),
    "endurance": ((12, 20), (15, 20)),
}
STRENGTH_ADVANCED_COMPOUND = (4, 6)

TREND_FACTOR = {"up": 1.025, "stable": 1.0, "down": 0.95, "no_recent_record": 0.90, "new": 1.0}

# Ekipmana göre ağırlık adımı (kg). None → yük önerilmez (vücut ağırlığı / band).
LOAD_STEP = {
    "barbell": 2.5, "smith": 2.5, "ezbar": 2.5, "machine": 2.5, "cable": 2.5,
    "dumbbell": 2.0, "kettlebell": 4.0, "bodyweight": None, "band": None,
}
MAX_EPLEY_REPS = 12


def rep_range(goal: str, level: str, is_compound: bool) -> tuple[int, int]:
    compound, isolation = REP_RANGES[goal]
    if is_compound and goal == "strength" and level == "advanced":
        return STRENGTH_ADVANCED_COMPOUND
    return compound if is_compound else isolation


def target_reps(goal: str, level: str, is_compound: bool) -> int:
    lo, hi = rep_range(goal, level, is_compound)
    return (lo + hi) // 2


def e1rm(weight_kg: float, reps: int) -> float:
    return weight_kg * (1 + min(reps, MAX_EPLEY_REPS) / 30)


def round_to_step(value: float, step: float) -> float:
    return max(step, round(value / step) * step)


def suggested_load(perf: dict, equipment: str, tracking_mode: str, is_compound: bool,
                   goal: str, level: str) -> dict | None:
    """perf: {"top_weight_kg": float, "top_reps": int, "trend": "up|stable|down|no_recent_record|new"}
    Dönüş: {"kg": float, "reps": int} veya None (yük önerilmez)."""
    step = LOAD_STEP.get(equipment)
    if step is None or tracking_mode != "load_reps":
        return None
    top_w, top_r = float(perf["top_weight_kg"]), int(perf["top_reps"])
    if top_w <= 0 or top_r <= 0:
        return None

    reps = target_reps(goal, level, is_compound)
    base = e1rm(top_w, top_r) / (1 + reps / 30)
    kg = base * TREND_FACTOR.get(perf.get("trend", "stable"), 1.0)

    cap = top_w * (1.05 if reps >= top_r else 1.10)
    kg = round_to_step(min(kg, cap), step)
    if kg > cap and kg - step >= step:
        kg -= step
    return {"kg": round(kg, 2), "reps": reps}


def allowed_weight_range(suggested_kg: float, equipment: str) -> tuple[float, float]:
    """Validator: model önerilen yükü kullanır veya bir kademe düşürür (bir adım ya da ~%10, hangisi büyükse)."""
    step = LOAD_STEP.get(equipment) or 0.5
    lo = suggested_kg - max(step, 0.10 * suggested_kg)
    lo = (lo // step) * step          # ağırlık adımına aşağı yuvarla (40 kg → 35 kg kabul, 2,5 kg adım)
    return (max(0.0, lo), suggested_kg)


if __name__ == "__main__":
    cases = [
        ("Bench 100×5, kas, bileşik, ilerliyor", dict(top_weight_kg=100, top_reps=5, trend="up"), "barbell", True, "build_muscle", "intermediate"),
        ("Bench 100×5, güç, ileri, durağan", dict(top_weight_kg=100, top_reps=5, trend="stable"), "barbell", True, "strength", "advanced"),
        ("Lateral 10×12, kas, izole, düşüyor", dict(top_weight_kg=10, top_reps=12, trend="down"), "dumbbell", False, "build_muscle", "intermediate"),
        ("Squat 80×8, kilo verme, kayıt yok", dict(top_weight_kg=80, top_reps=8, trend="no_recent_record"), "barbell", True, "lose_weight", "beginner"),
        ("Bench 100×3 → dayanıklılık", dict(top_weight_kg=100, top_reps=3, trend="stable"), "barbell", True, "endurance", "intermediate"),
        ("KB swing 16×15, kas", dict(top_weight_kg=16, top_reps=15, trend="up"), "kettlebell", True, "build_muscle", "beginner"),
    ]
    for name, perf, eq, comp, goal, level in cases:
        s = suggested_load(perf, eq, "load_reps", comp, goal, level)
        print(f"{name:40} → {s['kg']:>6} kg × {s['reps']}  | izinli: {allowed_weight_range(s['kg'], eq)}")
