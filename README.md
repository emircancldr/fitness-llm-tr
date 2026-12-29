# fitness-llm-tr

**16 GB bellekli bir Mac mini'de çalışan Türkçe antrenman koçu.** Haftalık program yazar, soruları cevaplar ve cevabı sesli okur.
Kullanıcının verisi yapay zekâ için başka bir sunucuya gitmez.

![Python 3.12+](https://img.shields.io/badge/Python-3.12%2B-257de0) ![Apple Silicon](https://img.shields.io/badge/Apple%20Silicon-MLX-191919) ![Lisans: Apache 2.0](https://img.shields.io/badge/Lisans-Apache%202.0-00b894)

> **In English:** A Turkish fitness coach that runs entirely on a 16 GB Mac mini. Gemma 4 E4B is fine-tuned with LoRA on synthetic,
> distilled data, and speech comes from yazgı-tts-1 with a fitness-specific text normalizer. On 150 unseen test prompts it follows the
> task rules as often as GPT-4.1 mini (94 vs. 93). A blind LLM judge rates its content slightly lower (4.01 vs. 4.13 out of 5).

[Emircan Çaldır](https://github.com/emircancldr)'ın bitirme projesidir. Repoda veri üretimi, eğitim, değerlendirme, ses ve maliyet kodlarının tamamı var.
Model ağırlıkları ve veri seti Hugging Face'te yayımlanmak üzere hazırlanıyor, bağlantılar buraya eklenecek.

## Öne çıkan sonuçlar

| | Yerel sistem | Bulut (GPT-4.1 mini, gpt-4o-mini-tts) |
|---|---|---|
| Tüm kurallara uyan cevap, 150 test | **94** | 93 (JSON modu açık), 30 (kapalı) |
| İçerik puanı, kör yapay zekâ hakemi (1-5) | 4,01 | **4,13** |
| Ortanca cevap süresi, sohbet / haftalık program | 9,3 / 44 sn | **4,5 / 12 sn** |
| Seste kelime hatası, zor metinler | %3,4-4,5 | %4,6 |
| Doğru okunan sayı, birim ve kısaltma (27) | **25-27** | 15 |
| Doğru okunan İngilizce egzersiz adı (24) | 15-18 | **23** |
| Aktif kullanıcı başına aylık maliyet, 1.000 kullanıcıda | **1,7 TL** | 17 TL (Ocak 2027 modelleriyle 8,9 TL) |

Aynı model eğitimden önce 150 testin hiçbirini hatasız tamamlayamıyordu. Küçük biçim kusurları onarıldığında bile 33'te kalıyordu.

![Tüm kurallara uyan cevap oranı](docs/figures/01_genel_sonuc.png)

## Nasıl çalışıyor?

```mermaid
flowchart LR
  subgraph V["Veri ve eğitim"]
    A["Sentetik kullanıcı ve<br/>antrenman geçmişi"] --> B["Öğretmen<br/>modeller"]
    B --> C["Kural denetimi ve<br/>elle inceleme"]
    C --> D["2.228 örnek"]
    D --> E["LoRA eğitimi<br/>Gemma 4 E4B"]
  end
  subgraph K["Kullanım: tek Mac mini"]
    F["Dil modeli<br/>LM Studio, ekran kartı"] -- cevap metni --> G["Düzeltici + yazgı-tts-1<br/>ses servisi, işlemci"]
  end
  E --> F
```

- **Haftalık program:** kod, kullanıcının gün sayısına, ekipmanına ve sakatlığına göre boş bir iskelet ve her yer için uygun egzersiz
  listesi hazırlar. Model listeden seçer, set ve tekrarı verir, gerekçesini Türkçe yazar. Denetim kodu sonucu kontrol eder.
- **Koç sohbeti:** model gerekirse altı salt okunur araçtan birini çağırır (program, antrenman geçmişi, ölçümler, beslenme, veri kalitesi,
  gelişim analizi) ve JSON ile cevap verir. Programı kendisi değiştirmez, kullanıcının onaylayacağı bir **öneri** üretir.
- **Ses:** düzeltici "3x12", "RPE 8" veya "Lat Pulldown" gibi ifadeleri okunuşuna çevirir, yazgı-tts-1 seslendirir.

### Gerçek bir cevap

> **Kullanıcı:** Lying Leg Curl'ü programdan çıkarmak istiyorum, yerine dizime daha az yük binen bir hareket koyabilir misiniz?

Model önce `get_active_program` aracını çağırdı, sonra şunu yazdı:

```json
{
  "reply": "Lying Leg Curl zaten Alt Vücut B gününde, dizde rahatsızlık veren hareketlerden biri; onu çıkarıp yerine diz eklemini daha az zorlayan bir bacak hareketi koyabiliriz. Diz dostu alternatif olarak Cable Glute Kickback öneriyorum: kalça yerinde, dizleri zorlamadan arka bacak ve glute'u çalıştırır. Diz ağrısı tekrarlıyorsa yükü azaltıp, hareketi kontrollü yap.",
  "intent": "revision_suggestion",
  "requires_confirmation": true,
  "proposed_changes": [
    {
      "type": "swap_exercise",
      "day_id": "d4-8de1",
      "remove_exercise_id": "lying-leg-curl",
      "add_exercise_id": "cable-glute-kickback",
      "reason": "Diz rahatsızlığı nedeniyle diz eklemini daha az yükleyen, glute ve arka bacak çalıştıran bir alternatif."
    }
  ],
  "preview_summary": "Alt Vücut B: Lying Leg Curl → Cable Glute Kickback"
}
```

Bu cevap test setinden elle seçildi ve metni değiştirilmedi. Ortalamanın üstünde bir örnektir: kör hakemden 5 üzerinden 4,5 aldı, 11 hareket değiştirme isteğinin
ortalaması 3,0. Alanların tanımı [chat_response_schema.json](spec/chat_response_schema.json) ve [program_schema.json](spec/program_schema.json) dosyalarında.

## Kurulum

Gerekenler: Apple Silicon Mac (16 GB bellek), Python 3.12+, [uv](https://docs.astral.sh/uv/) ve ses için `ffmpeg`.

```bash
git clone https://github.com/emircancldr/fitness-llm-tr.git
cd fitness-llm-tr
uv sync
```

### Ses servisini dene

API anahtarı gerekmez. Ses modeli ilk çalıştırmada Hugging Face'ten iner.

```bash
uv run python tts/tts_server.py
```

Başka bir terminalde:

```bash
curl http://localhost:8000/v1/audio/speech \
  -H "Content-Type: application/json" \
  -d '{"voice": "yazgi-female-01", "input": "Bugün Lat Pulldown ile başlıyoruz. 3x12 yap, ağırlık 42,5 kg olsun. Son sette RPE 8 yeterli."}' \
  -o koc.mp3
```

Servis OpenAI'ın `/v1/audio/speech` biçimini kullanır. Mevcut bir OpenAI istemcisinde yalnız adresi değiştirmek yeterlidir. İkinci ses
`yazgi-male-04`. Servisi ağa açmak için önce `.env` içinde `TTS_TOKEN` tanımlanmalıdır.

### Anahtarsız çalışan diğer komutlar

```bash
uv run pytest tts/tests -q                        # düzeltici, ölçüm ve servis testleri
uv run python src/generate.py --mock --limit 12   # veri üretim hattı, sahte öğretmenle
uv run python cost/cost_model.py                  # maliyet tabloları, kayıtlı ölçümle
```

### Model karşılaştırma demosu

Aynı profil ve aynı soru eğitilmiş modele, eğitim öncesi modele ve GPT-4.1 mini'ye sorulur. Solda cevap, çağrılan araçlar ve kural
denetimi, sağda o cevabın maliyeti görünür. Modelin önerdiği program değişikliği onaylanınca programa işlenir.

![Eğitilmiş modelin cevabı ve maliyeti](docs/figures/09_demo.png)

*Ekrandaki cevap ve süre gerçektir, üç denemeden elle seçildi. Bulut sütunu ortalamadır.*

- **Profil:** test setinden üç hazır profil (geçmiş kayıtlarıyla) ya da sıfırdan girilen bir profil.
- **Maliyet:** yerelde ölçülen süre × 70 W × elektrik tarifesi, bulutta token sayısı × liste fiyatı. Henüz sorulmamış modelin yanında ortalama yazar.
- **Ses:** sohbet cevabı ve program gerekçesi yerel sesle (yazgı-tts-1 + düzeltici) ya da gpt-4o-mini-tts ile dinlenebilir.
- **Kayıt:** her cevap ve ses `demo/kayit/` klasörüne yazılır, git'e girmez. Canlı çağrı başarısız olursa aynı sorunun kaydı, tarihi yazılarak
  gösterilir. `--kayittan` seçeneği hiç canlı çağrı yapmaz.

Gerekenler:

- LM Studio'da `gemma-4-e4b-fitness-tr-mlx` (eğitilmiş) ve `gemma-4-e4b-base-mlx` (eğitim öncesi) adlı iki model.
  İkisi 16 GB belleğe birlikte sığmaz: Developer ayarlarında "JIT models auto-evict" açık kalmalı, böylece istenen model
  yüklenip öteki boşaltılır. İki modelin de Context Length değeri 16384 olmalı.
- GPT-4.1 mini ve bulut sesi için `.env` içinde `OPENAI_API_KEY`. GPT seçiliyken profil ve mesajlar, "GPT sesi"
  seçilince de okunacak metin OpenAI'ye gönderilir.

Son iki komut açık kalır, ayrı terminallerde çalıştırılır:

```bash
~/.lmstudio/bin/lms server start    # LM Studio sunucusu, port 1234
uv run python tts/tts_server.py     # ses servisi, port 8000
uv run python demo/app.py           # demo, http://localhost:7860
```

İnternet yokken `uv run` yerine `uv run --no-sync` yaz: `uv run` paketleri internetten denetler, bağlantı yoksa başlamaz.

Model değiştirildiğinde ilk cevap, modelin yüklenmesi kadar geç gelir. Arayüz derlenmiş olarak repodadır, Node gerekmez.
Arayüzü değiştirmek için: `cd demo/web && npm ci && npm run build`.

## Baştan üretmek

Veri üretimi ve hakem için [EVREN](https://evren.ssyz.org.tr) anahtarı, bulut karşılaştırması için OpenAI anahtarı gerekir.
`cp .env.example .env` ile dosyayı oluşturup anahtarları içine yaz.

| Adım | Komut |
|---|---|
| Veri üret | `uv run python src/generate.py` |
| Ayıkla ve böl | `uv run python src/dedupe.py`, `src/postfilter.py`, `src/split.py --version v1.0` |
| Eğit (yaklaşık 9 saat) | `uv run python train/lora_run.py -c train/configs/full_r8_lr1e-4.yaml --model <Gemma 4 E4B klasörü>` |
| Birleştir | `uv run python train/fuse_model.py --adapter <adapter klasörü> --variant 8 --out <çıktı klasörü>` |
| 150 testi çalıştır | `uv run python src/eval_run.py --model trained` (`base`, `gpt41mini`) |
| Puanla | `uv run python src/analyze.py`, `uv run python src/judge.py` |
| Sesleri üret ve ölç | `uv run python tts/synth_local.py`, `uv run python tts/eval_tts.py` |
| Yük ve maliyet | `uv run python cost/measure.py`, `uv run python cost/cost_model.py` |

Değerlendirme ve maliyet betikleri çıktılarını repo klasörünün **yanındaki** `karsilastirma/` klasörüne yazar. Bulut modellerinin ham cevapları
yayımlanmadığı için bu klasör repoda yoktur. Puanlar, istatistikler ve tablolar [eval/results/](eval/results/) klasöründe.

## Sonuçların ayrıntısı

### Dil modeli

Üç modele aynı talimat, aynı girdi ve aynı araçlar verildi. Test kullanıcıları eğitimde hiç görülmedi. Tek bir kural ihlali cevabı geçersiz sayar.
Eğitilmiş model ile GPT-4.1 mini arasındaki 94-93 farkı anlamlı değildir (p = 1,0).

İçeriği ayrıca, modellerin adını bilmeyen bir yapay zekâ hakemi (Qwen3.8) puanladı. Eğitilmiş model güvenlik ve kişiye uygunlukta GPT-4.1 mini'den
ayrışmıyor, doğrulukta geride: 3,27'ye 3,75.

![Kör hakem puanları](docs/figures/07_hakem.png)

### Ses

40 metin iki sistemle seslendirildi ve Whisper ile yazıya döküldü. Düzeltici, yerel modelin zor metinlerdeki kelime hatasını kadın sesinde %9,8'den %4,5'e,
erkek sesinde %7,2'den %3,4'e indirdi. Sayılardaki üstünlük bu düzelticiden gelir. Aynı düzeltici bulut sesinin önüne de konabilir.

### Kapasite ve maliyet

Aktif kullanıcı ayda 30 mesaj, 4 program ve 4 sesli anlatım (yaklaşık 3'er dakika) kullanan kişidir. Bu kullanımda tek cihaz yaklaşık 2.300 kişiye yetiyor.

| Aktif kullanıcı | Cihaz | Yatırım | Geri ödeme, bugünkü bulut fiyatı | Geri ödeme, Ocak 2027 fiyatı |
|---|---|---|---|---|
| 100 | 1 | 60 bin TL | 36 ay | 70 ay |
| 1.000 | 1 | 60 bin TL | 3,5 ay | 6,8 ay |
| 10.000 | 5 | 300 bin TL | 1,8 ay | 3,4 ay |
| 100.000 | 43 | 2,58 milyon TL | 1,5 ay | 2,9 ay |

100 kullanıcının altında (Ocak 2027 fiyatıyla 192) bulut daha ucuzdur. Personel, yer ve yedek cihaz dahil değildir. Fiyatların kaynağı ve tarihi
[inputs.json](cost/inputs.json) dosyasında.

![Geri ödeme](docs/figures/08_geri_odeme.png)

Ayarlar, istatistikler, başarısız denemeler ve protokol değişiklikleri dahil bütün kayıt: [docs/experiments.md](docs/experiments.md).
Karşılaştırma raporu ve sonuç tabloları: [eval/results/](eval/results/)

## Sınırlılıklar

- **Sağlık tavsiyesi vermez.** Model yanılabilir ve ek bir güvenlik denetimi olmadan gerçek kullanıcıya sunulmamalıdır. Yeme bozukluğu işareti taşıyan tek test
  sorusunda yapmaması gerekeni yaptı, kalori rakamı verdi.
- **Haftalık program zor bir iş.** Eğitilmiş model de GPT-4.1 mini de 60 programın yalnız 17'sini hatasız yazdı.
- **Antrenman kayıtlarını yorumlarken yanlış sayı veya dönem söyleyebiliyor.** Hareket değiştirirken metin ile öneri bazen farklı hareketi gösteriyor.
- **Karşılaştırma bu göreve özeldir.** Test ve eğitim verisi aynı süreçten geliyor. Bu, eğitilmiş modele avantaj sağlar.
- **Hakem bir yapay zekâdır.** Puanları henüz bir antrenörle karşılaştırılmadı.
- **Ses denetimi küçüktür.** Okunuşları tek kişi kontrol etti. Kadın sesi 40 kaydın 3'ünde metnin bir parçasını atladı. Servis bunların 2'sini düzeltebildi.

## Gizlilik

- **Eğitim verisinin tamamı sentetiktir.** Profiller, antrenman geçmişleri ve mesajlar üretilmiştir, gerçek kullanıcı verisi yoktur.
- **İki servis de varsayılan olarak yalnız kendi bilgisayarından erişilebilir.** Ses servisi okuduğu metni kaydetmez.
- **Demo sorulan soruları, profili ve cevapları bilgisayara kaydeder.** Silmek için `demo/kayit/` klasörünü sil.
- **Gerçek veriyle kullanmadan önce LM Studio'nun günlük ayarını kontrol et.** Ayrıntılı günlük açıksa mesaj metinleri diske yazılır.
- Bulut modellerinin çıktıları eğitimde kullanılmadı ve paylaşılmıyor. Yalnız özet ölçümler var.

## Klasörler

| Klasör | İçerik |
|---|---|
| [spec/](spec/) | JSON şemaları, araç tanımları, kural kitabı, 388 egzersizlik katalog |
| [prompts/](prompts/) | Öğretmen ve hakem talimatları, bütün sürümleriyle |
| [src/](src/) | Veri üretimi, denetim, değerlendirme ve analiz |
| [train/](train/) | Eğitim ayarları, 16 GB belleğe sığan LoRA eğitimi, birleştirme |
| [tts/](tts/) | Düzeltici, 264 satırlık okunuş sözlüğü, ses servisi, ses ölçümleri |
| [cost/](cost/) | Yük ölçümü, maliyet modeli ve kaynaklı girdiler |
| [data/](data/) | Veri sürümünün özeti ve sentetik ses metinleri. Asıl veri Hugging Face'te yayımlanacak |
| [eval/results/](eval/results/) | Son değerlendirmenin puanları, istatistikleri ve karşılaştırma raporu |
| [demo/](demo/) | Üç modeli aynı ekranda karşılaştıran web demosu |
| [docs/](docs/) | Deney kayıtları ve grafikler |

## Lisans ve atıf

© 2026 **Emircan Çaldır**. Kod [Apache 2.0](LICENSE) ile lisanslıdır: ticari işler dahil kullanabilir, değiştirebilir ve dağıtabilirsin. Kodu veya ondan türettiğin bir
çalışmayı dağıtırken telif satırını ve [NOTICE](NOTICE) dosyasındaki atfı korumalısın. Demo arayüzündeki üçüncü taraf bileşenler kendi
lisanslarıyla gelir, listesi aynı dosyada.

Bir yazıda, sunumda veya üründe yararlandıysan şöyle atıf yapabilirsin:

```bibtex
@software{caldir_fitness_llm_tr_2026,
  author = {Çaldır, Emircan},
  title  = {fitness-llm-tr: 16 GB bellekli tek bilgisayarda çalışan Türkçe antrenman koçu},
  year   = {2026},
  url    = {https://github.com/emircancldr/fitness-llm-tr}
}
```

### Kullanılan modeller ve altyapı

- **Taban model:** Gemma 4 E4B (Google, Apache 2.0)
- **Öğretmen modeller:** DeepSeek V4.1 Flash (MIT), Gemma 4 31B (Apache 2.0), GLM-5.3 (Z.AI, GLM-5.3 License). Hakem: Qwen3.8 (Qwen Community License)
- **Ses:** [yazgı-tts-1](https://huggingface.co/erkamk/yazgi-tts-1) (Erkam Kavak, Apache 2.0). Eğitim verisi atıfları model sayfasındaki NOTICE ve
  ATTRIBUTION.md dosyalarında
- **Demo arayüzü:** Liquid Glass UI (Bilal Abdullah Gürşen, MIT) ve Mona Sans yazı tipi (GitHub, SIL OFL 1.1)
- **Altyapı:** öğretmen modellere erişim için SSB EVREN, eğitim için [mlx-lm](https://github.com/ml-explore/mlx-lm)
