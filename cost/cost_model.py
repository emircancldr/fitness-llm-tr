"""Faz 9.1: sohbet + program + ses için bulut ve yerel maliyet. Girdiler inputs.json (kaynaklı) ve measure.py ölçümü.

Yerel maliyet iki biçimde verilir:
  (a) cihaz zaten var : yalnız elektrik
  (b) sıfırdan kurulum: cihaz fiyatı / 36 ay + elektrik
Kapasite: bir cihazın yetiştiği aktif kullanıcı. Günlük kullanımın %12'si en yoğun saate düşer, cihaz o saatte en çok %70 dolar (iki varsayım,
duyarlılığı raporlanır). Sohbet ve program aynı ekran kartını paylaşır, ses işlemcide ayrı çalışır. Elektrik, çalışılan her saniye için Apple'ın
en yüksek priz değeriyle (70 W) hesaplanır, yani yukarı yuvarlanmıştır.
Geri ödeme süresi: ilk yatırım / (aylık bulut faturası - aylık elektrik). Kullanıcı sayısı ilk günden sabit kabul edilir.
Dahil olmayanlar: bakım emeği, yer, internet, yedek cihaz, kesinti riski. Bulutta kalan işler iki tarafta da aynıdır, tabloya girmez.

Ölçüm: ../karsilastirma/maliyet/olcum.json (measure.py yazar), yoksa repodaki özet cost/measured.json.

Kullanım: uv run python cost/cost_model.py [--olcum olcum.json]   →  ../karsilastirma/maliyet/{maliyet.json, maliyet.md}
          uv run --with matplotlib python cost/cost_model.py --grafik   # ek olarak results/figures/08_geri_odeme.png
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE.parents[1] / "karsilastirma" / "maliyet"
SECONDS_MONTH = 30 * 24 * 3600


def cloud_unit(x: dict, price: dict) -> dict[str, float]:
    """İş başına dolar."""
    def llm(t):
        return ((t["girdi"] - t["onbellek"]) * price["girdi"] + t["onbellek"] * price["onbellek"] + t["cikti"] * price["cikti"]) / 1e6
    n = x["anlatim_karakter"]
    voice = n * price["ses_usd_1m_karakter"] / 1e6 if "ses_usd_1m_karakter" in price else n / price["ses_karakter_dk"] * price["ses_usd_dk"]
    return {"sohbet": llm(x["bulut"]["token"]["sohbet"]), "program": llm(x["bulut"]["token"]["program"]), "ses": voice}


def machine_seconds(m: dict, x: dict) -> dict[str, float]:
    """İş başına cihaz süresi: sohbet, dört istek aynı anda gelirken ölçülen verimden."""
    p = m["bolumler"]
    voice = p["ses x1"]["isler"]["ses"]
    return {"sohbet": 3600 / p["sohbet x4"]["isler"]["sohbet"]["saatte"], "program": 3600 / p["program x1"]["isler"]["program"]["saatte"],
            "ses": 3600 / voice["saatte"] * x["anlatim_karakter"] / voice["karakter_ort"]}


def capacity(use: dict, sec: dict, y: dict, peak: float | None = None) -> int:
    """Bir cihazın en yoğun saatte yetiştiği aktif kullanıcı."""
    per_hour = (peak or y["yogun_saat_payi"]) / 30
    gpu = (use["sohbet"] * sec["sohbet"] + use["program"] * sec["program"]) * per_hour
    cpu = use["ses"] * sec["ses"] * per_hour
    return int(3600 * y["hedef_doluluk"] / max(gpu, cpu))


def scenario(users: int, use: dict, sec: dict, x: dict, peak: float | None = None) -> dict:
    y, fx = x["yerel"], x["kur"]["usd_tl"]
    devices = max(1, math.ceil(users / capacity(use, sec, y, peak)))
    busy = min(users * sum(use[k] * sec[k] for k in use), devices * SECONDS_MONTH)
    kwh = (busy * y["en_yuksek_w"] + (devices * SECONDS_MONTH - busy) * y["bosta_w"]) / 3.6e6
    tariff = y["elektrik_tl_kwh"]["gunde_30_kwh_alti" if kwh / 30 <= 30 else "ustu"]
    power, hardware = kwh * tariff, devices * y["cihaz_tl"] / y["amortisman_ay"]
    cloud = {k: users * sum(use[j] * u for j, u in cloud_unit(x, x["bulut"][k]).items()) * fx for k in ("bugun", "ocak_2027")}
    invest = devices * y["cihaz_tl"]
    saving = {k: c - power for k, c in cloud.items()}                       # cihaz alındıktan sonra her ay cepte kalan
    return {"kullanici": users, "cihaz": devices, "kwh": kwh, "elektrik_tl": power, "donanim_tl": hardware, "yerel_tam_tl": power + hardware,
            "ilk_yatirim_tl": invest, "bulut_tl": cloud, "geri_odeme_ay": {k: invest / v if v > 0 else None for k, v in saving.items()},
            "omur_boyu_net_tl": {k: y["amortisman_ay"] * v - invest for k, v in saving.items()}}


def tl(v: float) -> str:
    return f"{v:,.0f}".replace(",", ".") if abs(v) >= 10 else f"{v:.2f}".replace(".", ",")


def months(v: float | None) -> str:
    return "dönmez" if v is None else f"{v:.1f}".replace(".", ",")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--olcum", default="olcum.json")
    ap.add_argument("--grafik", action="store_true", help="geri ödeme grafiğini çiz (matplotlib gerekir)")
    args = ap.parse_args()
    x = json.loads((HERE / "inputs.json").read_text(encoding="utf-8"))
    OUT.mkdir(parents=True, exist_ok=True)
    own = OUT / args.olcum
    m = json.loads((own if own.exists() else HERE / "measured.json").read_text(encoding="utf-8"))
    sec, fx, y = machine_seconds(m, x), x["kur"]["usd_tl"], x["yerel"]
    use = x["kullanim_aylik"]["ana"]
    lines = [f"# Maliyet modeli ({m['tarih'][:10]} ölçümü, {own.name if own.exists() else 'cost/measured.json'})", "", "## İş başına", "", "| İş | Bulut, bugün | Bulut, Ocak 2027 | Yerel cihaz süresi |", "|---|---|---|---|"]
    now, later = cloud_unit(x, x["bulut"]["bugun"]), cloud_unit(x, x["bulut"]["ocak_2027"])
    lines += [f"| {k} | {now[k]:.4f} $ | {later[k]:.4f} $ | {sec[k]:.1f} sn |" for k in sec]
    month = {k: {j: use[j] * u[j] for j in use} for k, u in (("bugun", now), ("ocak_2027", later))}
    lines += ["", f"Aktif kullanıcı, aylık: bugün {sum(month['bugun'].values()):.3f} $ ({tl(sum(month['bugun'].values()) * fx)} TL, sesin payı "
              f"%{month['bugun']['ses'] / sum(month['bugun'].values()) * 100:.0f}); Ocak 2027 {sum(month['ocak_2027'].values()):.3f} $ ({tl(sum(month['ocak_2027'].values()) * fx)} TL)."]
    result = {"is_basi_usd": {"bugun": now, "ocak_2027": later}, "is_basi_cihaz_sn": sec, "senaryolar": {}}
    for name, u in x["kullanim_aylik"].items():
        if name == "aciklama":
            continue
        rows = [scenario(n, u, sec, x) for n in x["kullanici_sayilari"]]
        unit = {k: sum(u[j] * c[j] for j in u) * fx for k, c in (("bugun", now), ("ocak_2027", later))}
        variable = sum(u[k] * sec[k] for k in u) * (y["en_yuksek_w"] - y["bosta_w"]) / 3.6e6 * y["elektrik_tl_kwh"]["gunde_30_kwh_alti"]
        fixed = y["cihaz_tl"] / y["amortisman_ay"] + y["bosta_w"] * SECONDS_MONTH / 3.6e6 * y["elektrik_tl_kwh"]["gunde_30_kwh_alti"]
        even = {k: math.ceil(fixed / (v - variable)) for k, v in unit.items()}
        cap = capacity(u, sec, y)
        result["senaryolar"][name] = {"kullanim": u, "kapasite": cap, "basa_bas": even, "satirlar": rows}
        lines += ["", f"## Kullanım: {name} ({u['sohbet']} mesaj, {u['program']} program, {u['ses']} sesli anlatım / ay)", "",
                  f"Bir cihaz {cap} aktif kullanıcıya yetiyor. Başa baş: {even['bugun']} kullanıcı (bugünkü bulut), {even['ocak_2027']} (Ocak 2027).", "",
                  "| Aktif kullanıcı | Bulut, bugün (TL/ay) | Bulut, Ocak 2027 (TL/ay) | Yerel: cihaz sayısı | Yerel, sıfırdan (TL/ay) | Yalnız elektrik (TL/ay) | İlk yatırım (TL) |",
                  "|---|---|---|---|---|---|---|"]
        lines += [f"| {tl(r['kullanici'])} | {tl(r['bulut_tl']['bugun'])} | {tl(r['bulut_tl']['ocak_2027'])} | {r['cihaz']} | {tl(r['yerel_tam_tl'])} | {tl(r['elektrik_tl'])} | {tl(r['ilk_yatirim_tl'])} |" for r in rows]
        lines += ["", f"Geri ödeme (cihaz ömrü {y['amortisman_ay']} ay kabul edildi, net = ömür boyunca buluta göre fark):", "",
                  "| Aktif kullanıcı | İlk yatırım (TL) | Geri ödeme, bugün (ay) | Geri ödeme, Ocak 2027 (ay) | Net, bugün (TL) | Net, Ocak 2027 (TL) |", "|---|---|---|---|---|---|"]
        lines += [f"| {tl(r['kullanici'])} | {tl(r['ilk_yatirim_tl'])} | " + " | ".join(months(r["geri_odeme_ay"][k]) for k in unit) + " | "
                  + " | ".join(tl(r["omur_boyu_net_tl"][k]) for k in unit) + " |" for r in rows]
    lines += ["", "## Duyarlılık: yoğun saat payı (ana kullanım)", "", "| Yoğun saate düşen pay | Bir cihazın kapasitesi | 100.000 kullanıcı için cihaz |", "|---|---|---|"]
    for peak in (0.08, 0.12, 0.20, 0.30):
        lines.append(f"| %{peak * 100:.0f} | {capacity(use, sec, y, peak)} | {scenario(100_000, use, sec, x, peak)['cihaz']} |")
    (OUT / "maliyet.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    (OUT / "maliyet.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    if args.grafik:
        sys.path.insert(0, str(HERE.parent / "src"))
        import figures
        path = OUT.parent / "results" / "figures" / "08_geri_odeme.png"
        path.parent.mkdir(parents=True, exist_ok=True)
        figures.payback({r["kullanici"]: r for r in result["senaryolar"]["ana"]["satirlar"]}, path)
        print(f"\nGrafik: {path}")


if __name__ == "__main__":
    main()
