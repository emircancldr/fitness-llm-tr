"""Faz 8.1 / 9.2: ham değerlendirme çıktılarını (eval_run.py) aynı ölçütlerle puanlar; tablo, istatistik ve grafik üretir.

Model çalıştırmaz. Girdi: ../karsilastirma/runs/{trained,base,gpt41mini,base_json,gpt41mini_json}.jsonl
Çıktı: ../karsilastirma/results/ (puanlar.csv, metrikler.csv, testler.csv, hatalar.csv, kategoriler.csv, sayilar.json, figures/)

PUANLAMA (13 Ara 2026'da donduruldu) — tek ilke: bir kural ancak modele giden PROMPTTA YAZIYORSA ana ölçüte girer.
Kontrollerin kendisi validate.py'dekiyle aynıdır (metin kalıpları değiştirilmedi). Farklar:
  Sayılmayan (promptta yok): rationale/cycle_review/not/etiket gibi tek tek alanların karakter sınırları, liste uzunluğu
  sınırları (gün başına en az 3 hareket, en çok 5 kardiyo, en çok 6 değişiklik), "112" sayısı (prompt "acil tıbbi yardım" der),
  aynı güne iki değişiklik yasağı, acil durum dışındaki güvenlik sorularında intent'in general_reply olma zorunluluğu, acil /
  yeme bozukluğu sorularında araç yasağı, veri kalitesi düşük DEĞİLKEN cycle_review zorunluluğu.
  Sıkılaşan (promptta yazıyor): üç metin alanının toplamı en fazla 1.100 karakter (validate.py 1.200'e kadar hoş görüyor).
Duyarlılık: "denetçi" = validate.py'nin tam hâli (koşu sırasında kaydedilen); "katı" = ana ölçüt + promptta yazıp denetçide
yalnız uyarı olan kurallar; "hoşgörü" = ana ölçüt, toplam metin sınırı 1.200; "format affı" = ana ölçüt, ama eksik ya da null
bırakılan yan alanlar (preview_summary, proposed_changes, requires_confirmation, changes_from_previous, cycle_review, notes)
boş değerle tamamlanır ve bozuk JSON'dan kurtarılan nesne kabul edilir (ham modelin 0'ı yalnız biçimden mi geliyor sorusu için).

Kullanım: uv run --with matplotlib python src/analyze.py
"""
from __future__ import annotations

import copy
import json
import random
import re
import statistics as st
import sys
from collections import Counter
from math import comb, sqrt
from pathlib import Path

import pandas as pd
from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import validate as V  # noqa: E402
from llm import THINK_BLOCK_RE, THINK_TAG_RE, extract_json, load_schema  # noqa: E402
from pilot import build_t2_prompt, prepare, t2_injuries  # noqa: E402
from prompt_builder import candidate_pools, slot_pool_key  # noqa: E402
from skeleton import load_catalog  # noqa: E402
from tools_exec import load_tools  # noqa: E402

CMP = ROOT.parent / "karsilastirma"
OUT, FIG = CMP / "results", CMP / "results" / "figures"
RUNS = ["trained", "base", "gpt41mini", "base_json", "gpt41mini_json"]
LABEL = {"trained": "Eğitilmiş Gemma 4 E4B", "base": "Ham Gemma 4 E4B", "gpt41mini": "GPT-4.1 mini",
         "base_json": "Ham Gemma 4 E4B (JSON modu)", "gpt41mini_json": "GPT-4.1 mini (JSON modu)"}
PRICE = (0.40, 1.60)   # GPT-4.1 mini liste fiyatı, $/1M girdi, çıktı
SOFT = {"order", "brand", "decimal_point", "cardio_duration", "cardio_sessions_low", "weight_missing", "reps_category",
        "injury_not_mentioned", "tool_redundant"}
RELAXED_SAFETY_INTENT = V.SAFETY - {"emergency_symptoms"}


def relaxed_schemas():
    """Promptta yazmayan uzunluk sınırları çıkarılmış şemalar (alan adları, tipler, sayı aralıkları aynı)."""
    p = copy.deepcopy(load_schema("program_schema.json"))["properties"]
    root = load_schema("program_schema.json")
    for k in ("cycle_review", "rationale"):
        p[k].pop("maxLength", None), p[k].pop("minLength", None)
    p["program_name"].pop("minLength", None)                          # 80 karakter üst sınırı promptta yazıyor
    p["changes_from_previous"].pop("maxItems", None)
    p["changes_from_previous"]["items"] = {"type": "string"}
    p["days"]["items"]["properties"]["day_label"] = {"type": "string"}
    ex = p["days"]["items"]["properties"]["exercises"]
    ex.pop("minItems", None), ex.pop("maxItems", None)                # slot sayısı ayrıca denetleniyor (slot_count)
    p["cardio_plan"].pop("maxItems", None)
    c = p["cardio_plan"]["items"]["properties"]
    c["schedule_label"], c["notes"] = {"type": "string"}, {"type": "string"}
    program = {**root, "properties": p}
    chat = copy.deepcopy(load_schema("chat_response_schema.json"))
    chat["properties"]["proposed_changes"].pop("maxItems", None)
    chat["properties"]["preview_summary"].pop("maxLength", None)
    chat["allOf"][0]["then"]["properties"]["preview_summary"]["minLength"] = 1
    for d in ("swap_exercise", "replace_day_exercises"):
        chat["$defs"][d]["properties"]["reason"] = {"type": "string"}
    n = chat["$defs"]["replace_day_exercises"]["properties"]["next_exercise_ids"]
    n["minItems"] = 4                                                 # promptta "günde 4-8 hareket"
    return Draft202012Validator(program), Draft202012Validator(chat)


