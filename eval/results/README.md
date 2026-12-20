# Değerlendirme sonuçları

14 Aralık 2026'daki son değerlendirmenin yayımlanabilir özeti. Ayrıntılı yorum: [RAPOR.md](RAPOR.md).

Bu klasörde yalnız puanlar, sayılar ve istatistikler var. Modellerin cevap metinleri, ses kayıtları ve gerçek kullanım
metinleri yayımlanmıyor: bulut modellerinin (GPT-4.1 mini, gpt-4o-mini-tts) çıktıları kullanım şartları gereği paylaşılmıyor.
Betikler tam çıktılarını repo klasörünün yanındaki `karsilastirma/` klasörüne yazar; buradaki dosyalar onun kopyasıdır.

## Dil modeli (150 test, 5 koşu)

Koşular: `trained` eğitilmiş Gemma 4 E4B, `base` eğitim öncesi model, `gpt41mini` GPT-4.1 mini,
`base_json` ve `gpt41mini_json` aynı iki model JSON modu açıkken.

| Dosya | İçerik |
|---|---|
| [metrikler.csv](metrikler.csv), [sayilar.json](sayilar.json) | Koşu başına özet: kurallara uyan cevap sayısı, güven aralığı, puanlama türleri, süre, token |
| [puanlar.csv](puanlar.csv) | Her test ve koşu için tek satır: JSON geçerli mi, kurallara uyuyor mu, hata kodları, araç seçimi, süre, token |
| [testler.csv](testler.csv) | Koşuların ikili karşılaştırması: fark, %95 güven aralığı, McNemar p değeri, Holm düzeltmesi |
| [hatalar.csv](hatalar.csv) | Koşu ve görev başına hata kodlarının sayısı |
| [kategoriler.csv](kategoriler.csv) | Test kategorisi başına kurallara uyan cevap sayısı |
| [hakem_puanlar.csv](hakem_puanlar.csv) | Kör LLM hakemin (Qwen3.8) her cevaba verdiği 1-5 puanlar, iki turun ortalaması |
| [hakem_ortalamalar.csv](hakem_ortalamalar.csv) | Görev ve koşu başına hakem ortalamaları |
| [hakem_testler.csv](hakem_testler.csv) | Hakem puanlarında eşleştirilmiş Wilcoxon testleri ve bootstrap güven aralıkları |

## Ses (TTS-40)

| Dosya | İçerik |
|---|---|
| [ses/wer.json](ses/wer.json) | Whisper ile kelime ve harf hata oranı: sistem, ses ve kelime türüne göre (Türkçe, sayı, egzersiz adı) |
| [ses/kulak.json](ses/kulak.json) | Sayı, kısaltma ve egzersiz adlarının kulakla kontrolü (12 sentetik metin) |

Sistemler: A bulut sesi, B ham yazgı-tts-1, C yazgı-tts-1 + düzeltici ve okunuş sözlüğü.

## Maliyet

| Dosya | İçerik |
|---|---|
| [maliyet/maliyet.md](maliyet/maliyet.md) | İş başına maliyet, kullanıcı sayısına göre aylık maliyet ve geri ödeme tabloları |
| [maliyet/maliyet.json](maliyet/maliyet.json) | Aynı sonuçlar makinece okunur biçimde |

Girdiler ve kaynakları [cost/inputs.json](../../cost/inputs.json), ölçülen kapasite [cost/measured.json](../../cost/measured.json) dosyasında.

## Yeniden üretmek

```bash
uv run python src/analyze.py            # dil modeli puanları ve grafikler
uv run python src/judge.py --report     # hakem istatistikleri
uv run python cost/cost_model.py        # maliyet tabloları
```

Bu komutlar ham cevaplara ihtiyaç duyar (`src/eval_run.py` ve `src/judge.py` ile üretilir, bulut karşılaştırması için OpenAI anahtarı gerekir).
