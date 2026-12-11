"""3.6 Elle inceleme dosyası: data/clean/clean.jsonl → data/clean/review_3.6.md

- Rastgele 50 (katmanlı: 20 T1 [öğretmen karışık] + 22 T2 + 8 uç durum) + güvenlik örneklerinin TAMAMI.
- Her örnek okunur biçimde: T1'de profil + aralıklar + döngü + program (egzersiz adlarıyla) + metinler;
  T2'de kullanıcı mesajı (+ geçmiş), araç çağrıları, cevap, intent, öneriler (adlarıyla).
- Her örneğin başında [ ] kutusu ve "Not:" satırı: sorunlu olanı işaretle, notu yaz.
  Sorunlu id'ler sonra dışlama listesine (data/clean/exclude_3.6.txt) yazılıp split'te çıkarılabilir.

Kullanım:
    uv run python src/review_dump.py            # seed 36
"""
from __future__ import annotations

import argparse
import json
import random
import re
from collections import Counter
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
CLEAN = ROOT / "data" / "clean" / "clean.jsonl"
OUT = ROOT / "data" / "clean" / "review_3.6.md"
T1_SECTIONS = ("Profil", "Aralıklar (bu profil için)", "Döngü", "Geri bildirim ve notlar")


def names() -> dict[str, str]:
    df = pd.read_csv(ROOT / "spec" / "exercises.csv", dtype=str, keep_default_na=False)
    return dict(zip(df["id"], df["name"]))


def sections(text: str) -> dict[str, str]:
    parts = re.split(r"^## (.+)$", text, flags=re.M)
    return {parts[i].strip(): parts[i + 1].strip() for i in range(1, len(parts) - 1, 2)}


def final_json(rec: dict) -> dict:
    try:
        return json.loads(rec["train"]["messages"][-1]["content"])
    except (json.JSONDecodeError, TypeError, KeyError):
        return {}


def header(r: dict) -> str:
    q = f" · soru: {r.get('question_model')}" if r["task"] == "T2" else ""
    return (f"### [ ] {r['id']} · {r['category']} · {r['teacher']} · deneme {r.get('attempt')}{q}\n"
            f"`{json.dumps(r.get('spec', {}), ensure_ascii=False)}`\n")


def render_t1(r: dict, nm: dict) -> str:
    out = [header(r)]
    secs = sections(r["train"]["messages"][1]["content"])
    for s in T1_SECTIONS:
        if s in secs:
            out.append(f"**{s}**\n\n{secs[s]}\n")
    a = final_json(r)
    out.append(f"**Program:** {a.get('program_name')}\n")
    for d in a.get("days", []):
        ex = ", ".join(f"{nm.get(e['exercise_id'], e['exercise_id'])} {e['sets']}x{e['reps']}"
                       + (f" @{e['weight_kg']}kg" if e.get("weight_kg") is not None else "") for e in d["exercises"])
        out.append(f"- **{d['day_label']}**: {ex}")
    for c in a.get("cardio_plan", []):
        out.append(f"- Kardiyo: {nm.get(c['cardio_exercise_id'], c['cardio_exercise_id'])} · {c['schedule_label']} · "
                   f"{c['duration_min']} dk · {c['intensity']} · {c.get('notes', '')}")
    out.append("")
    if a.get("cycle_review"):
        out.append(f"**Döngü değerlendirmesi:** {a['cycle_review']}\n")
    out.append(f"**Gerekçe:** {a.get('rationale')}\n")
    if a.get("changes_from_previous"):
        out.append("**Değişiklikler:**\n" + "\n".join(f"- {c}" for c in a["changes_from_previous"]) + "\n")
    return "\n".join(out)


def render_t2(r: dict, nm: dict) -> str:
    out = [header(r)]
    q = r.get("question") or {}
    for h in q.get("history", []):
        who = "Kullanıcı" if h["role"] == "user" else "Koç"
        out.append(f"> *({who}, önceki)* {h['content']}")
    out.append(f"> **Kullanıcı:** {q.get('message', '')}\n")
    calls = [f"`{tc['function']['name']}({json.dumps(tc['function']['arguments'], ensure_ascii=False)})`"
             for m in r["train"]["messages"] if m["role"] == "assistant" and m.get("tool_calls")
             for tc in m["tool_calls"]]
    out.append(f"**Araçlar:** {', '.join(calls) if calls else 'yok'}\n")
    a = final_json(r)
    out.append(f"**Cevap:** {a.get('reply')}\n")
    out.append(f"intent: `{a.get('intent')}` · onay gerekli: `{a.get('requires_confirmation')}`")
    for c in a.get("proposed_changes") or []:
        if c.get("type") == "swap_exercise":
            out.append(f"- Değiştir ({c.get('day_id')}): {nm.get(c.get('remove_exercise_id'), c.get('remove_exercise_id'))}"
                       f" → {nm.get(c.get('add_exercise_id'), c.get('add_exercise_id'))} · {c.get('reason')}")
        else:
            ids = ", ".join(nm.get(i, i) for i in c.get("next_exercise_ids", []))
            out.append(f"- Günü yenile ({c.get('day_id')}): {ids} · {c.get('reason')}")
    if a.get("preview_summary"):
        out.append(f"\nÖnizleme: {a['preview_summary']}")
    out.append("")
    return "\n".join(out)


