# fitness-llm-tr

Türkçe antrenman koçluğu için **yerel çalışan küçük dil modeli** ve **ses sentezi hattı**: veri üretimi, eğitim,
değerlendirme ve maliyet analizi. 16 GB birleşik belleğe sahip tek bir bilgisayarda; kullanıcı verisi dışarı çıkmadan.

> Bitirme projesi · Durum: **veri v1.0 donduruldu, baseline ve eğitim aşamasında** (11 Aralık 2026)

## Ne yapıyor?

| Bileşen | Yaklaşım |
|---|---|
| **Öğrenci model** | Gemma 4 E4B (4-bit MLX), `mlx-lm` ile QLoRA ince ayarı |
| **Eğitim verisi** | Yurt içi [EVREN](https://evren.ssyz.org.tr) platformundaki açık modellerden **bilgi damıtımı**; profiller ve antrenman geçmişleri tamamen sentetik |
| **T1 · Program üretimi** | Kod, kurallara göre iskelet (gün → kas grubu) ve her yer için aday egzersiz listesi kurar; model seçim yapar, set/tekrar ve Türkçe gerekçe yazar; açık validator kontrol eder, geçmezse kural tabanlı programa düşülür |
| **T2 · Koç sohbeti** | 6 salt-okunur araç (tool calling, tek adım) + JSON cevap (`reply / intent / proposed_changes / preview_summary`); program değişikliği yalnız **öneri** olarak döner |
| **Güvenlik** | Ağrı, tıbbi durum, hamilelik, ilaç/doping, yeme bozukluğu işaretlerinde teşhis yok, uzmana yönlendirme |
| **Ses sentezi** | [yazgı-tts-1](https://huggingface.co/erkamk/yazgi-tts-1) (CPU) + fitness metni normalizasyonu + egzersiz adları için telaffuz sözlüğü + OpenAI uyumlu yerel servis |
| **Karşılaştırma** | Eğitilmemiş E4B · eğitilmiş E4B · bulut referans modeli; TTS'te bulut TTS · yazgı ham · yazgı + hat |
| **Maliyet** | Sohbet + program + ses için birleşik maliyet modeli (marjinal elektrik ve donanım amortismanlı iki bakış) |

## Veri hattı

```
sampler (pairwise kapsama) + context_gen (sentetik geçmiş) + skeleton (iskelet/adaylar) + tools_exec (araç sonuçları)
   ─► generate.py (EVREN öğretmenleri, uyarlamalı eşzamanlılık, kaldığı yerden devam)
   ─► validate.py (şema + kural kitabı + güvenlik/jargon/kontrendikasyon) ─► data/raw/samples.jsonl
   ─► dedupe.py (yakın tekrar) ─► elle + yapay zekâ destekli inceleme ─► postfilter.py (kalite kuralları + dışlama listeleri)
   ─► split.py ─► data/final/ (train/valid/test + MANIFEST)
```

**Veri v1.0 (ayrıntı `docs/experiments.md` E3-E4):**

| | Plan | Validator'dan geçen | Tekrar ayıklama | Kalite filtresi + inceleme (v1.0) |
|---|---|---|---|---|
| T1 program | 1.120 | 978 | 978 | 749 |
| T2 sohbet | 1.680 | 1.633 | 1.631 | 1.479 (uç durum 252, güvenlik 118 dahil) |
| **Toplam** | 2.800 | 2.611 | 2.609 | **2.228** (train 2.049 · valid 179) |
| Test (ayrı profiller, yalnız girdi) | 150 | | | 150 |

Öğretmenler: T1 `deepseek-v4.1-flash` + `gemma-4-31b`; T2 / uç durum / güvenlik `deepseek-v4.1-flash`; kullanıcı mesajları
`glm-5.3` (yedek `deepseek-v4.1-flash`). Hakem (değerlendirme): `qwen3.8-flash-next`. Lisans incelemesi her model için yapıldı.

## Klasörler

```
spec/      açık şemalar (program, sohbet cevabı, profil), tools.json, rulebook.md, exercises.csv (388), cardio.csv,
           category_matrix.yaml, edge_cases.yaml, TTS normalizasyon kuralları ve TTS-40 planı
prompts/   öğretmen / soru / TTS metni / sözlük promptları (sürümlü, eski sürümler silinmez)
src/       veri üretimi, doğrulama, ayıklama, bölme (generate, validate, dedupe, split, review_dump, ...)
tts/       telaffuz sözlüğü taslağı; normalizasyon, servis ve değerlendirme (Faz 6)
data/      gold/, tts40/ (sentetik segmentler); raw/clean/final git'e girmez → Hugging Face Dataset
train/ eval/ cost/ demo/   eğitim yapılandırmaları, değerlendirme, maliyet modeli, Gradio demo (sıradaki fazlar)
docs/      experiments.md: her deneyin ayarları, sonuçları ve kararları
```

## Kurulum ve kullanım

```bash
uv sync                                   # Python 3.12+, Apple Silicon (MLX)
cp .env.example .env                      # anahtarları .env içine yaz (asla commit etme)

uv run python src/generate.py --deadline 2026-12-07T23:00:00   # üretim (kaldığı yerden devam eder)
uv run python src/generate.py --mock --limit 20                 # API'siz deneme
uv run python src/dedupe.py                                      # → data/clean/
uv run python src/review_dump.py [--ai --parts-t1 2]             # elle / yapay zekâ inceleme dosyaları
uv run python src/postfilter.py                                  # kalite kuralları + dışlama listeleri → filtered.jsonl
uv run python src/split.py --version v1.0                        # → data/final/ + MANIFEST.json
```

## Yol haritası

- [x] Spesifikasyon: şemalar, araçlar, kural kitabı, katalog, kategori matrisi
- [x] Öğretmen pilotu ve seçimi, prompt v2
- [x] Tam üretim + tekrar ayıklama (2.609 örnek), TTS-40 sentetik segmentleri, telaffuz sözlüğü taslağı (388)
- [x] Elle + yapay zekâ destekli inceleme, kalite filtresi → veri v1.0 (2.228 örnek + 150 test)
- [ ] Baseline'lar: bulut referansı + eğitilmemiş E4B (150 test)
- [ ] QLoRA eğitimi (3 yapılandırma) → fuse → LM Studio
- [ ] TTS hattı: normalizasyon + sözlük + OpenAI uyumlu servis
- [ ] Değerlendirme: otomatik metrikler, LLM hakem, uzman spot kontrolü; TTS WER/CER, UTMOS, RTF, dinleme testi
- [ ] Birleşik maliyet analizi, Gradio demo, model kartı, Hugging Face yüklemesi

## Gizlilik

Veri setindeki tüm profiller, antrenman geçmişleri ve kullanıcı mesajları **sentetiktir**. Gerçek kullanıcı verisi
yoktur. Bulut referans modellerinin çıktıları paylaşılmaz; yalnız özet metrikler raporlanır.

## Atıflar

- Gemma 4 (Google, Apache 2.0) · DeepSeek V4.1 Flash (MIT) · GLM-5.3 (Z.AI, GLM License) · Qwen3.8 (değerlendirme)
- yazgı-tts-1 (Apache 2.0; eğitim verisinde YODAS2, CC BY 3.0)
- Öğretmen modellere erişim: SSB EVREN LLM Çıkarımı
