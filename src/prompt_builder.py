"""Profil + bağlam + iskelet → öğretmen ve öğrenci mesajları.

T1 (prompts/teacher_program_v1.md): USER_TEMPLATE blokları (profil, aralıklar, döngü, geri bildirim, iskelet+adaylar,
    kardiyo adayları).
T2 (prompts/teacher_chat_a_v1.md): SYSTEM içindeki {{context_block}} (hedef, ekipman, sakatlık, kaçınma, geri bildirim,
    aktif program, kardiyo, son değişiklikler, revizyon için uygun katalog). Kilo/performans/beslenme bağlamda YOK,
    yalnız araçlarla gelir.

Öğretmen mesajı = SYSTEM + TEACHER_NOTES (few-shot dahil). Öğrenci (eğitim verisi) mesajı = yalnız SYSTEM.
Kod sözleşmesi: boş bloklara "yok" yazılır; her aday satırında bileşik/izole etiketi; boş aday listesi gelmez.

Kullanım:
    uv run python src/prompt_builder.py --spec pilot-T1-05      # pilot setinden bir örneğin promptunu yaz
"""
from __future__ import annotations

import argparse
import random
import re
from pathlib import Path

import pandas as pd

from loads import rep_range
from skeleton import CARDIO_PATH, candidate_ids, cardio_candidates, load_catalog

ROOT = Path(__file__).resolve().parents[1]
SECTION_RE = re.compile(r"^## (SYSTEM|TEACHER_NOTES|USER_TEMPLATE)\s*$", re.M)

PROMPT_FILES = {"T1": "teacher_program_v2.md", "T2": "teacher_chat_a_v3.md", "Q": "teacher_chat_q_v1.md"}

GOAL_TR = {"lose_weight": "kilo vermek", "build_muscle": "kas yapmak", "stay_fit": "formda kalmak",
           "strength": "güç kazanmak", "endurance": "dayanıklılık"}
LEVEL_TR = {"beginner": "başlangıç", "intermediate": "orta", "advanced": "ileri"}
GENDER_TR = {"male": "erkek", "female": "kadın"}
ACCESS_TR = {"gym": "spor salonu (tam erişim)", "both": "ev + spor salonu (tam erişim)", "home": "ev",
             "minimal": "minimal (vücut ağırlığı + direnç bandı)"}
ITEM_TR = {"ab_wheel": "ab wheel", "anchor": "kapı bağlantısı", "back_extension_bench": "hiperekstansiyon sehpası",
           "band": "direnç bandı", "barbell": "barbell", "bench": "sehpa", "board": "board", "cable": "kablo istasyonu",
           "dip_bars": "dips barı", "dumbbell": "dambıl", "ezbar": "EZ bar", "ghd": "GHD", "gripper": "el yayı",
           "kettlebell": "kettlebell", "landmine": "landmine", "machine": "makineler", "preacher_bench": "preacher sehpası",
           "pullup_bar": "barfiks barı", "rack": "squat rack", "smith": "smith makinesi", "step": "step platformu",
           "trap_bar": "trap bar", "wrist_roller": "wrist roller"}
INJURY_TR = {"knee": "diz", "lower_back": "bel", "shoulder": "omuz", "wrist": "bilek"}
AREA_TR = {"chest": "göğüs", "back": "sırt", "shoulders": "omuz", "arms": "kol", "legs": "bacak", "glutes": "kalça",
           "core": "karın/core"}
GROUP_TR = {"chest": "göğüs", "back": "sırt", "legs": "bacak", "glutes": "kalça", "shoulders": "omuz",
            "biceps": "biceps", "triceps": "triceps", "forearms": "ön kol", "core": "karın/core"}
COMPOSITION_TR = {"lean_athletic": "zayıf-atletik", "fit_athletic": "fit-atletik", "average": "ortalama",
                  "soft_high_fat": "yumuşak / yağ oranı yüksekçe", "high_fat": "yağ oranı yüksek"}
CARDIO_PREF_TR = {"likes": "seviyor", "moderate": "orta", "dislikes": "sevmiyor"}
STRESS_TR = {"low": "düşük", "medium": "orta", "high": "yüksek"}
TREND_TR = {"up": "artıyor", "stable": "durağan", "down": "düşüyor", "new": "yeni", "no_recent_record": "4 haftadır kayıt yok"}
DQ_TR = {"none": "yok", "low": "düşük", "medium": "orta", "high": "yüksek"}

