"""mlx-lm LoRA eğitimi: çok parçalı maske + yalnız hedef pozisyonlarda logit (5.1 bulguları).

mlx_lm.lora'yı aynen çalıştırır; yalnız veri yükleme, batch üretimi ve kayıp fonksiyonunu değiştirir.

Neden gerekli? (ayrıntı: docs/experiments.md E5)
  1. Bellek: Gemma 4 sözlüğü 262.144 token, satırlar 3,1-9,7K token. mlx-lm'in default_loss'u tüm
     dizi için logit üretir (9,7K × 262K × 2 bayt ≈ 5 GB) → 16 GB'ta sığmaz. Burada hidden state tüm
     dizi için hesaplanır ama lm_head yalnız hedef pozisyonlarda çalışır (aynı kayıp, çok az bellek).
  2. Pad hatası: default_loss hedef aralığına dizinin bittiği yerden sonraki 1 pad token'ını da katıyor
     (steps <= length); o token'ın kaybı ~30 nat → 11 token'lık araç çağrısı hedeflerinde gradyanı bozar.
     Burada hedefler tam olarak eğitilecek token'lardır.
  3. Süre: v1.0'da araçlı T2 örnekleri iki satırdır (a: araç çağrısı, b: tam konuşma + son JSON) ve
     ikisi de aynı ~5K token'lık promptu taşır. Burada (a) satırları atlanır, (b) satırında iki parça
     birden eğitilir: araç çağrısı ve son cevap (araç sonucu eğitilmez) → epoch başına ~%27 daha az token.
  4. Uzunluk sınırı: max_seq_length'ten uzun satırlar kesilmez, eğitimden çıkarılır ve raporlanır
     (prompt kesilirse örnek anlamsızlaşır).

Kullanım (mlx_lm.lora ile aynı argümanlar):
  uv run python train/lora_run.py -c train/configs/r8_lr1e-4.yaml --model <yerel model klasörü>
"""
import collections
import functools
import json
import time
from pathlib import Path

import mlx.core as mx
import mlx.nn as nn
import numpy as np

import mlx_lm.lora as lora
from mlx_lm.tuner import trainer
from mlx_lm.tuner.callbacks import TrainingCallback

L_PAD = 256  # dizi uzunluğu bu katlara yuvarlanır → mx.compile daha az yeniden derler
RESUME_STEP = 0  # config'teki resume_step (kesilen eğitime devam, bkz. _run)
RESUME_WARMUP = 20  # Adam durumu kaydedilmediği için devamda kısa yeniden ısınma
K_BUCKETS = (64, 128, 256, 512, 1024, 1536, 2048, 2560, 3072)


def _tmpl(tok, msgs, tools, gen):
    return tok.apply_chat_template(msgs, tools=tools, add_generation_prompt=gen, return_dict=False)


def encode(tok, msgs, tools):
    """Satırı token'lara çevirir; eğitilecek aralıkları [(başlangıç, bitiş), ...] döndürür."""
    full = _tmpl(tok, msgs, tools, False)
    segs = []
    k = next((i for i, m in enumerate(msgs) if m["role"] == "assistant" and m.get("tool_calls")), None)
    if k is not None and k < len(msgs) - 1:
        pre = _tmpl(tok, msgs[:k], tools, True)
        call = _tmpl(tok, msgs[: k + 1], tools, False)  # ...<|tool_call>…<tool_call|><|tool_response>
        if full[: len(pre)] != pre or full[: len(call)] != call:
            raise ValueError("araç çağrısı parçası tam dizinin öneki değil")
        segs.append((len(pre), len(call)))
    pre = _tmpl(tok, msgs[:-1], tools, msgs[-1]["role"] == "assistant")
    if full[: len(pre)] != pre:
        raise ValueError("son cevap promptu tam dizinin öneki değil")
    segs.append((len(pre), len(full)))
    return full, tuple(segs)


