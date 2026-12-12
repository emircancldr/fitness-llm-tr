"""Tam eğitimi (full_r8_lr1e-4, 2.007 adım) kaldığı yerden sürdürür. Her çökmeden sonra aynı komut yeterli.

12 Ara: Mac eğitim sırasında iki kez kernel panic verdi (watchdog timeout, 14 GB GPU bellek sınırında sistem
belleği tükendi). Bu script:
  - tüm parçalardaki en son checkpoint'i bulur (mutlak adım = parçanın başlangıcı + göreli adım),
  - kalan adımlar için parça config'i yazar (lora_run.py resume_step: lr programı + veri sırası kaldığı yerden),
  - checkpoint'i 50 adımda bir alır (çökmede en fazla ~12 dk kayıp),
  - Python çökerse (ör. OOM) 60 sn bekleyip yeniden dener; bitince son adapter'ı _final klasörüne kopyalar.

Kullanım:  caffeinate -i uv run python train/run_full.py [model klasörü]
"""
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
BASE = ROOT / "train/configs/full_r8_lr1e-4.yaml"
AD = ROOT / "train/adapters"
NAME = "full_r8_lr1e-4"
FINAL = AD / f"{NAME}_final"
TOTAL, SAVE_EVERY, MAX_FAILS = 2007, 50, 5
MODEL = sys.argv[1] if len(sys.argv) > 1 else str(
    Path.home() / ".lmstudio/models/lmstudio-community/gemma-4-E4B-it-MLX-4bit")


def segments():
    """(başlangıç adımı, klasör): özgün koşu 0'dan, devam parçaları <NAME>_from<N>."""
    out = [(0, AD / NAME)] if (AD / NAME).is_dir() else []
    for d in AD.glob(f"{NAME}_from*"):
        m = re.fullmatch(rf"{re.escape(NAME)}_from(\d+)", d.name)
        if m and d.is_dir():
            out.append((int(m.group(1)), d))
    return out


def latest_checkpoint():
    best = (0, None)
    for start, d in segments():
        for f in d.glob("[0-9]" * 7 + "_adapters.safetensors"):
            best = max(best, (start + int(f.name[:7]), f), key=lambda x: x[0])
    return best


def run_segment(start, ckpt):
    seg = AD / f"{NAME}_from{start}"
    if seg.exists():  # aynı başlangıçtan önceki deneme checkpoint kaydedemeden çökmüş → logu sakla, klasörü sil
        if (seg / "log.jsonl").exists():
            with (AD / f"{NAME}_failed_attempts.jsonl").open("a") as fh:
                fh.write((seg / "log.jsonl").read_text())
        shutil.rmtree(seg)
    seg.mkdir(parents=True)
    cfg = yaml.safe_load(BASE.read_text())
    cfg.update(iters=TOTAL - start, save_every=SAVE_EVERY, adapter_path=str(seg.relative_to(ROOT)))
    if ckpt is not None:
        cfg.update(resume_step=start, resume_adapter_file=str(ckpt.relative_to(ROOT)))
    cfg_path = seg / "segment_config.yaml"
    cfg_path.write_text(yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True))
    print(f"\n== {time.strftime('%H:%M')} · {start}. adımdan devam · kalan {TOTAL - start} adım · "
          f"terminaldeki adım +{start} = mutlak adım", flush=True)
    cmd = ["uv", "run", "python", "train/lora_run.py", "-c", str(cfg_path), "--model", MODEL]
    with (AD / f"{NAME}_from{start}.log").open("ab") as log:
        p = subprocess.Popen(cmd, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        while chunk := os.read(p.stdout.fileno(), 4096):
            sys.stdout.buffer.write(chunk)
            sys.stdout.flush()
            log.write(chunk)
        return p.wait(), seg


def main():
    if (FINAL / "adapters.safetensors").exists():
        print(f"Eğitim zaten bitmiş: {FINAL}")
        return
    fails = 0
    while True:
        start, ckpt = latest_checkpoint()
        if start >= TOTAL:
            break
        code, seg = run_segment(start, ckpt)
        if code == 0:
            FINAL.mkdir(exist_ok=True)
            for f in ("adapters.safetensors", "adapter_config.json"):
                shutil.copy2(seg / f, FINAL / f)
            print(f"\n== {time.strftime('%H:%M')} · eğitim bitti ({TOTAL} adım) → {FINAL}")
            return
        new_start, _ = latest_checkpoint()
        fails = 0 if new_start > start else fails + 1
        print(f"\n!! {time.strftime('%H:%M')} · çıkış kodu {code}, son checkpoint {new_start}. adım · "
              f"ilerlemesiz deneme {fails}/{MAX_FAILS}", flush=True)
        if fails >= MAX_FAILS:
            sys.exit("Üst üste ilerleme yok, durduruldu. Logu kontrol et.")
        time.sleep(60)


if __name__ == "__main__":
    main()