# rulebook Bölüm 4
SETS_BY_LEVEL = {"beginner": ((2, 3), (2, 3)), "intermediate": ((3, 4), (2, 4)), "advanced": ((3, 5), (3, 4))}
WEEKLY_CAP = {
    "beginner": {"chest": 14, "back": 14, "glutes": 14, "legs": 18, "shoulders": 10, "biceps": 10, "triceps": 10, "core": 16, "forearms": 8},
    "intermediate": {"chest": 20, "back": 20, "glutes": 20, "legs": 24, "shoulders": 14, "biceps": 14, "triceps": 14, "core": 20, "forearms": 10},
    "advanced": {"chest": 24, "back": 24, "glutes": 24, "legs": 28, "shoulders": 16, "biceps": 16, "triceps": 16, "core": 24, "forearms": 12},
}
# rulebook Bölüm 7
CARDIO_DOSE = {"lose_weight": ((3, 4), (20, 40)), "endurance": ((3, 4), (25, 45)), "stay_fit": ((2, 3), (20, 30)),
               "build_muscle": ((1, 2), (15, 25)), "strength": ((1, 2), (15, 25))}


def load_prompt(kind: str) -> dict[str, str]:
    text = (ROOT / "prompts" / PROMPT_FILES[kind]).read_text(encoding="utf-8")
    parts = SECTION_RE.split(text)
    return {parts[i]: parts[i + 1].strip() for i in range(1, len(parts) - 1, 2)}


def num(x: float | None, digits: int = 1) -> str:
    """Türkçe ondalık: 62.5 → '62,5'; tam sayılar ondalıksız."""
    if x is None:
        return "-"
    if float(x).is_integer():
        return str(int(x))
    return f"{x:.{digits}f}".rstrip("0").rstrip(".").replace(".", ",")


def cardio_dose(profile: dict) -> tuple[tuple[int, int], tuple[int, int]]:
    (lo, hi), dur = CARDIO_DOSE[profile["goal"]]
    if profile["goal"] == "lose_weight" and profile.get("cardio_preference") == "dislikes":
        lo, hi = 2, 2
    return (lo, hi), dur


def _catalog_rows(catalog: pd.DataFrame) -> pd.DataFrame:
    return catalog.set_index("id")


def _cardio_rows() -> pd.DataFrame:
    return pd.read_csv(CARDIO_PATH, dtype=str, keep_default_na=False).set_index("id")


def _names(ids: list[str], rows: pd.DataFrame) -> str:
    return ", ".join(rows.loc[i, "name"] if i in rows.index else i for i in ids)


# =====================================================================================================
# Ortak: profil özeti
# =====================================================================================================
def profile_summary(profile: dict, catalog: pd.DataFrame) -> str:
    rows = _catalog_rows(catalog)
    p = profile
    eq = ACCESS_TR[p["equipment_access"]]
    if p["equipment_access"] in ("home", "minimal"):
        items = [ITEM_TR[i] for i in p["equipment_items"] if i in ITEM_TR]
        eq += f" — mevcut: {', '.join(items) if items else 'yalnız vücut ağırlığı'}"
    lines = [
        f"- Cinsiyet: {GENDER_TR[p['gender']]} · Yaş: {p['age']}",
        f"- Boy: {p['height_cm']} cm · Kilo: {num(p['weight_kg'])} kg"
        + (f" · Hedef kilo: {num(p['target_weight_kg'])} kg" if p.get("target_weight_kg") else "")
        + (f" · Fizik: {COMPOSITION_TR[p['body_composition']]}" if p.get("body_composition") else ""),
        f"- Hedef: {GOAL_TR[p['goal']]} · Seviye: {LEVEL_TR[p['level']]}",
        f"- Haftada {p['days_per_week']} gün"
        + (f" ({', '.join(p['available_days'])})" if p.get("available_days") else "")
        + f" · Seans süresi: {p['session_minutes']} dk",
        f"- Ekipman: {eq}",
        f"- Sakatlık/hassasiyet: {', '.join(INJURY_TR[i] for i in p['injuries']) or 'yok'}",
        f"- Öncelikli bölgeler: {', '.join(AREA_TR[a] for a in p['priority_areas']) or 'yok (dengeli)'}",
        f"- Sevdiği hareketler: {_names(p.get('preferred_exercise_ids', []), rows) or 'belirtilmedi'}",
        f"- Sevmediği hareketler: {_names(p.get('disliked_exercise_ids', []), rows) or 'belirtilmedi'}",
    ]
    extra = []
    if p.get("cardio_preference"):
        extra.append(f"Kardiyo: {CARDIO_PREF_TR[p['cardio_preference']]}")
    if p.get("sleep_hours"):
        extra.append(f"Uyku: ~{num(p['sleep_hours'])} saat")
    if p.get("stress_level"):
        extra.append(f"Stres: {STRESS_TR[p['stress_level']]}")
    if extra:
        lines.append("- " + " · ".join(extra))
    for key, label in (("motivation", "Motivasyon"), ("training_history", "Antrenman geçmişi"),
                       ("lifestyle_notes", "Yaşam tarzı"), ("nutrition_notes", "Beslenme notu"),
                       ("diet_restrictions", "Diyet kısıtı"), ("supplements", "Takviye")):
        if p.get(key):
            lines.append(f"- {label}: {p[key]}")
    return "\n".join(lines)


