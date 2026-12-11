"""train/adapters/*/log.jsonl → yapılandırma başına val loss, süre, tepe bellek özeti (experiments.md için)."""
import json
from pathlib import Path

for log in sorted(Path("train/adapters").glob("*/log.jsonl")):
    ev = [json.loads(l) for l in log.open(encoding="utf-8")]
    val = [(e["iteration"], round(e["val_loss"], 4)) for e in ev if e["event"] == "val"]
    tr = [e for e in ev if e["event"] == "train"]
    if not tr:
        continue
    secs = sum(10 / e["iterations_per_second"] for e in tr)  # steps_per_report = 10
    peak = max(e.get("peak_memory", 0) for e in ev)
    print(f"{log.parent.name:12} val {val} · son train loss {tr[-1]['train_loss']:.4f} · "
          f"~{secs / 3600:.1f} saat · tepe bellek {peak:.1f} GB")