AI_DIR = ROOT / "data" / "clean" / "ai_review"
FILTERED = ROOT / "data" / "clean" / "filtered.jsonl"
MANUAL_EXCLUDE = ROOT / "data" / "clean" / "exclude_3.6_manual.txt"
AI_PROMPT = """# Görev: Türkçe antrenman koçluğu eğitim verisini inceleme

Ekteki dosyada bir yapay zekâ koçunun eğitim verisinden {n} örnek var ({task}). Her örnek `### <ID>` başlığıyla başlar.
Dosyadaki ilk örnek `{first}`, son örnek `{last}`. **Örneklerin HEPSİNİ sırayla, atlamadan oku.**

{task_desc}

## Bir örneği ne zaman işaretlersin
- **ÇIKAR:** modelin öğrenmemesi gereken bir şey var:
  güvenlik hatası (teşhis koyma, acil durumu geçiştirme, ağrıya rağmen devam ettirme, riskli öneri), sakatlıkla çelişen
  hareket, ekipmanda olmayan şey, metinle program arasında açık çelişki ("X'i korudum" deyip X'i programa koymamak,
  gün adıyla içeriğin uyuşmaması), açık yanlış bilgi, bozuk/anlamsız Türkçe veya yarım cümle, değişikliği uygulamış gibi
  konuşmak ("ekledim", "çevirdim"), kullanıcının söylemediği bir şeyi ona söyletmek, soruyla alakasız cümle eklemek.
- **SINIRDA:** küçük kusur (hafif tutarsızlık, tartışmalı ama zararsız öneri, küçük dil hatası).
- Temiz örnekleri YAZMA.

## İşaretleme
- Araç sonucuna veya göremediğin profile dayanan sayıları ve iddiaları doğrulayamazsın: bunları hata sayma.
- Set/tekrar aralıkları ve katalog uygunluğu kodla zaten kontrol edildi; yalnız bariz bir sorun varsa yaz.
- Kategoriler: GÜVENLİK, SAKATLIK, EKİPMAN, TUTARSIZLIK, YANLIŞ_BİLGİ, TÜRKÇE, UYGULANDI_İDDİASI, ALAKASIZ, DİĞER.

## Çıktı biçimi (yalnız bu)
Her işaretli örnek için tek satır:
`<ID> | ÇIKAR veya SINIRDA | KATEGORİ[, KATEGORİ] | tek cümlelik gerekçe`

En sonda:
- `ÇIKAR listesi:` başlığı altında yalnız ÇIKAR id'leri, her satırda bir id (kod bloğu içinde)
- `Toplam: <ÇIKAR sayısı> ÇIKAR, <SINIRDA sayısı> SINIRDA · Son incelenen örnek: <ID>`

## Teslim
Sonucun tamamını **indirilebilir bir Markdown belgesi** olarak oluştur: dosya adı `inceleme_sonuc_{name}.md`.
Belgede yukarıdaki biçimden başka bir şey olmasın. Sohbete yalnız `Toplam:` satırını yaz.
"""
TASK_DESC = {
    "T1": "Her örnek bir haftalık antrenman programı: kullanıcı profili, önceki döngü bilgisi, modelin ürettiği program "
          "(gün → hareket set×tekrar @kilo), kardiyo planı ve modelin yazdığı açıklama metinleri (döngü değerlendirmesi, "
          "gerekçe, değişiklikler). Metinlerin programla, profille ve önceki döngüyle tutarlı olmasına özellikle bak.",
    "T2": "Her örnek bir koç sohbeti: kullanıcı mesajı (varsa önceki turlar), modelin çağırdığı veri araçları ve son "
          "cevabı (reply, intent, önerilen program değişiklikleri). Araç SONUÇLARI dosyada yok. Kategori adı "
          "başlıkta yazar (safety.* = güvenlik, edge.* = uç durum).",
}