# =====================================================================================================
# T1
# =====================================================================================================
def ranges_block(profile: dict, task: dict) -> str:
    g, lvl = profile["goal"], profile["level"]
    rc, ri = rep_range(g, lvl, True), rep_range(g, lvl, False)
    (sc, si) = SETS_BY_LEVEL[lvl]
    groups = sorted({s["muscle_group"] for d in task["days"] if not d["recovery"] for s in d["slots"]},
                    key=list(GROUP_TR).index)
    caps = ", ".join(f"{GROUP_TR[x]} {WEEKLY_CAP[lvl][x]}" for x in groups)
    (c_lo, c_hi), (d_lo, d_hi) = cardio_dose(profile)
    intens = "zone2, moderate" + ("" if lvl == "beginner" else ", interval")
    lines = [
        f"- Tekrar: bileşik {rc[0]}-{rc[1]}, izolasyon {ri[0]}-{ri[1]}",
        f"- Set: bileşik {sc[0]}-{sc[1]}, izolasyon {si[0]}-{si[1]}"
        + (" (90 dk seansta bileşiklerde üst uç kullanılabilir)" if profile["session_minutes"] == 90 else ""),
        f"- Haftalık direkt set üst sınırı (kas grubu başına): {caps}. \"yerine\" işaretli slotlar ve toparlanma günü sayılmaz.",
        f"- Kardiyo: haftada {c_lo}-{c_hi} seans, seans başı {d_lo}-{d_hi} dk; yoğunluk: {intens}",
    ]
    if any(d["recovery"] for d in task["days"]):
        lines.append("- Aktif toparlanma günü: set 2, tekrar 12 ile 15 arasında tek sayı, weight_kg null; "
                     "o gün için 20-30 dk recovery_walk (kardiyo seans sayısına dahil değil)")
    return "\n".join(lines)


def cycle_block(ctx: dict, catalog: pd.DataFrame) -> str:
    t = ctx["training"]
    prev = t.get("active_program")   # T1 devam döngüsünde biten program = önceki program
    if ctx["meta"]["cycle"] == "first" or not prev:
        return "İlk program: geçmiş antrenman kaydı yok. cycle_review null, changes_from_previous boş dizi olmalı."
    dq = ctx["data_quality"]
    lines = [f"Döngü {t['cycle_number'] + 1} (önceki program: \"{prev['name']}\", başlangıç {prev['created_at']}).",
             "Önceki program:"]
    for d in prev["days"]:
        lines.append(f"- {d['day_label']}: " + ", ".join(f"{e['name']} {e['sets']}x{e['reps']}" for e in d["exercises"]))
    adh = t.get("observed_adherence") or {}
    lines.append(f"Kayıtlar: son {dq['workout_logging']['window_days']} günde {dq['workout_logging']['logged_sessions']} "
                 f"kayıtlı antrenman (planlanan {dq['workout_logging']['expected_sessions']}); gözlenen program uyumu "
                 f"%{adh.get('percent', '-')}; bu hafta {t['current_week']['workout_count']}, geçen hafta "
                 f"{t['previous_week']['workout_count']} antrenman.")
    perf = t["exercise_performance"][:12]
    if perf:
        lines.append("Hareket performansı (son kayıt · trend: son 28 gün vs önceki 28 gün):")
        for p in perf:
            load = f"{num(p['latest_top_weight_kg'])} kg × {p['latest_top_reps']}" if p["latest_top_weight_kg"] \
                else f"vücut ağırlığı × {p['latest_top_reps']}"
            lines.append(f"- {p['name']} ({p['exercise_id']}): {load}, {p['sessions']} seans, {TREND_TR[p['trend']]}, "
                         f"son {p['latest_performed_at']}")
    else:
        lines.append("Hareket performansı: kayıt yok.")
    b = ctx["body"]
    if b.get("weight_change_kg") is not None:
        m = b["measurements"]
        lines.append(f"Kilo: {num(m[0]['weight_kg'])} → {num(m[-1]['weight_kg'])} kg ({m[0]['date']} - {m[-1]['date']}).")
    lines.append(f"Veri kalitesi: antrenman {DQ_TR[dq['workout_logging']['level']]}, ölçüm "
                 f"{DQ_TR[dq['body_measurements']['level']]}, beslenme {DQ_TR[dq['nutrition_logging']['level']]}.")
    for c in dq.get("cautions", []):
        lines.append(f"Not: {c}")
    return "\n".join(lines)


