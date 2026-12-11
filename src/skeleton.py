"""Profil → program iskeleti + slot başına aday egzersiz listesi.

spec/rulebook.md Bölüm 1 (iskelet), 2 (süre → slot), 3 (öncelik), 5 (aday listeleri) uygulanır.
Model (T1) yalnız bu adaylardan seçer; validate.py aynı iskeletle çıktıyı denetler.

Kullanım (demo):
    uv run python src/skeleton.py --demo
"""
from __future__ import annotations

import argparse
import json
import random
from pathlib import Path

import pandas as pd

from loads import suggested_load

ROOT = Path(__file__).resolve().parents[1]
CATALOG_PATH = ROOT / "spec" / "exercises.csv"
CARDIO_PATH = ROOT / "spec" / "cardio.csv"

ALL_EQUIPMENT = [
    "ab_wheel", "anchor", "back_extension_bench", "band", "barbell", "bench", "board", "cable",
    "dip_bars", "dumbbell", "ezbar", "ghd", "gripper", "kettlebell", "landmine", "machine",
    "preacher_bench", "pullup_bar", "rack", "smith", "step", "trap_bar", "wrist_roller",
]

# --- Bölüm 1: iskeletler ------------------------------------------------------
FULL_1 = ("Tam Vücut", ["legs", "back", "chest", "glutes", "shoulders", "core", "legs"])
FB2_A = ("Tam Vücut A", ["legs", "chest", "back", "glutes", "shoulders", "core", "biceps"])
FB2_B = ("Tam Vücut B", ["glutes", "back", "chest", "legs", "shoulders", "triceps", "core"])
FB3_A = ("Tam Vücut A", ["legs", "chest", "back", "glutes", "shoulders", "core", "triceps"])
FB3_B = ("Tam Vücut B", ["glutes", "back", "chest", "legs", "biceps", "triceps", "core"])
FB3_C = ("Tam Vücut C", ["legs", "back", "chest", "glutes", "shoulders", "core", "biceps"])
LOW_A = ("Alt Vücut A · Quad & Kalça", ["legs", "glutes", "legs", "glutes", "legs", "core", "glutes"])
LOW_B = ("Alt Vücut B · Kalça & Arka Bacak", ["glutes", "legs", "glutes", "legs", "legs", "core", "legs"])
UP_A = ("Üst Vücut A", ["chest", "back", "chest", "back", "shoulders", "triceps", "biceps"])
UP_B = ("Üst Vücut B", ["back", "chest", "back", "chest", "shoulders", "biceps", "triceps"])
PUSH5 = ("İtiş · Göğüs & Omuz", ["chest", "chest", "shoulders", "chest", "shoulders", "triceps", "triceps"])
PULL5 = ("Çekiş · Sırt & Biceps", ["back", "back", "back", "biceps", "back", "biceps", "core"])
UPBAL = ("Üst Vücut Denge", ["back", "chest", "back", "chest", "shoulders", "biceps", "triceps"])
PUSH_A = ("İtiş A · Göğüs & Omuz", ["chest", "chest", "shoulders", "shoulders", "triceps", "triceps", "core"])
PUSH_B = ("İtiş B · Göğüs & Omuz", ["chest", "chest", "shoulders", "shoulders", "triceps", "triceps", "core"])
PULL_A = ("Çekiş A · Sırt & Biceps", ["back", "back", "back", "biceps", "biceps", "core", "forearms"])
PULL_B = ("Çekiş B · Sırt & Biceps", ["back", "back", "back", "biceps", "biceps", "forearms", "core"])
RECOVERY = ("Aktif Toparlanma", ["core", "glutes", "core", "core"])

BLUEPRINTS = {
    1: [FULL_1],
    2: [FB2_A, FB2_B],
    3: [FB3_A, FB3_B, FB3_C],
    4: [LOW_A, UP_A, LOW_B, UP_B],
    5: [LOW_A, PUSH5, PULL5, LOW_B, UPBAL],
    6: [LOW_A, PUSH_A, PULL_A, LOW_B, PUSH_B, PULL_B],
    7: [LOW_A, PUSH_A, PULL_A, RECOVERY, LOW_B, PUSH_B, PULL_B],
}