def row_kind(r):
    m = r["messages"]
    if "tools" not in r:
        return "T1"
    if m[-1].get("tool_calls"):
        return "T2-call"
    return "T2-tool" if any(x["role"] == "tool" for x in m) else "T2-notool"


class SegDataset:
    """Önceden token'lanmış (tokens, segments) listesi. CacheDataset ile uyumlu (process = kimlik)."""

    def __init__(self, rows, tok, max_len, name):
        self.items, kinds, dropped, lens = [], collections.Counter(), collections.Counter(), []
        skipped_call = 0
        for r in rows:
            kind = row_kind(r)
            if kind == "T2-call":  # iki satırlı bölmenin ilk satırı; tam satırda parça olarak eğitiliyor
                skipped_call += 1
                continue
            toks, segs = encode(tok, r["messages"], r.get("tools"))
            if len(toks) > max_len:
                dropped[kind] += 1
                continue
            kinds[kind] += 1
            lens.append(len(toks))
            self.items.append((toks, segs))
        tgt = sum(e - s for _, segs in self.items for s, e in segs)
        print(f"[{name}] {len(self.items)} örnek {dict(kinds)} · birleştirilen araç çağrısı satırı: "
              f"{skipped_call} · >{max_len} token çıkarılan: {sum(dropped.values())} {dict(dropped)} · "
              f"toplam token {sum(lens):,} · hedef token {tgt:,}", flush=True)

    def __getitem__(self, i):
        return self.items[i]

    def __len__(self):
        return len(self.items)

    def process(self, d):
        return d


def load_dataset(args, tok):
    p = Path(args.data)

    def rd(name):
        f = p / f"{name}.jsonl"
        return [json.loads(l) for l in f.open(encoding="utf-8")] if f.exists() else []

    return (SegDataset(rd("train"), tok, args.max_seq_length, "train"),
            SegDataset(rd("valid"), tok, args.max_seq_length, "valid"), [])


def _k_bucket(n):
    for b in K_BUCKETS:
        if n <= b:
            return b
    return int(np.ceil(n / 512) * 512)


def iterate_batches(dataset, batch_size, max_seq_length, loop=False, seed=None, comm_group=None):
    """Uzunluğa göre sıralı batch'ler, karışık sırayla. Hedef pozisyonları (idx, valid) ekler."""
    n = len(dataset)
    if n < batch_size:
        raise ValueError(f"Veri seti batch_size={batch_size}'dan küçük ({n}).")
    lens = [len(dataset[i][0]) for i in range(n)]
    order = sorted(range(n), key=lambda i: lens[i])
    batches = [order[i : i + batch_size] for i in range(0, n - batch_size + 1, batch_size)]
    rng = np.random.default_rng(0 if seed is None else seed)  # doğrulama hep aynı batch'leri görür
    skip = RESUME_STEP if loop else 0  # devam ederken ilk epoch'ta zaten görülen batch'ler atlanır
    while True:
        for bi in rng.permutation(len(batches)):
            if skip:
                skip -= 1
                continue
            items = [dataset[j] for j in batches[bi]]
            longest = max(len(t) for t, _ in items)
            W = 1 + L_PAD * int(np.ceil((longest - 1) / L_PAD))
            tokens = np.zeros((len(items), W), np.int32)
            pos = []
            for j, (t, segs) in enumerate(items):
                tokens[j, : len(t)] = t
                # inputs[p] → targets[p] = tokens[p+1]; tokens[s..e-1]'i tahmin eden pozisyonlar s-1..e-2
                pos.append(np.concatenate([np.arange(s - 1, e - 1) for s, e in segs]))
            K = _k_bucket(max(len(p) for p in pos))
            idx = np.zeros((len(items), K), np.int32)
            valid = np.zeros((len(items), K), bool)
            for j, p in enumerate(pos):
                idx[j, : len(p)] = p
                valid[j, : len(p)] = True
            lengths = np.array([[segs[0][0], len(t)] for t, segs in items], np.int32)  # bilgi amaçlı
            yield mx.array(tokens), mx.array(lengths), mx.array(idx), mx.array(valid)
        if not loop:
            break