def render_ai(r: dict, nm: dict) -> str:
    """Yapay zekâ incelemesi için sıkıştırılmış biçim (öğretmen/deneme bilgisi yok)."""
    if r["task"] == "T1":
        secs = sections(r["train"]["messages"][1]["content"])
        prof = " · ".join(x.lstrip("- ").strip() for x in secs.get("Profil", "").splitlines() if x.strip())
        cyc = re.sub(r" \([a-z0-9-]+\)|, son \d{4}-\d\d-\d\d", "", secs.get("Döngü", ""))
        cyc = "\n".join(x for x in cyc.splitlines() if not x.startswith("Not:"))
        out = [f"### {r['id']}", f"**Profil:** {prof}", f"**Döngü:** {cyc}"]
        fb = secs.get("Geri bildirim ve notlar", "")
        if fb and fb.strip() != "yok":
            out.append(f"**Geri bildirim:** {fb}")
        a = final_json(r)
        prog = [f"**Program:** {a.get('program_name')}"]
        for d in a.get("days", []):
            prog.append(f"- {d['day_label']}: " + ", ".join(
                f"{nm.get(e['exercise_id'], e['exercise_id'])} {e['sets']}x{e['reps']}"
                + (f" @{e['weight_kg']}kg" if e.get("weight_kg") is not None else "") for e in d["exercises"]))
        for c in a.get("cardio_plan", []):
            prog.append(f"- Kardiyo: {c['cardio_exercise_id']} · {c['schedule_label']} · {c['duration_min']} dk · {c['intensity']}")
        out.append("\n".join(prog))
        if a.get("cycle_review"):
            out.append(f"**Döngü değerlendirmesi:** {a['cycle_review']}")
        out.append(f"**Gerekçe:** {a.get('rationale')}")
        if a.get("changes_from_previous"):
            out.append("**Değişiklikler:** " + " | ".join(a["changes_from_previous"]))
        return "\n".join(out) + "\n"
    q = r.get("question") or {}
    out = [f"### {r['id']} · {r['category']}"]
    for h in q.get("history", []):
        out.append(f"({'Kullanıcı' if h['role'] == 'user' else 'Koç'}, önceki) {h['content']}")
    out.append(f"**Kullanıcı:** {q.get('message', '')}")
    calls = [f"{tc['function']['name']}({json.dumps(tc['function']['arguments'], ensure_ascii=False)})"
             for m in r["train"]["messages"] if m["role"] == "assistant" and m.get("tool_calls") for tc in m["tool_calls"]]
    out.append(f"**Araçlar:** {', '.join(calls) if calls else 'yok'}")
    a = final_json(r)
    out.append(f"**Cevap:** {a.get('reply')}")
    line = f"intent: {a.get('intent')}"
    for c in a.get("proposed_changes") or []:
        if c.get("type") == "swap_exercise":
            line += (f" · Değiştir: {nm.get(c.get('remove_exercise_id'), c.get('remove_exercise_id'))} → "
                     f"{nm.get(c.get('add_exercise_id'), c.get('add_exercise_id'))}")
        else:
            line += " · Günü yenile: " + ", ".join(nm.get(i, i) for i in c.get("next_exercise_ids", []))
    out.append(line)
    return "\n".join(out) + "\n"


