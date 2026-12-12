"""LoRA adapter'ını taban modelle birleştirir (5.3); çok kipli dosya yapısını korur.

Neden mlx_lm.fuse değil?
  1. LM Studio (mlx_engine) config'te vision_config görürse modeli mlx-vlm yolundan çalıştırır; Gemma 4'ün araç
     çağrısı koruması (reasoning guard) yalnız bu yolda var. mlx_lm.fuse görüntü/ses kulelerini atar → eğitilmiş
     model ya yüklenmez ya da ham modelden farklı motor yolundan çalışır (adil olmayan karşılaştırma).
     Burada taban klasör olduğu gibi kopyalanır, yalnız LoRA'lı dil katmanlarının tensörleri değiştirilir.
  2. Birleştirme W + B·A'yı yeniden 4-bit'e sıkıştırır; küçük LoRA katkısı yuvarlamada kaybolabilir. Önce aynı
     25 valid örneğinde ölçülür: adapter ayrı / birleşik (taban bitleri) / birleşik (LoRA'lı katmanlar 8-bit).

Kullanım:
  ölçüm:  uv run python train/fuse_model.py --adapter train/adapters/full_r8_lr1e-4_final
  yazma:  uv run python train/fuse_model.py --adapter ... --variant same|8 --out <klasör> [--skip-eval]
"""
import argparse
import json
import shutil
import sys
import time
import types
from pathlib import Path

import mlx.core as mx
import mlx.nn as nn
from mlx.utils import tree_flatten, tree_unflatten
from mlx_lm.tuner import trainer
from mlx_lm.tuner.lora import LoRALinear
from mlx_lm.utils import load

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lora_run as L  # noqa: E402  (aynı veri işleme + kayıp: val değerleri eğitimle karşılaştırılabilir)

DEFAULT_BASE = Path.home() / ".lmstudio/models/lmstudio-community/gemma-4-E4B-it-MLX-4bit"


def val_loss(model, ds, n, label):
    t = time.time()
    v = trainer.evaluate(model=model, dataset=ds, batch_size=1, num_batches=n, max_seq_length=8192,
                         loss=L.target_loss, iterate_batches=L.iterate_batches)
    v = float(v)
    print(f"  {label:<38} val {v:.4f}  ({time.time() - t:.0f} sn)", flush=True)
    return v


def fused(m, variant):
    lin = m.linear
    assert isinstance(lin, nn.QuantizedLinear), "taban katman kuantize değil"
    if variant == "same" or lin.bits >= 8:
        return m.fuse()  # taban katmanın bit sayısıyla yeniden kuantize
    return nn.QuantizedLinear.from_linear(m.fuse(dequantize=True), lin.group_size, 8, mode=lin.mode)


def swap(model, mods, variant):
    new = [(n, m if variant == "lora" else fused(m, variant)) for n, m in mods]
    model.update_modules(tree_unflatten(new))
    mx.eval(model.parameters())


def write(model, mods, variant, base, out, info):
    if out.exists():
        sys.exit(f"Hedef klasör zaten var: {out}")
    swap(model, mods, variant)
    prefixes = tuple(n + "." for n, _ in mods)
    new = {k: v for k, v in tree_flatten(model.parameters()) if k.startswith(prefixes)}
    mx.eval(new)
    del model
    mx.clear_cache()

    idx = json.loads((base / "model.safetensors.index.json").read_text())
    wm = idx["weight_map"]
    missing = [k for k in new if k not in wm]
    assert not missing, f"taban dosyada olmayan anahtarlar: {missing[:5]}"
    out.mkdir(parents=True)
    for f in base.iterdir():
        if f.is_file() and not f.name.endswith(".safetensors"):
            shutil.copy2(f, out / f.name)
    total = 0
    for shard in sorted(set(wm.values())):
        w, meta = mx.load(str(base / shard), return_metadata=True)
        for k in [k for k in new if wm[k] == shard]:
            if variant == "same":
                assert w[k].shape == new[k].shape and w[k].dtype == new[k].dtype, k
            w[k] = new[k]
        total += sum(v.nbytes for v in w.values())
        mx.save_safetensors(str(out / shard), w, metadata=meta)
        print(f"  yazıldı {shard}", flush=True)
        del w
    idx.setdefault("metadata", {})["total_size"] = total
    (out / "model.safetensors.index.json").write_text(json.dumps(idx, indent=2))

    if variant == "8":  # LoRA'lı katmanlar için katman bazında 8-bit kaydı (taban config'teki biçimle aynı)
        cfg = json.loads((out / "config.json").read_text())
        for key in ("quantization", "quantization_config"):
            if key in cfg:
                gs = cfg[key].get("group_size", 64)
                for n, _ in mods:
                    cfg[key][n] = {"group_size": gs, "bits": 8}
        (out / "config.json").write_text(json.dumps(cfg, indent=2))
    (out / "fuse_info.json").write_text(json.dumps(info, indent=2, ensure_ascii=False))
    print(f"Bitti → {out} ({total / 1e9:.2f} GB, {len(new)} tensör değişti)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", type=Path, default=DEFAULT_BASE)
    ap.add_argument("--adapter", type=Path, required=True)
    ap.add_argument("--data", default="data/final")
    ap.add_argument("--val-batches", type=int, default=25)
    ap.add_argument("--variant", choices=["same", "8"])
    ap.add_argument("--out", type=Path)
    ap.add_argument("--skip-eval", action="store_true")
    a = ap.parse_args()

    model, tok = load(str(a.base), adapter_path=str(a.adapter))
    mods = [(n, m) for n, m in model.named_modules() if isinstance(m, LoRALinear)]
    print(f"LoRA katmanı: {len(mods)}  (ör. {mods[0][0]})", flush=True)
    info = {"base": str(a.base), "adapter": str(a.adapter), "variant": a.variant,
            "date": time.strftime("%Y-%m-%d %H:%M"), "val_batches": a.val_batches, "val": {}}

    if not a.skip_eval:
        _, ds, _ = L.load_dataset(types.SimpleNamespace(data=a.data, max_seq_length=8192), tok)
        for v, label in [("lora", "adapter ayrı (referans)"), ("same", "birleşik, taban bitleri (4/8 karışık)"),
                         ("8", "birleşik, LoRA'lı katmanlar 8-bit")]:
            if a.out and v not in ("lora", a.variant):
                continue
            swap(model, mods, v)
            info["val"][v] = val_loss(model, ds, a.val_batches, label)
            swap(model, mods, "lora")
        ref = info["val"]["lora"]
        for v in ("same", "8"):
            if v in info["val"]:
                print(f"  fark ({v}): {info['val'][v] - ref:+.4f}")

    if a.out:
        write(model, mods, a.variant, a.base, a.out, info)


if __name__ == "__main__":
    main()