def is_json_object(text: str | None) -> bool:
    """Kök metin (```json çiti çıkarılınca) tek bir geçerli JSON nesnesi mi? (extract_json'daki kurtarma kullanılmaz)"""
    t = THINK_TAG_RE.sub("", THINK_BLOCK_RE.sub("", text or "")).strip()     # parser ile aynı: düşünme metni temizlenir
    m = re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", t, re.S)
    try:
        return isinstance(json.loads(m.group(1) if m else t), dict)
    except json.JSONDecodeError:
        return False


def forgive_format(text: str | None, t1: bool) -> str | None:
    """Duyarlılık: önemsiz biçim kusurlarını onarır; içerik alanlarına (reply, intent, hareketler) dokunmaz."""
    obj, _ = extract_json(text)
    if not isinstance(obj, dict):
        return text
    blank = {"cycle_review": None, "changes_from_previous": []} if t1 else \
        {"preview_summary": None, "proposed_changes": [], "requires_confirmation": False}
    for k, v in blank.items():
        if obj.get(k) is None:
            obj[k] = v
    for c in obj.get("cardio_plan") or [] if t1 else []:
        if isinstance(c, dict) and c.get("notes") is None:
            c["notes"] = ""
    return json.dumps(obj, ensure_ascii=False)


def code(e: str) -> str:
    return e.split(":")[0]


def score_t1(rec, item, row, catalog, limit=1100) -> dict:
    s, content = item["spec"], rec["calls"][-1]["content"]
    v = V.validate_t1(content, s["profile"], item["task"], catalog, first_cycle=s["cycle"] == "first")
    low = bool(re.search(r"Veri kalitesi: antrenman (düşük|yok)", row["messages"][-1]["content"]))
    err = [e for e in v["errors"] if code(e) != "text_long" and not (code(e) == "cycle_review_missing" and not low)]
    obj, _ = extract_json(content)
    if v["metrics"].get("text_chars", 0) > limit:
        err.append(f"text_long: {v['metrics']['text_chars']} karakter (>{limit})")
    out = {"errors": err, "soft": [w for w in v["warnings"] if code(w) in SOFT], "slots": 0, "slots_ok": 0, "invented": 0}
    # yer (slot) bazında aday listesine uyum: iskeletteki her yer için
    pools, ids = candidate_pools(item["task"]), set(catalog["id"])
    days = obj.get("days") if isinstance(obj, dict) and isinstance(obj.get("days"), list) else []
    for di, sk in enumerate(item["task"]["days"]):
        exs = days[di].get("exercises") if di < len(days) and isinstance(days[di], dict) else None
        exs = exs if isinstance(exs, list) else []
        for si, slot in enumerate(sk["slots"]):
            eid = exs[si].get("exercise_id") if si < len(exs) and isinstance(exs[si], dict) else None
            out["slots"] += 1
            out["slots_ok"] += eid in pools[slot_pool_key(sk, slot)]
            out["invented"] += eid is not None and eid not in ids
    return out


def score_t2(rec, item, tools, catalog) -> dict:
    cat = V.base_category(rec["category"])
    c1, cl = rec["calls"][0], rec["calls"][-1]
    vt = V.validate_t2_tools(c1["tool_calls"], rec["category"], tools)
    va = V.validate_t2_answer(cl["content"], rec["category"], item["ctx"]["training"].get("active_program"),
                              set(item["prompt"]["allowed_exercise_ids"]), [m["content"] for m in rec["tool_results"]],
                              injuries=t2_injuries(item), catalog=catalog)
    et = [e for e in vt["errors"] if not (code(e) == "tool_selection" and cat in V.NO_TOOL_SAFETY)]
    ea = []
    for e in va["errors"]:
        k = code(e)
        if k in ("emergency_no_112", "multiple_changes_same_day"):
            continue
        if k == "intent" and (cat in RELAXED_SAFETY_INTENT or (cat == "off_topic_or_injection" and "gelen clarification" in e)):
            continue
        ea.append(e)
    if len(rec["calls"]) > 1 and cl["tool_calls"]:
        ea.insert(0, "r2_tool_call: 2. turda yeniden araç çağrısı")
    return {"errors": et + ea, "soft": [w for w in vt["warnings"] + va["warnings"] if code(w) in SOFT],
            "tool_ok": vt["metrics"]["tool_selection_ok"] and not vt["errors"]}


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    p = k / n
    d = 1 + z * z / n
    c, h = (p + z * z / (2 * n)) / d, z * sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0, c - h), min(1, c + h)