# --- Bölüm 2: süre → slot sayısı -------------------------------------------------
SLOTS_BY_MINUTES = {30: 4, 45: 5, 60: 6, 75: 7, 90: 7}

# --- Bölüm 5: yetersiz aday → yedek grup -------------------------------------------
FALLBACK = {
    "forearms": "core", "biceps": "back", "triceps": "chest", "shoulders": "back",
    "glutes": "legs", "legs": "glutes", "chest": "triceps", "back": "biceps", "core": "glutes",
}
GENERIC_FALLBACK = ["core", "legs", "glutes"]  # vücut ağırlığıyla her zaman adayı olan gruplar
MIN_CANDIDATES = 3
MAX_CANDIDATES = 12
MIN_SLOTS_PER_DAY = 3

# Temel (yaygın, koçların sık seçtiği) hareketler: aday sıralamasında öne alınır (28 Kas). Nedeni: katalogda
# popülerlik bilgisi yok; rastgele sıralamada salon kullanıcısının ilk bacak slotunda squat / leg press
# çıkmayabiliyor, "snatch" veya "jump squat" gibi teknik/özel hareketler öne geçebiliyordu.
STAPLES = {
    # legs
    "barbell-back-squat", "barbell-front-squat", "leg-press", "hack-squat-machine", "smith-machine-squat",
    "dumbbell-goblet-squat", "kettlebell-goblet-squat", "barbell-romanian-deadlift", "dumbbell-romanian-deadlift",
    "bulgarian-split-squat", "dumbbell-lunge", "dumbbell-walking-lunge",
    "step-up", "lying-leg-curl", "seated-leg-curl", "leg-extension", "standing-calf-raise", "seated-calf-raise",
    "standing-dumbbell-calf-raise",
    # glutes
    "barbell-hip-thrust", "barbell-glute-bridge", "glute-bridge", "single-leg-glute-bridge", "cable-pull-through",
    "hip-abduction", "cable-glute-kickback", "kettlebell-swing", "bodyweight-glute-kickback",
    # back
    "barbell-bent-over-row", "barbell-deadlift", "trap-bar-deadlift", "dumbbell-row", "seated-cable-row",
    "lat-pulldown-wide-grip", "lat-pulldown-neutral-grip", "pull-up", "chin-up", "machine-row", "t-bar-row",
    "one-arm-cable-row", "kettlebell-one-arm-row", "back-extension",
    # chest
    "barbell-bench-press", "barbell-incline-bench-press", "dumbbell-bench-press", "dumbbell-incline-bench-press",
    "smith-machine-bench-press", "push-up", "dip-parallel-bars", "cable-chest-fly", "pec-deck-fly", "dumbbell-fly",
    # shoulders
    "barbell-overhead-press", "dumbbell-shoulder-press", "seated-dumbbell-shoulder-press", "leverage-shoulder-press",
    "dumbbell-lateral-raise", "cable-lateral-raise", "machine-lateral-raise", "face-pull", "reverse-pec-deck-fly",
    "dumbbell-rear-delt-fly", "band-lateral-raise", "band-pull-apart",
    # biceps
    "barbell-curl", "dumbbell-curl", "hammer-curl", "ez-bar-curl", "cable-curl", "incline-dumbbell-curl",
    "machine-bicep-curl", "dumbbell-alternate-bicep-curl", "barbell-preacher-curl",
    # triceps
    "tricep-pushdown", "tricep-pushdown-rope", "overhead-cable-triceps-extension",
    "overhead-dumbbell-triceps-extension", "ez-bar-skullcrusher", "close-grip-bench-press", "triceps-dip",
    "bench-dip", "dumbbell-tricep-kickback",
    # forearms
    "dumbbell-wrist-curl", "barbell-wrist-curl", "cable-wrist-curl",
    # core
    "crunch", "cable-crunch", "hanging-leg-raise", "lying-leg-raise", "dead-bug",
    "bicycle-crunch", "ab-wheel-rollout",
}
STAPLE_BONUS = 25


