"""Faz 8.6: yerel sistemin kapasitesi ve gücü. Maliyet modelinin (cost_model.py) ölçülen girdilerini üretir.

Bölümler sırayla çalışır; her bölümde belirli sayıda "kullanıcı" süre dolana kadar durmadan istek gönderir:
  boşta · sohbet x1 · sohbet x2 · sohbet x4 · program x1 · ses x1 · karışık (2 sohbet + 1 program + 1 ses aynı anda)
  - Dil modeli: LM Studio'daki eğitilmiş model. Girdiler valid setinden (test seti değil), akış eval_run.py ile aynı.
  - Ses: tts_server.py, sentetik metinlerden birleştirilen ~2.500 karakterlik anlatımlar.
  - Süre dolunca yeni iş başlamaz, başlamış işler biter. Verim = biten iş / son işin bitişine kadar geçen süre.
  - Güç: powermetrics (CPU + GPU + ANE, 1 sn arayla). Yönetici parolasını terminal sorar, betik görmez. Bellek, disk ve güç kaynağı kaybı bu sayıya
    dahil değildir; prizden çekilen güç için üst sınır Apple'ın yayımladığı en yüksek değerdir (cost_model.py).

Kullanım: uv run python cost/measure.py               # yaklaşık 16 dk, bilgisayarı kullanma
          uv run python cost/measure.py --quick --no-power   # 2-3 dk'lık deneme
Çıktı: ../karsilastirma/maliyet/olcum.json
"""
from __future__ import annotations

import argparse
import datetime as dt
import itertools
import json
import os
import platform
import random
import re
import secrets
import statistics as st
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from eval_run import MODELS, build_t2_prompt, load_catalog, load_tools, load_valid, make_client, prepare, run_t1, run_t2  # noqa: E402

OUT = ROOT.parent / "karsilastirma" / "maliyet"
LMS = str(Path.home() / ".lmstudio/bin/lms")
MODEL, PORT = MODELS["trained"], 8012
PHASES = [  # ad, saniye, işçiler
    ("boşta", 60, {}), ("sohbet x1", 150, {"sohbet": 1}), ("sohbet x2", 120, {"sohbet": 2}), ("sohbet x4", 120, {"sohbet": 4}),
    ("program x1", 150, {"program": 1}), ("ses x1", 90, {"ses": 1}), ("karışık", 210, {"sohbet": 2, "program": 1, "ses": 1}),
]