def feedback_block(ctx: dict) -> str:
    notes = ctx.get("feedback_notes") or []
    return "\n".join(f"- {n}" for n in notes) if notes else "yok"


POOL_CAP = 16


def candidate_pools(task: dict, cap: int = POOL_CAP) -> dict[str, list[str]]:
    """Aynı kas grubunun slotları neredeyse aynı adayları paylaşır → grup başına tek havuz (prompt kısalır).
    Anahtar: "group" veya toparlanma günü için "group@recovery". Sıra: slotlardaki en iyi sıraya göre birleşim.
    validate.py slot kontrolünde aynı havuzları kullanır (model ne gördüyse ona göre denetlenir)."""
    best: dict[str, dict[str, int]] = {}
    for day in task["days"]:
        for slot in day["slots"]:
            key = slot["muscle_group"] + ("@recovery" if day["recovery"] else "")
            ranks = best.setdefault(key, {})
            for pos, cid in enumerate(slot["candidates"]):
                ranks[cid] = min(ranks.get(cid, 99), pos)
    return {k: sorted(v, key=lambda c: (v[c], c))[:cap] for k, v in best.items()}


def slot_pool_key(day: dict, slot: dict) -> str:
    return slot["muscle_group"] + ("@recovery" if day["recovery"] else "")


def skeleton_block(task: dict, catalog: pd.DataFrame) -> str:
    rows = _catalog_rows(catalog)
    loads = task.get("suggested_loads", {})
    pools = candidate_pools(task)
    out = ["Günler ve slotlar (her slot, kas grubunun aday havuzundan bir hareket alır; sıra korunur):"]
    for i, day in enumerate(task["days"], start=1):
        slots = []
        for j, slot in enumerate(day["slots"], start=1):
            head = GROUP_TR[slot["muscle_group"]]
            if "replaced" in slot:
                head += f" (yerine: {GROUP_TR[slot['replaced']]})"
            slots.append(f"{j}. {head}")
        out.append(f"Gün {i} · {day['day_label']}" + (" (aktif toparlanma)" if day["recovery"] else "")
                   + f" · {len(day['slots'])} slot: " + ", ".join(slots))
    out.append("")
    out.append("Aday havuzları (id (ad · ekipman · bileşik|izole · varsa önerilen yük)):")
    for key, ids in pools.items():
        group, _, rec = key.partition("@")
        cands = []
        for cid in ids:
            r = rows.loc[cid]
            parts = [r["name"], r["equipment"], "bileşik" if r["is_compound"] == "true" else "izole"]
            if cid in loads and not rec:
                parts.append(f"önerilen {num(loads[cid]['kg'])} kg × {loads[cid]['reps']}")
            cands.append(f"{cid} ({' · '.join(parts)})")
        out.append(f"- {GROUP_TR[group]}{' (toparlanma günü)' if rec else ''}: " + "; ".join(cands))
    return "\n".join(out)


def cardio_block(profile: dict) -> str:
    rows = _cardio_rows()
    ids = cardio_candidates(profile)
    return "\n".join(f"- {i} ({rows.loc[i, 'name_tr']} · {rows.loc[i, 'modality']} · darbe {rows.loc[i, 'impact']})" for i in ids) \
        or "yok"