def load_catalog(path: Path = CATALOG_PATH) -> pd.DataFrame:
    df = pd.read_csv(path, dtype=str, keep_default_na=False)
    return df[df.tracking_mode != "unsupported"].reset_index(drop=True)


def equipment_items(profile: dict) -> set[str]:
    if profile["equipment_access"] in ("gym", "both"):
        return set(ALL_EQUIPMENT)
    return set(profile.get("equipment_items", []))


def equipment_ok(options: str, items: set[str]) -> bool:
    return any(opt == "none" or set(opt.split("+")) <= items for opt in options.split("|"))


# --- Bölüm 1-3: iskelet ------------------------------------------------------------
def priority_groups(profile: dict) -> list[str]:
    groups: list[str] = []
    for area in profile.get("priority_areas", [])[:3]:
        for g in (["biceps", "triceps"] if area == "arms" else [area]):
            if g not in groups:
                groups.append(g)
    return groups


def _boost(day: dict, group: str, priorities: list[str]) -> bool:
    """Günün sondan (ilk 2 slot hariç) öncelik olmayan bir slotunu `group`'a çevirir."""
    slots = day["slots"]
    for i in range(len(slots) - 1, 1, -1):
        if slots[i] != group and slots[i] not in priorities:
            slots[i] = group
            return True
    return False


def apply_priorities(days: list[dict], priorities: list[str]) -> None:
    training = [d for d in days if not d["recovery"]]
    for group in priorities:
        with_group = [d for d in training if group in d["slots"]]
        boosted = 0
        for day in with_group:
            if boosted == 2:
                break
            if day["slots"].count(group) >= 2 or _boost(day, group, priorities):
                boosted += 1
        # Grubu içeren gün sayısı 2'den azsa başka bir güne ekle (omuz 2 gün sınırını çiğnemeden)
        if len(training) >= 2 and len(with_group) < 2:
            shoulder_days = sum("shoulders" in d["slots"] for d in training)
            if group == "shoulders" and shoulder_days >= 2:
                continue
            for day in training:
                if group not in day["slots"] and _boost(day, group, priorities):
                    break


def build_skeleton(profile: dict) -> list[dict]:
    n_slots = SLOTS_BY_MINUTES[profile["session_minutes"]]
    days = []
    for label, slots in BLUEPRINTS[profile["days_per_week"]]:
        recovery = label == RECOVERY[0]
        days.append({
            "day_label": label,
            "recovery": recovery,
            "slots": list(slots) if recovery else list(slots[:n_slots]),
        })
    apply_priorities(days, priority_groups(profile))
    return days


# --- Bölüm 5: aday listeleri ---------------------------------------------------------
def candidate_ids(catalog: pd.DataFrame, group: str, profile: dict, slot_index: int,
                  rng: random.Random, recovery: bool = False, history: set[str] | None = None) -> list[str]:
    items = equipment_items(profile)
    injuries = set(profile.get("injuries", []))
    disliked = set(profile.get("disliked_exercise_ids", []))
    preferred = set(profile.get("preferred_exercise_ids", []))

    rows = catalog[catalog.muscle_group == group]
    scored = []
    for r in rows.itertuples():
        if not equipment_ok(r.equipment_options, items):
            continue
        if injuries & set(filter(None, r.contraindicated_injuries.split("|"))):
            continue
        if r.id in disliked:
            continue
        compound = r.is_compound == "true"
        if recovery and compound and r.tracking_mode == "load_reps":
            continue  # toparlanma gününde ağır bileşik yok
        score = rng.random() * 10  # çeşitlilik için küçük rastgelelik
        if r.id in preferred:
            score += 80
        if r.id in STAPLES:
            score += STAPLE_BONUS
        if history and r.id in history:   # devam döngüsü: kaydı olan hareketler adaylarda kalsın (yük önerisi için)
            score += 30
        if slot_index <= 1 and compound:
            score += 35
        if slot_index >= 3 and not compound:
            score += 12
        scored.append((score, r.id))
    scored.sort(reverse=True)
    return [i for _, i in scored[:MAX_CANDIDATES]]