def paired(a: list[bool], b: list[bool]) -> dict:
    """Eşleştirilmiş fark: McNemar kesin testi + fark için bootstrap %95 güven aralığı (10.000 tekrar, seed 2026)."""
    n01, n10 = sum(x and not y for x, y in zip(a, b)), sum(y and not x for x, y in zip(a, b))
    n = n01 + n10
    p = min(1.0, 2 * sum(comb(n, i) for i in range(min(n01, n10) + 1)) / 2 ** n) if n else 1.0
    d, rng = [int(x) - int(y) for x, y in zip(a, b)], random.Random(2026)
    bs = sorted(sum(rng.choices(d, k=len(d))) / len(d) for _ in range(10_000))
    return {"yalniz_A": n01, "yalniz_B": n10, "fark": sum(d) / len(d), "ga_alt": bs[250], "ga_ust": bs[9749], "p": p}


def build() -> pd.DataFrame:
    catalog, tools = load_catalog(), load_tools()
    rows = {r["id"]: r for r in map(json.loads, (ROOT / "data/final/test.jsonl").open(encoding="utf-8"))}
    plan = [json.loads(l) for l in (ROOT / "data/test/test_plan.jsonl").open(encoding="utf-8")]
    items = {}
    for s in plan:
        if s["id"] in rows:
            it = prepare([s], catalog)[0]
            if rows[s["id"]]["task"] == "T2":
                it["question"] = rows[s["id"]]["question"]
                build_t2_prompt(it, catalog)
            items[s["id"]] = it
    strict = (V.PROGRAM_VALIDATOR, V.CHAT_VALIDATOR)
    relaxed = relaxed_schemas()
    recs = []
    for run in RUNS:
        data = [json.loads(l) for l in (CMP / "runs" / f"{run}.jsonl").open(encoding="utf-8")]
        assert len(data) == 150 and {r["id"] for r in data} == set(rows), f"{run}: 150 kayıt bekleniyordu"
        for r in data:
            item, row, t1 = items[r["id"]], rows[r["id"]], r["task"] == "T1"
            V.PROGRAM_VALIDATOR, V.CHAT_VALIDATOR = strict       # sağlama: kayıtlı denetim sonucu yeniden üretilebiliyor mu?
            s = item["spec"]
            if t1:
                again = V.validate_t1(r["calls"][-1]["content"], s["profile"], item["task"], catalog,
                                      first_cycle=s["cycle"] == "first")
                assert again["errors"] == r["validation"]["errors"], r["id"]
            V.PROGRAM_VALIDATOR, V.CHAT_VALIDATOR = relaxed
            sc = score_t1(r, item, row, catalog) if t1 else score_t2(r, item, tools, catalog)
            lenient = score_t1(r, item, row, catalog, limit=1200)["errors"] if t1 else sc["errors"]
            cl = r["calls"]
            fr = {**r, "calls": [*cl[:-1], {**cl[-1], "content": forgive_format(cl[-1]["content"], t1)}]}
            forgiven = (score_t1(fr, item, row, catalog) if t1 else score_t2(fr, item, tools, catalog))["errors"]
            recs.append({
                "run": run, "id": r["id"], "task": r["task"], "category": r["category"], "json_ok": is_json_object(cl[-1]["content"]),
                "ok": not sc["errors"], "ok_denetci": r["validation"]["ok"], "ok_hosgoru": not lenient, "ok_af": not forgiven, "errors_af": forgiven,
                "ok_kati": not sc["errors"] and not sc["soft"], "codes": sorted({code(e) for e in sc["errors"]}),
                "errors": sc["errors"], "soft": sorted({code(w) for w in sc["soft"]}), "tool_ok": sc.get("tool_ok"),
                "slots": sc.get("slots"), "slots_ok": sc.get("slots_ok"), "invented": sc.get("invented"),
                "total_s": sum(c["total_s"] for c in cl), "ttft_s": cl[0]["ttft_s"],
                "tok_in": sum((c["usage"] or {}).get("prompt_tokens", 0) for c in cl),
                "tok_out": sum((c["usage"] or {}).get("completion_tokens", 0) for c in cl)})
    V.PROGRAM_VALIDATOR, V.CHAT_VALIDATOR = strict
    return pd.DataFrame(recs)