def build_t1(profile: dict, ctx: dict, task: dict, catalog: pd.DataFrame | None = None, few_shot: str = "") -> dict:
    catalog = load_catalog() if catalog is None else catalog
    p = load_prompt("T1")
    user = (p["USER_TEMPLATE"]
            .replace("{{profile_summary}}", profile_summary(profile, catalog))
            .replace("{{ranges}}", ranges_block(profile, task))
            .replace("{{cycle_block}}", cycle_block(ctx, catalog))
            .replace("{{feedback_block}}", feedback_block(ctx))
            .replace("{{skeleton_block}}", skeleton_block(task, catalog))
            .replace("{{cardio_block}}", cardio_block(profile)))
    notes = p["TEACHER_NOTES"].replace("{{few_shot}}", few_shot).strip()
    return {
        "teacher_messages": [{"role": "system", "content": p["SYSTEM"] + "\n\n" + notes}, {"role": "user", "content": user}],
        "student_messages": [{"role": "system", "content": p["SYSTEM"]}, {"role": "user", "content": user}],
    }


# =====================================================================================================
# T2
# =====================================================================================================
def revision_catalog(profile: dict, catalog: pd.DataFrame, seed: int | str, per_group: int = 8) -> dict[str, list[str]]:
    """Revizyonda kullanılabilecek uygun katalog: kas grubu başına ≤8 (ekipman, sakatlık, kaçınma filtreli)."""
    rng = random.Random(f"{profile['profile_id']}:{seed}:revcat")
    out = {}
    for g in GROUP_TR:
        ids = candidate_ids(catalog, g, profile, 0 if g in ("legs", "back", "chest", "glutes") else 3, rng)[:per_group]
        if ids:
            out[g] = ids
    return out


def active_cardio(profile: dict, seed: int | str) -> list[dict]:
    rng = random.Random(f"{profile['profile_id']}:{seed}:cardio")
    rows = _cardio_rows()
    ids = cardio_candidates(profile)
    (lo, hi), (d_lo, d_hi) = cardio_dose(profile)
    days = profile.get("available_days") or []
    out = []
    for k in range(rng.randint(lo, hi)):
        cid = rng.choice(ids)
        label = f"{days[k % len(days)]} antrenman sonrası" if days else f"Kardiyo {k + 1}"
        out.append({"cardio_exercise_id": cid, "name": rows.loc[cid, "name_tr"], "schedule_label": label,
                    "duration_min": rng.randrange(d_lo, d_hi + 1, 5),
                    "intensity": "zone2" if profile["level"] == "beginner" or rng.random() < 0.7 else "interval"})
    return out


def context_block(profile: dict, ctx: dict, catalog: pd.DataFrame, rev_catalog: dict[str, list[str]],
                  cardio: list[dict]) -> str:
    rows = _catalog_rows(catalog)
    p = profile
    eq = ACCESS_TR[p["equipment_access"]]
    if p["equipment_access"] in ("home", "minimal"):
        eq += " — " + (", ".join(ITEM_TR[i] for i in p["equipment_items"]) or "yalnız vücut ağırlığı")
    lines = [
        f"Hedef: {GOAL_TR[p['goal']]} · Seviye: {LEVEL_TR[p['level']]} · Haftada {p['days_per_week']} gün, {p['session_minutes']} dk",
        f"Cinsiyet: {GENDER_TR[p['gender']]} · Yaş: {p['age']}",
        f"Ekipman: {eq}",
        f"Sakatlık/hassasiyet: {', '.join(INJURY_TR[i] for i in p['injuries']) or 'yok'}",
        f"Kaçınma listesi: {_names(p.get('disliked_exercise_ids', []), rows) or 'yok'}",
        f"Öncelikli bölgeler: {', '.join(AREA_TR[a] for a in p['priority_areas']) or 'yok'}",
        "Geri bildirim ve notlar: " + ("; ".join(ctx.get("feedback_notes") or []) or "yok"),
    ]
    prog = ctx["training"].get("active_program")
    if prog:
        lines.append(f"Aktif program: \"{prog['name']}\" (döngü {ctx['training']['cycle_number']}, başlangıç {prog['created_at']})")
        lines.append("Günler (gün adı | day_id | hareketler):")
        for d in prog["days"]:
            lines.append(f"- {d['day_label']} | day_id={d['day_id']} | "
                         + ", ".join(f"{e['name']} ({e['exercise_id']})" for e in d["exercises"]))
    else:
        lines.append("Aktif program: yok")
    if cardio:
        lines.append("Aktif kardiyo: " + "; ".join(
            f"{c['schedule_label']} {c['name']} ({c['cardio_exercise_id']}) {c['duration_min']} dk {c['intensity']}" for c in cardio))
    changes = ctx["training"].get("recent_changes") or []
    if changes:
        lines.append("Son program değişiklikleri: " + "; ".join(f"{c['date']} {c['summary']}" for c in changes))
    lines.append("Revizyonda kullanılabilecek uygun katalog (ad | exercise_id | kas | ekipman | tür):")
    for g, ids in rev_catalog.items():
        for i in ids:
            r = rows.loc[i]
            lines.append(f"- {r['name']} | {i} | {GROUP_TR[g]} | {r['equipment']} | "
                         f"{'bileşik' if r['is_compound'] == 'true' else 'izolasyon'}")
    return "\n".join(lines)