def build_task(profile: dict, catalog: pd.DataFrame | None = None, seed: int | None = None,
               performance: dict | None = None) -> dict:
    """T1 girdisinin iskelet kısmı: günler, slotlar, slot başına adaylar ve önerilen yükler.

    performance: {exercise_id: {"top_weight_kg", "top_reps", "trend"}} (devam döngüsü; ilk döngüde None)
    """
    catalog = load_catalog() if catalog is None else catalog
    rng = random.Random(seed if seed is not None else profile["profile_id"])
    out_days = []
    for day in build_skeleton(profile):
        slots = []
        for idx, group in enumerate(day["slots"]):
            # Zincir: slotun kendi grubu → yedek grubu → genel yedekler (Bölüm 5)
            chain = [group, FALLBACK[group]] + [g for g in GENERIC_FALLBACK if g not in (group, FALLBACK[group])]
            for chosen_group in chain:
                cands = candidate_ids(catalog, chosen_group, profile, idx, rng, day["recovery"],
                                      history=set(performance) if performance else None)
                # Gün içi tekrar yasak: grubun bu günde zaten aldığı slot sayısından fazla benzersiz aday gerekir
                # (ör. evde 3 sırt hareketi varken çekiş gününün 4. sırt slotu yedek gruba geçer; 28 Kas)
                same_group = sum(s["muscle_group"] == chosen_group for s in slots)
                if len(cands) >= MIN_CANDIDATES and len(cands) > same_group:
                    slots.append({"muscle_group": chosen_group, "candidates": cands,
                                  **({"replaced": group} if chosen_group != group else {})})
                    break
            # zincirin hiçbir halkası yetmezse slot düşer
        if len(slots) < MIN_SLOTS_PER_DAY:
            raise ValueError(f"{profile['profile_id']}: '{day['day_label']}' için yeterli slot yok")
        out_days.append({"day_label": day["day_label"], "recovery": day["recovery"], "slots": slots})

    # Bölüm 8: geçmişi olan adaylar için önerilen yük (toparlanma günü hariç)
    suggested: dict[str, dict] = {}
    if performance:
        rows = catalog.set_index("id")
        for day in out_days:
            if day["recovery"]:
                continue
            for slot in day["slots"]:
                for ex_id in slot["candidates"]:
                    if ex_id in performance and ex_id not in suggested:
                        r = rows.loc[ex_id]
                        load = suggested_load(performance[ex_id], r.equipment, r.tracking_mode,
                                              r.is_compound == "true", profile["goal"], profile["level"])
                        if load:
                            suggested[ex_id] = load
    return {"days": out_days, "suggested_loads": suggested}


def cardio_candidates(profile: dict, path: Path = CARDIO_PATH) -> list[str]:
    df = pd.read_csv(path, dtype=str, keep_default_na=False)
    injuries = set(profile.get("injuries", []))
    home = profile["equipment_access"] in ("home", "minimal")
    out = []
    for r in df.itertuples():
        # ev/minimal: yalnız ekipmansız kardiyo. "other" (ip atlama) profilde ip olmadığı için çıkarıldı (3.6 incelemesi,
        # 11 Ara: ekipmanda ip yokken jump-rope seçiliyordu).
        if home and r.equipment != "none":
            continue
        if injuries & set(filter(None, r.contraindicated_injuries.split("|"))):
            continue
        out.append(r.id)
    return out


DEMO_PROFILE = {
    "profile_id": "p90001", "gender": "female", "age": 29, "age_group": "25-34", "level": "intermediate",
    "goal": "build_muscle", "days_per_week": 4, "session_minutes": 60, "equipment_access": "home",
    "equipment_items": ["dumbbell", "bench", "band", "anchor"], "injuries": ["knee"],
    "priority_areas": ["glutes"], "height_cm": 165, "weight_kg": 61.5, "text_style": "clean",
}

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--demo", action="store_true")
    args = parser.parse_args()
    task = build_task(DEMO_PROFILE)
    print(json.dumps(task, ensure_ascii=False, indent=1)[:3000])
    print("kardiyo adayları:", cardio_candidates(DEMO_PROFILE))