def target_loss(model, batch, lengths, idx, valid):
    inputs, targets = batch[:, :-1], batch[:, 1:]
    lm = getattr(model, "language_model", model)  # gemma4 çok kipli sarmalayıcı → metin modeli
    h = lm.model(inputs)  # (B, L, H), son norm uygulanmış
    B, L, H = h.shape
    flat = (idx + mx.arange(B)[:, None] * L).reshape(-1)
    hs = h.reshape(B * L, H)[flat].reshape(B, -1, H)
    tg = targets.reshape(-1)[flat].reshape(B, -1)
    if lm.tie_word_embeddings:
        logits = lm.model.embed_tokens.as_linear(hs)
    else:
        logits = lm.lm_head(hs)
    if getattr(lm, "final_logit_softcapping", None):
        c = lm.final_logit_softcapping
        logits = mx.tanh(logits / c) * c
    mask = valid.astype(mx.float32)
    ce = nn.losses.cross_entropy(logits, tg) * mask
    ntoks = mx.maximum(mask.sum(), 1).astype(mx.int32)
    return ce.astype(mx.float32).sum() / ntoks, ntoks


class JsonlLog(TrainingCallback):
    """Loss, hız ve tepe belleği <adapter_path>/log.jsonl'e yazar (loss eğrileri ve rapor için)."""

    def __init__(self, log_dir, config):
        self.f = Path(log_dir) / "log.jsonl"
        self.f.parent.mkdir(parents=True, exist_ok=True)
        keep = ("fine_tune_type", "num_layers", "batch_size", "iters", "learning_rate", "lr_schedule",
                "lora_parameters", "max_seq_length", "grad_checkpoint", "seed", "data", "config")
        self._w({"event": "config", **{k: config.get(k) for k in keep}})

    def _w(self, d):
        d = {"time": time.strftime("%Y-%m-%dT%H:%M:%S"), **d}
        with self.f.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(d, ensure_ascii=False) + "\n")

    def on_train_loss_report(self, info):
        self._w({"event": "train", **info, "iteration": info["iteration"] + RESUME_STEP})

    def on_val_loss_report(self, info):
        self._w({"event": "val", "peak_memory": mx.get_peak_memory() / 1e9, **info,
                 "iteration": info["iteration"] + RESUME_STEP})


# Kesilen eğitime devam: config'te resume_step + resume_adapter_file. mlx-lm yalnız ağırlıkları yükler;
# burada lr programı kaldığı adımdan sürer, veri sırası kaldığı yerden devam eder, log'a mutlak adım yazılır.
# Adam momentleri kaybolur → ilk RESUME_WARMUP adımda lr kısa bir ısınmayla geri gelir.
_orig_run, _orig_build_schedule = lora.run, lora.build_schedule


def _run(args):
    global RESUME_STEP
    RESUME_STEP = int(getattr(args, "resume_step", 0) or 0)
    if RESUME_STEP:
        print(f"Devam: {RESUME_STEP}. adımdan · ağırlıklar {args.resume_adapter_file} · "
              f"terminaldeki adımlar göreli (+{RESUME_STEP}), log.jsonl mutlak", flush=True)
    return _orig_run(args)


def _build_schedule(cfg):
    s = _orig_build_schedule(cfg)
    if not RESUME_STEP:
        return s
    return lambda step: s(step + RESUME_STEP) * mx.minimum(1.0, (step + 1) / RESUME_WARMUP)


lora.run = _run
lora.build_schedule = _build_schedule


lora.get_reporting_callbacks = lambda report_to=None, project_name=None, log_dir=None, config=None: JsonlLog(
    log_dir, config or {})
lora.load_dataset = load_dataset
lora.train = functools.partial(trainer.train, loss=target_loss, iterate_batches=iterate_batches)
lora.evaluate = functools.partial(trainer.evaluate, loss=target_loss, iterate_batches=iterate_batches)

if __name__ == "__main__":
    lora.main()