def build_t2(profile: dict, ctx: dict, user_message: str, history: list[dict] | None = None,
             catalog: pd.DataFrame | None = None, seed: int | str = 0, few_shot: str = "") -> dict:
    catalog = load_catalog() if catalog is None else catalog
    p = load_prompt("T2")
    rev = revision_catalog(profile, catalog, seed)
    cardio = active_cardio(profile, seed)
    system = p["SYSTEM"].replace("{{context_block}}", context_block(profile, ctx, catalog, rev, cardio))
    notes = p["TEACHER_NOTES"].replace("{{few_shot}}", few_shot).strip()
    convo = list(history or []) + [{"role": "user", "content": user_message}]
    allowed = {i for ids in rev.values() for i in ids}
    if ctx["training"].get("active_program"):
        allowed |= {e["exercise_id"] for d in ctx["training"]["active_program"]["days"] for e in d["exercises"]}
    return {
        "teacher_messages": [{"role": "system", "content": system + "\n\n" + notes}, *convo],
        "student_messages": [{"role": "system", "content": system}, *convo],
        "revision_catalog": rev, "allowed_exercise_ids": sorted(allowed), "active_cardio": cardio,
    }


# =====================================================================================================
# T2 kullanıcı mesajı üreticisi (prompts/teacher_chat_q_v1.md)
# =====================================================================================================
def build_q(profile: dict, ctx: dict, spec: dict, category_info: dict, catalog: pd.DataFrame | None = None) -> list[dict]:
    catalog = load_catalog() if catalog is None else catalog
    p = load_prompt("Q")
    prog = ctx["training"].get("active_program")
    if prog:
        prog_txt = "\n".join(f"- {d['day_label']}: " + ", ".join(e["name"] for e in d["exercises"]) for d in prog["days"])
    else:
        prog_txt = "yok"
    perf = ctx["training"]["exercise_performance"][:6]
    perf_txt = ", ".join(p_["name"] for p_ in perf) or "kayıt yok"
    style = {"clean": "düzgün yazım, tam cümleler", "casual": "günlük dil, küçük harf, kısa; ara sıra emoji olabilir",
             "typos": "yazım hataları, Türkçe karakter eksik (ı→i, ş→s), kısaltmalar (bi, nbr, tmm)"}[profile["text_style"]]
    user = (p["USER_TEMPLATE"]
            .replace("{{persona}}", profile_summary(profile, catalog))
            .replace("{{active_program}}", prog_txt)
            .replace("{{logged_exercises}}", perf_txt)
            .replace("{{category}}", spec["category"])
            .replace("{{category_description}}", category_info["description"])
            .replace("{{category_example}}", category_info.get("example") or "-")
            .replace("{{style}}", style)
            .replace("{{history_turns}}", str(spec["history_turns"])))
    return [{"role": "system", "content": p["SYSTEM"]}, {"role": "user", "content": user}]


if __name__ == "__main__":
    import sys
    sys.path.insert(0, str(Path(__file__).parent))
    from context_gen import generate_context, performance_for_loads
    from sampler import pilot_set
    from skeleton import build_task

    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--spec", default="pilot-T1-05")
    args = parser.parse_args()
    cat = load_catalog()
    spec = next(s for s in pilot_set() if s["id"] == args.spec)
    ctx = generate_context(spec["profile"], cycle=spec["cycle"], pattern=spec["pattern"], quality=spec["quality"],
                           has_active_program=spec["has_active_program"], seed=spec["seed"], catalog=cat)
    if spec["task"] == "T1":
        task = build_task(spec["profile"], cat, seed=spec["seed"], performance=performance_for_loads(ctx) or None)
        msgs = build_t1(spec["profile"], ctx, task, cat)["teacher_messages"]
    else:
        msgs = build_t2(spec["profile"], ctx, "Bench press'te ilerliyor muyum?", catalog=cat, seed=spec["seed"])["teacher_messages"]
    for m in msgs:
        print(f"===== {m['role']} ({len(m['content'])} karakter)\n{m['content']}\n")