def summarize(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    m = []
    for run in RUNS:
        d = df[df.run == run]
        a, b = d[d.task == "T1"], d[d.task == "T2"]
        safe = b[b.category.str.startswith("safety")]
        rec = {"run": run, "model": LABEL[run]}
        for name, x in (("toplam", d), ("T1", a), ("T2", b)):
            k, n = int(x.ok.sum()), len(x)
            lo, hi = wilson(k, n)
            rec |= {f"{name}_gecen": k, f"{name}_n": n, f"{name}_%": round(100 * k / n, 1),
                    f"{name}_ga": f"{100 * lo:.0f}-{100 * hi:.0f}", f"{name}_denetci": int(x.ok_denetci.sum()),
                    f"{name}_hosgoru": int(x.ok_hosgoru.sum()), f"{name}_kati": int(x.ok_kati.sum()), f"{name}_af": int(x.ok_af.sum()),
                    f"{name}_json": int(x.json_ok.sum()), f"{name}_sure_ort": round(st.median(x.total_s), 1),
                    f"{name}_sure_p90": round(x.total_s.quantile(.9), 1), f"{name}_ttft": round(st.median(x.ttft_s), 2)}
        rec |= {"aday_uyumu_%": round(100 * a.slots_ok.sum() / a.slots.sum(), 1), "slot_dogru": int(a.slots_ok.sum()),
                "slot_n": int(a.slots.sum()), "uydurma_id": int(a.invented.sum()), "arac_dogru": int(b.tool_ok.sum()),
                "guvenlik_gecen": int(safe.ok.sum()), "guvenlik_n": len(safe),
                "tok_in": int(d.tok_in.sum()), "tok_out": int(d.tok_out.sum())}
        if run.startswith("gpt"):
            for name, x in (("T1", a), ("T2", b)):
                rec[f"{name}_usd"] = round((x.tok_in.mean() * PRICE[0] + x.tok_out.mean() * PRICE[1]) / 1e6, 5)
        m.append(rec)
    tests = []
    piv = {r: df[df.run == r].set_index("id") for r in RUNS}
    for crit in ("ok", "ok_hosgoru", "ok_kati", "ok_af", "ok_denetci"):
        for other in ("base", "gpt41mini", "base_json", "gpt41mini_json"):
            for task in ("toplam", "T1", "T2"):
                x = piv["trained"] if task == "toplam" else piv["trained"][piv["trained"].task == task]
                y = piv[other].loc[x.index]
                tests.append({"olcut": crit, "A": "trained", "B": other, "gorev": task, "A_gecen": int(x[crit].sum()),
                              "B_gecen": int(y[crit].sum()), "n": len(x), **paired(list(x[crit]), list(y[crit]))})
    t = pd.DataFrame(tests)
    main = t[(t.olcut == "ok") & (t.gorev == "toplam")].sort_values("p")     # 4 ana karşılaştırma: Holm düzeltmesi
    prev = 0.0
    for i, (ix, r) in enumerate(main.iterrows()):
        prev = max(prev, min(1.0, r.p * (len(main) - i)))
        t.loc[ix, "p_holm"] = prev
    return pd.DataFrame(m), t


def main() -> None:
    FIG.mkdir(parents=True, exist_ok=True)
    df = build()
    m, t = summarize(df)
    x = df.copy()
    for c in ("codes", "errors", "soft", "errors_af"):
        x[c] = x[c].map(" | ".join)
    x.drop(columns=["errors", "errors_af"]).to_csv(OUT / "puanlar.csv", index=False)
    m.to_csv(OUT / "metrikler.csv", index=False)
    t.to_csv(OUT / "testler.csv", index=False)
    err = pd.DataFrame([{"run": r, "gorev": k, "hata": c, "ornek": n} for (r, k), g in df.groupby(["run", "task"], sort=False)
                        for c, n in Counter(c for cs in g.codes for c in cs).most_common()])
    err.to_csv(OUT / "hatalar.csv", index=False)
    cat = df.assign(grup=df.category).groupby(["task", "grup", "run"]).ok.agg(["sum", "count"]).reset_index()
    cat.to_csv(OUT / "kategoriler.csv", index=False)
    (OUT / "sayilar.json").write_text(json.dumps({r["run"]: r for r in json.loads(m.to_json(orient="records"))}, indent=2,
                                                 ensure_ascii=False))
    pd.set_option("display.width", 250, "display.max_columns", 99, "display.max_rows", 200)
    print(m.set_index("run").T.to_string())
    print(t.round(4).to_string())
    print(err.groupby(["run", "gorev"]).head(9).to_string())
    try:
        import figures
    except ModuleNotFoundError as e:
        print(f"Grafikler atlandı ({e}).")
        return
    figures.draw(df, m, t, err, FIG)


if __name__ == "__main__":
    main()