class Power:
    """powermetrics çıktısını okuyan iş parçacığı. Boru kapanınca powermetrics kendiliğinden sonlanır."""
    def __init__(self):
        self.samples: list[tuple[float, float, float, float]] = []
        subprocess.run(["sudo", "-v"], check=True)
        self.p = subprocess.Popen(["sudo", "powermetrics", "--samplers", "cpu_power,gpu_power", "-i", "1000", "-b", "1", "-n", "2700"],   # en çok 45 dk
                                  stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        now = {}
        try:
            for line in self.p.stdout:
                if m := re.match(r"(CPU|GPU|Combined) Power.*?: (\d+) mW", line):
                    now[m[1]] = int(m[2]) / 1000
                    if m[1] == "Combined":
                        self.samples.append((time.time(), now["Combined"], now.get("CPU", 0), now.get("GPU", 0)))
        except ValueError:                                        # boru kapatıldı
            pass

    def mean(self, start: float, end: float) -> dict | None:
        s = [x for x in self.samples if start + 2 <= x[0] <= end]
        if s and not any(x[2] for x in self.samples):              # M6 / macOS 27: işlemci gücü hep 0 geliyor, toplam aslında yalnız ekran kartı
            return {"toplam_w": None, "cpu_w": None, "gpu_w": round(st.mean(x[3] for x in s), 2), "en_yuksek_gpu_w": round(max(x[3] for x in s), 2), "ornek": len(s)}
        return {"toplam_w": round(st.mean(x[1] for x in s), 2), "cpu_w": round(st.mean(x[2] for x in s), 2), "gpu_w": round(st.mean(x[3] for x in s), 2),
                "en_yuksek_w": round(max(x[1] for x in s), 2), "ornek": len(s)} if s else None

    def close(self):
        subprocess.run(["sudo", "-n", "kill", str(self.p.pid)], stderr=subprocess.DEVNULL)
        self.p.stdout.close()
        try:
            self.p.wait(10)
        except subprocess.TimeoutExpired:
            print(f"⚠️ powermetrics kapanmadı. Kapatmak için: sudo kill {self.p.pid}")


class Jobs:
    """Her iş türü için sıradaki girdiyi verir ve işi yapar."""
    def __init__(self, token: str):
        catalog, self.tools = load_catalog(), load_tools()
        self.catalog, self.client, self.token = catalog, make_client("lmstudio"), token
        rows, self.plan = load_valid(1000, catalog)
        self.lock = threading.Lock()
        self.next = {"sohbet": itertools.cycle([r for r in rows if r["task"] == "T2"]), "program": itertools.cycle([r for r in rows if r["task"] == "T1"]),
                     "ses": self._briefings()}
        self.used = dict.fromkeys(self.next, 0)
        self.distinct = {"sohbet": sum(r["task"] == "T2" for r in rows), "program": sum(r["task"] == "T1" for r in rows)}

    def _briefings(self):
        texts = [json.loads(x)["text"] for x in (ROOT / "data/tts40/synthetic_segments.jsonl").open(encoding="utf-8")]
        rng = random.Random(2026)
        while True:
            out = ""
            for t in rng.sample(texts, len(texts)):
                if len(out) + len(t) > 2600:
                    break
                out += t + " "
            yield out.strip()

    def run(self, kind: str) -> dict:
        with self.lock:
            x = next(self.next[kind])
            self.used[kind] += 1
            item = None
            if kind != "ses":
                item = prepare([self.plan[x["id"]]], self.catalog)[0]
                if kind == "sohbet":
                    item["question"] = x["question"]
                    build_t2_prompt(item, self.catalog)
        start = time.time()
        if kind == "ses":
            req = urllib.request.Request(f"http://127.0.0.1:{PORT}/v1/audio/speech", json.dumps({"input": x}).encode(),
                                         {"Content-Type": "application/json", "Authorization": f"Bearer {self.token}"})
            with urllib.request.urlopen(req, timeout=300) as r:
                r.read()
                info = {"karakter": len(x), "ses_sn": float(r.headers["X-Audio-Seconds"]), "deneme": int(r.headers["X-Attempts"]), "ok": True}
        else:
            res = run_t1(self.client, MODEL, x, item, self.catalog) if kind == "program" else run_t2(self.client, MODEL, x, item, self.tools)
            use = [c.get("usage") or {} for c in res["calls"]]
            info = {"ok": all(c["ok"] for c in res["calls"]), "girdi": sum(u.get("prompt_tokens", 0) for u in use),
                    "cikti": sum(u.get("completion_tokens", 0) for u in use), "ilk_token_sn": res["calls"][0].get("ttft_s")}
        return {"tur": kind, "basla": start, "bit": time.time(), "sure_sn": round(time.time() - start, 2), **info}


def phase(jobs: Jobs, seconds: float, workers: dict[str, int]) -> tuple[float, float, list[dict]]:
    start, done, failed = time.time(), [], []

    def work(kind):
        while time.time() - start < seconds:
            try:
                done.append(jobs.run(kind))
            except Exception as e:  # noqa: BLE001
                failed.append(f"{kind}: {type(e).__name__}: {str(e)[:120]}")
                return
    threads = [threading.Thread(target=work, args=(k,)) for k, n in workers.items() for _ in range(n)]
    for t in threads:
        t.start()
    if not threads:
        time.sleep(seconds)
    for t in threads:
        t.join()
    if failed:
        raise RuntimeError(failed[0])
    return start, start + seconds, done


def summary(start: float, done: list[dict]) -> dict:
    out = {}
    for kind in sorted({d["tur"] for d in done}):
        g = [d for d in done if d["tur"] == kind]
        span = max(d["bit"] for d in g) - start
        s = sorted(d["sure_sn"] for d in g)
        out[kind] = {"is": len(g), "saatte": round(len(g) / span * 3600, 1), "ortalama_sn": round(st.mean(s), 1), "medyan_sn": round(st.median(s), 1),
                     "en_uzun_sn": s[-1], "hatali": sum(not d["ok"] for d in g)}
        if kind == "ses":
            out[kind] |= {"ses_sn_ort": round(st.mean(d["ses_sn"] for d in g), 1), "karakter_ort": round(st.mean(d["karakter"] for d in g))}
        else:
            out[kind] |= {"girdi_ort": round(st.mean(d["girdi"] for d in g)), "cikti_ort": round(st.mean(d["cikti"] for d in g))}
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true", help="kısa deneme: bölümler 4 kat kısa, sonuç olcum_deneme.json")
    ap.add_argument("--no-power", action="store_true", help="güç ölçme (parola istemez)")
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    power = None if args.no_power else Power()
    subprocess.Popen(["caffeinate", "-i", "-w", str(os.getpid())])  # ölçüm bitene kadar uyku yok

    loaded = subprocess.run([LMS, "ps"], capture_output=True, text=True).stdout
    if MODEL["id"] not in loaded:
        print("Dil modeli yükleniyor...")
        subprocess.run([LMS, "server", "start"], capture_output=True)
        subprocess.run([LMS, "load", MODEL["id"], "-c", "16384", "--parallel", "4", "-y"], check=True, capture_output=True)
    token = secrets.token_hex(16)
    log = (OUT / "ses_servisi.log").open("w")
    server = subprocess.Popen([sys.executable, str(ROOT / "tts/tts_server.py"), "--port", str(PORT)], stdout=log, stderr=log, env={**os.environ, "TTS_TOKEN": token})
    result = {"tarih": dt.datetime.now().isoformat(timespec="seconds"), "makine": platform.platform(), "model": MODEL["id"],
              "lms_ps": subprocess.run([LMS, "ps"], capture_output=True, text=True).stdout, "bolumler": {}}
    try:
        for _ in range(120):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{PORT}/health", timeout=2).close()
                break
            except OSError:
                time.sleep(0.5)
        else:
            raise RuntimeError("ses servisi açılmadı, ayrıntı: ses_servisi.log")
        jobs = Jobs(token)
        print("Isınma...")
        for kind in ("sohbet", "program", "ses"):
            jobs.run(kind)
        if power and not power.samples:
            raise RuntimeError("powermetrics veri vermedi. --no-power ile güç ölçmeden çalışabilirsin.")
        total = sum(s for _, s, _ in PHASES) / (4 if args.quick else 1) / 60
        print(f"Başlıyor, en az {total:.0f} dk. Bu sırada bilgisayarı kullanma.\n")
        for name, seconds, workers in PHASES:
            time.sleep(2 if args.quick else 10)
            start, end, done = phase(jobs, seconds / (4 if args.quick else 1), workers)
            r = {"sure_sn": round(end - start), "isler": summary(start, done), "guc": power.mean(start, end) if power else None, "kayitlar": done}
            result["bolumler"][name] = r
            print(f"✅ {name:<11}" + (f" ekran kartı {r['guc']['gpu_w']:4.1f} W" if r["guc"] else "")
                  + "".join(f" · {k}: {v['is']} iş, ort {v['ortalama_sn']} sn, saatte {v['saatte']:.0f}" for k, v in r["isler"].items()))
        result["farkli_girdi"], result["kullanilan_girdi"] = jobs.distinct, jobs.used
        path = OUT / ("olcum_deneme.json" if args.quick else "olcum.json")
        path.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"\nKaydedildi: {path}")
    finally:
        server.terminate()
        server.wait(20)
        if power:
            power.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
