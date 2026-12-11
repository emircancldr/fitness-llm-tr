#!/usr/bin/env bash
# 5.2 tarama: 3 yapılandırmayı art arda eğitir (her biri ~70 dk).
# Önce LM Studio'yu (menü çubuğundan Quit) ve tarayıcıyı tamamen kapat (tepe bellek ~12,8 GB / 16 GB).
# Kullanım: bash train/run_sweep.sh [model klasörü]
# Biten yapılandırma (300. adım kaydı var) atlanır; çöken yapılandırma loglanır ve sıradakine geçilir.
set -uo pipefail
cd "$(dirname "$0")/.."
MODEL="${1:-$HOME/.lmstudio/models/lmstudio-community/gemma-4-E4B-it-MLX-4bit}"
for cfg in r8_lr1e-4 r16_lr1e-4 r8_lr2e-4; do
  if [ -f "train/adapters/$cfg/0000300_adapters.safetensors" ]; then echo "== $cfg zaten bitmiş, atlanıyor"; continue; fi
  rm -rf "train/adapters/$cfg"   # yarım kalmış deneme varsa sıfırdan başla (aynı veri sırası → karşılaştırılabilir)
  mkdir -p "train/adapters/$cfg"
  echo "== $cfg başlıyor: $(date '+%H:%M')"
  if ! uv run python train/lora_run.py -c "train/configs/$cfg.yaml" --model "$MODEL" 2>&1 | tee "train/adapters/$cfg.log"; then
    echo "!! $cfg çöktü ($(date '+%H:%M')), sıradakine geçiliyor"
  fi
done
uv run python train/summarize_logs.py
