"""Demodaki maliyetler. Fiyatlar cost/inputs.json, ölçümler cost/measured.json, formüller cost/cost_model.py dosyasından gelir.

Yerel: ölçülen süre x 70 W x elektrik tarifesi (cihaz bedeli yalnız aylık karşılaştırmada).
Bulut: API'nin döndürdüğü token sayısı x liste fiyatı.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "cost"))

from cost_model import cloud_unit, machine_seconds, scenario  # noqa: E402

INPUTS = json.loads((ROOT / "cost" / "inputs.json").read_text(encoding="utf-8"))
MEASURED = json.loads((ROOT / "cost" / "measured.json").read_text(encoding="utf-8"))
PERIODS = ("bugun", "ocak_2027")
FX = INPUTS["kur"]["usd_tl"]
USAGE = INPUTS["kullanim_aylik"]["ana"]
SECONDS = machine_seconds(MEASURED, INPUTS)


def local_tl(seconds: float) -> float:
    y = INPUTS["yerel"]
    return seconds * y["en_yuksek_w"] / 3.6e6 * y["elektrik_tl_kwh"]["gunde_30_kwh_alti"]


def tokens(calls: list[dict]) -> dict:
    """Bir cevaptaki bütün çağrıların token toplamı."""
    total = {"input": 0, "cached": 0, "output": 0}
    for c in calls:
        u = c.get("usage") or {}
        total["input"] += u.get("prompt_tokens") or 0
        total["cached"] += (u.get("prompt_tokens_details") or {}).get("cached_tokens") or 0
        total["output"] += u.get("completion_tokens") or 0
    return total


def answer_cost(calls: list[dict], provider: str) -> dict:
    """Bu cevabın ölçülen maliyeti (TL), fiyat dönemine göre."""
    t = tokens(calls)
    if provider != "openai":
        cost = local_tl(sum(c["total_s"] for c in calls))
        return {"tokens": t, "tl": {p: cost for p in PERIODS}}
    tl = {}
    for p in PERIODS:
        price = INPUTS["bulut"][p]
        tl[p] = ((t["input"] - t["cached"]) * price["girdi"] + t["cached"] * price["onbellek"]
                 + t["output"] * price["cikti"]) / 1e6 * FX
    return {"tokens": t, "tl": tl}


def cloud_speech_tl(chars: int) -> dict:
    return {p: cloud_unit(INPUTS, INPUTS["bulut"][p])["ses"] / INPUTS["anlatim_karakter"] * chars * FX for p in PERIODS}


def month(users: int) -> dict:
    s = scenario(users, USAGE, SECONDS, INPUTS)
    return {"users": users, "cloud": s["bulut_tl"], "local": s["yerel_tam_tl"], "devices": s["cihaz"],
            "invest": s["ilk_yatirim_tl"], "payback": s["geri_odeme_ay"]}


def setup() -> dict:
    """Arayüzün açılışta aldığı sabitler: rapordaki ortalamalar ve aylık tablo."""
    alone = {"chat": MEASURED["bolumler"]["sohbet x1"]["isler"]["sohbet"]["ortalama_sn"],
             "program": MEASURED["bolumler"]["program x1"]["isler"]["program"]["ortalama_sn"]}
    unit = {p: cloud_unit(INPUTS, INPUTS["bulut"][p]) for p in PERIODS}
    keys = {"chat": "sohbet", "program": "program"}
    return {
        "cloud_names": {p: INPUTS["bulut"][p]["ad"] for p in PERIODS},
        "average": {k: {"local": local_tl(alone[k]), "seconds": alone[k], "cloud": {p: unit[p][tr] * FX for p in PERIODS}}
                    for k, tr in keys.items()},
        "speech_per_char": {"local": local_tl(SECONDS["ses"]) / INPUTS["anlatim_karakter"], "cloud": cloud_speech_tl(1)},
        "usage": {"chat": USAGE["sohbet"], "program": USAGE["program"], "speech": USAGE["ses"]},
        "life_months": INPUTS["yerel"]["amortisman_ay"],
        "months": [month(n) for n in range(100, 5001, 100)],
    }