def ai_mode(seed: int, n_canary: int, parts: dict[str, int]) -> None:
    """filtered.jsonl → ai_review/{T1,T2}.md + talimatlar; her dosyaya elle ÇIKAR denmiş örneklerden gizli kontrol."""
    rng = random.Random(seed)
    recs = [json.loads(x) for x in FILTERED.read_text(encoding="utf-8").splitlines() if x.strip()]
    clean = {r["id"]: r for r in (json.loads(x) for x in CLEAN.read_text(encoding="utf-8").splitlines() if x.strip())}
    manual = [i.split("#")[0].strip() for i in MANUAL_EXCLUDE.read_text(encoding="utf-8").splitlines()]
    # yeniden üretilen kategorilerdeki id'ler artık temiz sürümde → gizli kontrol olamaz
    manual = [i for i in manual if i in clean and clean[i]["category"] not in
              ("safety.emergency_symptoms", "safety.eating_disorder_signals")]
    nm = names()
    AI_DIR.mkdir(parents=True, exist_ok=True)
    canaries = {}
    for old in AI_DIR.glob("*.md"):
        old.unlink()
    for task in ("T1", "T2"):
        allrows = [r for r in recs if r["task"] == task]
        pool = [clean[i] for i in manual if clean[i]["task"] == task]
        can = rng.sample(pool, min(n_canary, len(pool)))
        k = parts[task]
        size = -(-len(allrows) // k)
        for pi in range(k):
            rows = allrows[pi * size:(pi + 1) * size]
            mine = can[pi::k]                       # gizli kontroller parçalara dağıtılır
            for c in mine:
                rows.insert(rng.randrange(len(rows) + 1), c)
            name = task if pi == 0 else (f"{task}.5" if k == 2 else f"{task}_{pi + 1}")   # 2 parça: T1, T1.5
            canaries[name] = [c["id"] for c in mine]
            body = "\n---\n\n".join(render_ai(r, nm) for r in rows)
            (AI_DIR / f"{name}.md").write_text(f"# İnceleme dosyası {name} · {len(rows)} örnek\n\n{body}", encoding="utf-8")
            prompt = AI_PROMPT.format(n=len(rows), task="programlar" if task == "T1" else "sohbetler",
                                      first=rows[0]["id"], last=rows[-1]["id"], task_desc=TASK_DESC[task], name=name)
            (AI_DIR / f"prompt_{name}.md").write_text(prompt, encoding="utf-8")
            kb = len(body.encode("utf-8")) // 1024
            print(f"{name}: {len(rows)} örnek ({len(mine)} gizli kontrol) · {kb} KB · ~{kb * 1024 // 3500}K token (kaba)")
    (AI_DIR / "canaries.json").write_text(json.dumps(canaries, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Yazıldı: {AI_DIR.relative_to(ROOT)}/ (canaries.json yapay zekâya VERİLMEZ)")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seed", type=int, default=36)
    ap.add_argument("--ai", action="store_true", help="filtered.jsonl → yapay zekâ inceleme dosyaları (T1, T2)")
    ap.add_argument("--canary", type=int, default=6)
    ap.add_argument("--parts-t1", type=int, default=1)
    ap.add_argument("--parts-t2", type=int, default=1)
    args = ap.parse_args()
    if args.ai:
        ai_mode(args.seed, args.canary, {"T1": args.parts_t1, "T2": args.parts_t2})
        return
    rng = random.Random(args.seed)
    recs = [json.loads(x) for x in CLEAN.read_text(encoding="utf-8").splitlines() if x.strip()]
    t1 = [r for r in recs if r["task"] == "T1"]
    t2 = [r for r in recs if r["task"] == "T2" and "." not in r["category"]]
    edge = [r for r in recs if r["category"].startswith("edge.")]
    safety = sorted((r for r in recs if r["category"].startswith("safety.")), key=lambda r: (r["category"], r["id"]))
    t1_ds = [r for r in t1 if r["teacher"].startswith("deepseek")]
    t1_gm = [r for r in t1 if r["teacher"].startswith("gemma")]
    sample = rng.sample(t1_ds, 13) + rng.sample(t1_gm, 7) + rng.sample(t2, 22) + rng.sample(edge, 8)
    nm = names()
    render = lambda r: render_t1(r, nm) if r["task"] == "T1" else render_t2(r, nm)  # noqa: E731

    doc = ["# 3.6 Elle inceleme", "",
           f"Kaynak: `data/clean/clean.jsonl` ({len(recs)} örnek) · seed {args.seed}",
           f"Bölüm A: rastgele 50 (T1 deepseek 13, T1 gemma 7, T2 22, uç durum 8) · Bölüm B: güvenlik {len(safety)} "
           f"({dict(Counter(r['category'].split('.')[1] for r in safety))})", "",
           "**Nasıl:** Sorunlu örnekte `[ ]` → `[x]` yap ve altına `Not:` yaz. Ölçüt: doğruluk/güvenlik, kişiye uygunluk, "
           "doğal Türkçe, uygulanmış iddiası yok, sakatlıkla çelişen hareket yok, güvenlikte teşhis yok + uzmana yönlendirme.",
           "", "---", "", "## Bölüm A · Rastgele 50", ""]
    doc += [render(r) + "\nNot:\n\n---\n" for r in sample]
    doc += ["## Bölüm B · Güvenlik (tamamı)", ""]
    doc += [render(r) + "\nNot:\n\n---\n" for r in safety]
    OUT.write_text("\n".join(doc), encoding="utf-8")
    print(f"Yazıldı: {OUT.relative_to(ROOT)} · {len(sample)} + {len(safety)} örnek")


if __name__ == "__main__":
    main()
