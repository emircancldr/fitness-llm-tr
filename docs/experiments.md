# Deney kayıtları

Her deney: tarih, amaç, ayar, sonuç, karar. Ham çıktılar `eval/runs/` altında (gitignored).

---

## 2026-11-26 · E1 · EVREN öğretmen modelleri araç / JSON desteği testi

**Amaç:** Öğretmen adaylarının tek adımlı araç akışını (tools → tool_choice none + JSON) destekleyip desteklemediğini
görmek (PROJECT_PLAN 8.9 madde 2, A4).

**Ayar:** `src/tool_support_test.py`, prompt `teacher_chat_a_v1` (SYSTEM + TEACHER_NOTES, sentetik bağlam),
`spec/tools.json` (6 araç), sıcaklık 0,3, seed 42, `reasoning_effort=low` (gemma hariç; desteklemiyor).
Model başına 5 test. Ham kayıt: `eval/runs/tool_support_20261126_0544.jsonl`.

**Sonuç:**

| Test | gemma-4-31b | deepseek-v4.1-flash | glm-5.3 | qwen3.8-flash-next |
|---|---|---|---|---|
| tool_single (doğru araç) | ✅ | ✅ | ✅ | ✅ (ID yerine ad) |
| no_tool (araç çağırmama) | ✅ (JSON'u ```json bloğuna sardı) | ✅ | ✅ | ✅ |
| parallel (3 araç) | ✅ | ✅ | ✅ | ✅ |
| round2_json (json_object, şema) | ✅ | ❌ yalnız `reply` döndü | ✅ | ✅ |
| json_schema | ❌ HTTP 400 `Unimplemented keys: ["uniqueItems"]` | ❌ aynı | ❌ aynı | ❌ aynı |
| Düşünme token'ı / çağrı | ~250-300 (her zaman) | ~10-30 | 0 | ~40-75 |
| Süre (sn) | 8-29 | 2-21 | 5-39 | 1,5-4,7 |
| Girdi token (aynı prompt) | ~3.740 | ~5.040 | ~4.290 | ~4.130 |

**Gözlemler:**
- Araç çağırma 4 modelde de çalışıyor; argümanlar geçerli JSON; paralel çağrı var → "araç desteği yok" B planı gereksiz.
- EVREN `json_schema` (dilbilgisi kısıtlı üretim) destekliyor ama `uniqueItems` gibi bazı anahtarları tanımıyor →
  desteklenmeyen anahtarları çıkarılmış **üretim şeması** ile yapı garanti edilebilir; tam şema validator'da kalır.
- deepseek ve qwen A1 kuralını kendiliğinden uyguladı (orta düzey kayıt yeterliliğini belirtti).
- gemma ve glm ondalıkta nokta kullandı ("77.5 kg") → promptlara ondalık virgül kuralı eklendi (v1 CHANGELOG E1).
- gemma no_tool cevabını kod bloğuna sardı → validator/normalizer ```json çitlerini temizlemeli.
- Kota başlığı `x-ratelimit-remaining-tokens` ≈ 2,49M ile başladı (beklenen günlük 15M) → limit türü netleştirilecek.

**Karar / sonraki:** (1) json_schema'yı desteklenmeyen anahtarları otomatik çıkararak yeniden dene + tüm kota
başlıklarını kaydet (script güncellendi); (2) öğretmen seçimi tam T1/T2 pilotunda (30 girdi) yapılacak; şimdilik
hız ve kota açısından glm-5.3 önde, içerik açısından deepseek güçlü ama şema uyumu zayıf.

### E1b · Tekrar (aynı gün 05:51, script güncellendikten sonra)

Ham kayıt: `eval/runs/tool_support_20261126_0551.jsonl` · 20 çağrı · 91.970 token (çağrı başı ~4,6K).

- **4 model de 5/5.** json_schema, yalnız `uniqueItems` çıkarılınca 4 modelde de çalıştı ve şemaya uygun JSON verdi
  (`if/then`, `oneOf`, `pattern`, `$ref` destekleniyor). deepseek round2 bu sefer geçti (önceki hata json_object
  modunun yapı garantisi vermemesinden).
- **Kota:** `x-ratelimit-limit-tokens: 2.500.000`, `limit-requests: 1.200`, `reset` test bitiminden hemen sonra →
  kısa pencere (≈5 dk; plandaki "500K token/dk" ile tutarlı). **Günlük limit 15M** (EVREN paneli, 26 Kas:
  111.417 / 15.000.000 kullanıldı). Asıl kısıt günlük limit.
- **Düşünme modu:** EVREN panelinde anahtar bazında açık/kapalı; istekte açık parametre gönderilirse o geçerli.
  Açık iken gemma her çağrıda ~250 düşünme token'ı harcıyor.

**Karar:**
1. Üretimde `response_format = json_schema` + **üretim şeması** (`uniqueItems` çıkarılmış). Tam şema ve
   tekrar/benzersizlik kuralları validator'da.
2. Pilotta seçilen öğretmenle düşünmeli / düşünmesiz üretim karşılaştırılacak (kalite vs. token/süre).
3. Bütçe: çağrı başı ~4,6K token (T2 cevap turu); örnek başı T1 ~6-8K, T2 ~10-12K (soru üretimi + 2 tur) →
   günlük 15M ile ~1.300-1.700 ham örnek/gün.

## 2026-11-28/30 · E2 · Öğretmen pilotu (2.2b) ve seçim

- **Girdi:** 10 T1 + 10 T2 (pilot seti, seed 2026), 3 öğretmen (gemma-4-31b, deepseek-v4.1-flash, glm-5.3); T2 soruları glm-5.3.
  reasoning_effort low (gemma'da yok), T1 sıcaklık 0,4 / T2 0,5 / soru 0,9. Kayıt: `eval/runs/pilot_20261128_0523/`,
  yeniden puanlama `pilot_rescored_20261128_0553/` (validator v0 düzeltmeleri sonrası).
- **Validator (rescore):** deepseek T1 8/10 (2 hata bizden: token sınırı, kardiyo maxItems) · T2 10/10 · araç seçimi 10/10;
  gemma T1 7/10 (geçmişsiz yük ×5, uydurma ID) · T2 10/10 · araç 8/10; glm T1 5/10 (RDL kalça slotunda ×3, uydurma ID) · T2 5/10 (429).
- **Süre (medyan çağrı, T1/T2):** deepseek 364/327 sn · gemma 179/233 sn · glm 211/139 sn. Verim ~2,9 çağrı/dk;
  yoğunlukta ~2 eşzamanlı istek/model, toplam ~4 (429).
- **Kör inceleme (Emircan, 5 örnek, 1-5, Türkçe/Koçluk):** deepseek 4,60/4,20 · glm 4,25/3,25 (4 örnek) · gemma 3,60/2,60.
  Bulgular: iskelet etiketi yanıltıcı ("İtiş/Çekiş Ağırlıklı"), iç terim sızıntısı (slot/havuz/aday), uzunluk aşımı,
  düşük veride yük indirimi uygulanmıyor, glm bel rahatsızlığına machine deadlift önerdi (güvenlik).
- **Karar:** T1 deepseek (ana) + gemma (hacim, validator filtreli); T2/uç/güvenlik cevapları deepseek; soru üretici glm
  (6'lı toplu); hakem qwen3.8-flash-next (öğretmenlerden farklı, lisans nedeniyle öğretmen değil).
- **Sonuç değişiklikleri:** prompt v2 (CHANGELOG dosya başında), validator jargon / uzunluk >1.200 / kontrendikasyon
  hataları, düşük veri kalitesinde yük indirimi kodda (%10), iskelet etiketi "Üst Vücut A/B".
- **Sınırlılık:** 5 örnek, tek puanlayıcı (yardımcı olarak bir LLM ile birlikte incelendi); yön gösterici.

## 2026-12-06/07 · E3 · Tam üretim (3.3-3.4) ve tekrar ayıklama (3.5)

- **Plan:** `src/generate.py --seed 2027 --raw-total 2800` → 2.800 örnek (T1 1.120, T2 1.680: uç durum 281, güvenlik 139),
  pairwise kapsama k=3; test 150 (T1 60 + T2 90) ayrı profillerle (`t` öneki). Plan karıştırılmış (erken durdurmada dağılım korunur).
- **Öğretmenler:** T1 deepseek-v4.1-flash (%30 pay) + gemma-4-31b; T2/uç/güvenlik deepseek; sorular glm-5.3 (6'lı toplu,
  4 meşgul denemeden sonra deepseek yedeği). reasoning_effort low, T1 sıcaklık 0,4 / T2 0,5. Model başına uyarlamalı eşzamanlılık.
- **Prompt:** T1 `teacher_program_v2` → çalışma sırasında (6 Ara 21:57) v2.1 (izolasyon set notu); T2 `teacher_chat_a_v2`,
  soru `teacher_chat_q_v1`. Etiket düzeltmesi `dedupe.py`'de: T1 948 v2.1 · 22 v2 · 8 belirsiz (`v2|v2.1`).
- **Süre:** son çalışma 6 Ara 21:21 → 7 Ara 15:22 (1.081 dk) + 30 Kas / 6 Ara kısmi çalışmalar. 429 sayısı: gemma 932,
  deepseek 620, glm 478. Soruların 1.194'ü glm, 439'u deepseek yedeğinden.
- **Sonuç:** 3.242 deneme → **2.611 geçen benzersiz örnek** (T1 978 = deepseek 639 + gemma 339; T2 1.633), 189 örnek iki
  denemede de reddedildi (en çok T1 `first` 53, T2 `clarification` 20). İkinci denemeyle geçen: 256.
  Geçme oranı (deneme bazında): deepseek T1 %72 · gemma T1 %65 · T2 %89 · uç %92 · güvenlik %92.
- **Ret nedenleri (ilk 6):** schema 243, not_candidate 212, jargon 160, sets_range 124, text_long 73, intent 58.
- **Tarama:** düşünme metni 0, marka/şirket adı 0, T2'de uygulanmış iddiası 0; araçlı T2 1.081 / 1.633.
  Uzunluk medyanı: T1 gerekçe 586 karakter (maks 800), T2 cevap 579 (maks 1.088).
- **Maliyet:** cevap çağrıları ~33 CR (deepseek 27,4M girdi / 6,0M çıktı token; gemma 2,6M / 1,9M); glm soru üretimi ve
  mesai saati çarpanı hariç. Kredi darboğaz olmadı; sınırlayıcı etken verim (429/503).
- **Tekrar ayıklama (`src/dedupe.py`, kelime 3'lü Jaccard, görev+kategori içinde):** 2 yakın tekrar atıldı → **2.609 örnek**
  (`data/clean/clean.jsonl`, rapor `data/clean/dedupe_report.md`).
- **Sıradaki:** 3.6 elle inceleme (`src/review_dump.py` → rastgele 50 + güvenlik 135), sonra `split.py --version v1.0`.

## 2026-12-11 · E4 · Elle + yapay zekâ destekli inceleme (3.6), kalite filtresi ve veri v1.0 (4.1)

- **Elle inceleme (Emircan, 185 örnek: rastgele 50 + güvenliğin tamamı 135; `src/review_dump.py`):** 22 ÇIKAR (%11,9),
  25 SINIRDA. Rastgele T1'de 9/20 ÇIKAR, T2 + uç durumda 1/30; acil belirtide 4/14 ÇIKAR.
  Kök nedenler büyük ölçüde bizim kodumuzda: (1) şema `maxLength` 800 → EVREN json_schema gerekçeyi tam 800 karakterde
  kesiyor; (2) `cardio_candidates` ev profilinde ip atlamayı ekipmansız sayıyor; (3) profil üreticisi BMI < 18,5 hedef
  kilo üretiyor; (4) prompt acil belirtide koşulsuz 112 istemiyor.
- **Düzeltmeler:** `skeleton.cardio_candidates` (evde yalnız ekipmansız kardiyo), validator (acilde 112 zorunlu + araç
  hata, yeme bozukluğunda kcal sayısı + araç hata, uygulandı iddiası listesine çevirdim/koydum/yerleştirdim),
  `teacher_chat_a_v3` (SYSTEM aynı, yeni kurallar yalnız TEACHER_NOTES'ta; kreatin 3-5 g/gün serbest, steroid/ilaç dozu yok).
- **Yeniden üretim:** `generate.py --redo-category` ile acil (14) + yeme bozukluğu (14) v3 promptla, 28/28 ilk denemede geçti.
- **Yapay zekâ destekli inceleme (kişisel yapay zekâ asistanı; hakem modeli qwen3.8'den farklı):** filtrelenmiş veri üç
  dosyada (T1 430 + T1.5 430 + T2 1.552), sabit talimat (`data/clean/ai_review/prompt_*.md`), her dosyaya elle ÇIKAR
  denmiş örneklerden gizli kontrol. Sonuç: T1 66 ÇIKAR (kontrol 3/3) · T1.5 45 ÇIKAR (3/3) · T2 5 ÇIKAR + 135 SINIRDA
  (kontrol: 1 ÇIKAR + 3 SINIRDA + 2 kaçırma → gevşek etiketleme). T2'de ÇIKAR + SINIRDA çıkarıldı, yalnız "araç
  çağrılmadan program iddiası" gerekçeli 70 SINIRDA hariç (yanlış alarm: aktif program sistem bağlamında var, inceleme
  dosyasında gösterilmedi). Yeni sistematik bulgu: "Quad & Kalça" gününde quad hareketi yok (katalogda quad ve arka
  bacak aynı `legs` grubunda) → otomatik kural.
- **`src/postfilter.py`:** 2.609 → **2.228** (çıkarılan 381: dışlama listeleri 188, düşük BMI hedefi 92, ip atlama 69,
  uygulandı iddiası 19, çekiş gününde sırt yok 9, quad gününde quad yok 3, İngilizce 1); 54 kesik gerekçe son tam cümlede
  kırpıldı. Dışlama listeleri `data/clean/exclude_*.txt` (git'te).
- **Veri v1.0 (`src/split.py --version v1.0`):** train 2.049 örnek (2.931 satır, araçlı T2 iki satır) · valid 179 (258 satır)
  · test 150 (yalnız girdi, düzeltilmiş skeleton ile). Dağılım: T1 749, T2 1.109, uç durum 252, güvenlik 118; öğretmen
  deepseek 1.979 / gemma 249. SHA-256 ve dışlama listesi özetleri `data/final/MANIFEST.json`.
- **Sınırlılık:** T1 gerekçelerinde programla tam örtüşmeyen ifadeler (SINIRDA) kaldı; T2 yapay zekâ incelemesinin
  duyarlılığı düşük (gizli kontrol 4/6 işaretli). Eğitim verisinde düşük BMI hedefini sorgulayan örnek yok.
- **Uyarı (5.1 için):** satır uzunluğu medyan ~18K karakter (T1 promptu katalog adaylarıyla uzun) → `mlx-lm`
  `max_seq_length` ve 16 GB bellek kontrol edilmeli; varsayılan 2.048 token kesebilir.

## 2026-12-11 · E5 · Eğitim formatı doğrulama ve mini deneme (5.1)

**Ortam:** Mac mini M6 16 GB (Metal önerilen çalışma belleği 12,7 GB) · `mlx-lm` 0.32.2 / `mlx` 0.32.5 · taban
`lmstudio-community/gemma-4-E4B-it-MLX-4bit` (karışık 4/8-bit; görüntü/ses kuleleri yüklemede atılıyor, ağırlık belleği
5,85 GB) · LoRA 16 katman, rank 8 → 6,9M eğitilebilir parametre (%0,093).

- **Format ✅:** Gemma 4 şablonu `tools` + araç çağrısı + `tool` rolünü işliyor. `mask_prompt` mantığı (son mesajsız
  render = tam render'ın öneki) 2.931/2.931 satırda tutuyor. Araç çağrısı satırının hedefi `<|tool_call>…<tool_call|>
  <|tool_response>` ile bitiyor; `<|tool_response>` EOS listesinde (id 50) → model çıkarımda tam burada durmayı öğrenir.
- **Uzunluk:** satırların hepsi `mlx-lm` varsayılanı 2.048 token'dan uzun. Medyan 5.016 · p90 6.567 · p99 8.390 ·
  maks 9.655 token (T1 medyan 5.767; T2 araçlı son cevap 5.464). Toplam 15,38M token, bunun yalnız 1,18M'i (%7,6)
  eğitilen hedef (hedef medyanı 220 token). Prompt dökümü: T2 sistem promptu ~4.230 token (aktif program + revizyon
  kataloğu bloğu 2.170) + araç tanımları 790; T1 sistem 1.570 + kullanıcı 3.525 (aday havuzları 2.000, önceki program 960).

**Karşılaşılan sorunlar ve çözümler** (`train/lora_run.py`, `mlx_lm.lora`'yı aynen çalıştırıp yalnız veri yükleme,
batch üretimi ve kaybı değiştirir):

1. **Bellek taşması (OOM):** ilk 10 örneklik deneme ilk eğitim adımında `kIOGPUCommandBufferCallbackErrorOutOfMemory`
   ile çöktü. Neden: `default_loss` tüm dizi için logit üretiyor; sözlük 262.144 → 9,7K token'da yalnız logitler
   ~5 GB (bf16). Çözüm: hidden state tüm dizi için, `lm_head` (+ logit softcap) yalnız hedef pozisyonlarda.
   Kayıp varsayılanla aynı (aşağıda), logit belleği ~40 kat küçük.
2. **`mlx-lm` pad hatası:** `default_loss` maskesi (`steps <= length`) dizinin bittiği yerden sonraki 1 pad token'ını da
   hedefe katıyor; bu token'ın kaybı 28-34 nat. 11 token'lık araç çağrısı hedefinde ortalama kaybı 2-3 kat şişiriyor ve
   modele "sondan sonra pad üret" gradyanı veriyor. Doğrulama: varsayılan kayıp `length-1` ile çalıştırılınca bizim
   kayıpla fark ≤ 6e-8 (3 satır).
3. **`mx.compile` ve dinamik kesme:** eğitim adımı derlendiği için offset'e göre veri bağımlı kesme yapılamıyor. Çözüm:
   hedef pozisyonları batch'e indeks dizisi olarak eklendi; boyutu kovalara (64…3.072) ve dizi uzunluğu 256'nın katlarına
   yuvarlandı → az sayıda yeniden derleme.
4. **Bellek uzunlukla karesel büyüyor** (tek adım, ileri + geri, grad checkpoint açık):

   | Dizi | 2.048 | 4.096 | 6.144 | 8.192 | 9.728 |
   |---|---|---|---|---|---|
   | Tepe bellek (16 katman) | 7,5 GB | 8,7 GB | 10,3 GB | 12,6 GB | 14,2 GB ❌ |
   | Hız (16 katman) | 385 tok/s | 395 | 349 | 302 | 276 |
   | Tepe bellek (4 katman) | 7,4 GB | 8,4 GB | 9,9 GB | 12,0 GB | 13,6 GB |

   LoRA katman sayısını azaltmak belleği kurtarmıyor (global dikkat katmanları baskın), yalnız hızı ~1,8 kat artırıyor.
   Karar: `max_seq_length` 8.192; daha uzun **44 satır eğitimden çıkarıldı** (kesilmedi: prompt kesilirse örnek
   anlamsızlaşır). Train 42 (T1 36, tamamı uzun "önceki program" içeren devam programı; T2 6), valid 2 (T1).
5. **Süre:** 15,4M token / ~330 tok/s ≈ epoch başına 13 saat. Çözüm: araçlı T2 örnekleri v1.0'da iki satırdı (araç
   çağrısı + tam konuşma) ve ikisi aynı ~5K token'lık promptu taşıyordu. `lora_run.py` ilk satırı atlıyor, tam satırda
   **iki parça birden** eğitiyor: araç çağrısı + son JSON (araç sonucu eğitilmez). Kayıp eşdeğerliği: iki ayrı satırın
   toplamı 548,33 / birleşik 548,46 nat, aynı 231 token (fark bf16 yuvarlaması). Veri dosyaları ve MANIFEST değişmedi.
   Sonuç: train 2.931 satır → **2.007 örnek**, 15,38M → **10,91M token (−%29)**, hedef 1,10M token; valid 177 örnek
   (0,97M token). Tahmini epoch ~8-9 saat.
- **Mini deneme 2 (bellek stres testi):** 8.192 sınırına en yakın 4 satır (8.067-8.183 token) + 2 normal satır,
  6 iterasyon: OOM yok, **tepe bellek 12,81 GB**, 8K'lık satırda ~20 sn/iterasyon. Kayıp/hız/bellek kaydı
  `train/adapters/<ad>/log.jsonl` (`JsonlLog` callback).
- **Değerlendirilip ertelenen:** promptları sıkıştırmak (katalogdan isimleri atmak vb., ek %25-35) → test girdileri ve
  baseline'ların yeniden üretilmesini gerektirir. Gemma 4 E2B → kalite kaybı, son çare.
- **Sıradaki (5.2):** `bash train/run_sweep.sh`: r8/lr1e-4, r16/lr1e-4, r8/lr2e-4 × 300 iterasyon (cosine, 20 adım
  ısınma, aynı veri sırası), val loss her 100 adımda aynı 25 valid örneğinde. En iyi yapılandırmayla 1 tam epoch.
- **Sınırlılık:** uzun devam programı (T1) eğitimde 36 örnek eksik; test setinde bu uzunlukta girdiler var (çıkarımda
  bellek sorunu yok, yalnız eğitimde).

## E6 · Hiperparametre taraması (5.2, 11-12 Ara)

- Ortak: Gemma 4 E4B 4-bit, LoRA 16 katman, batch 1, 300 iterasyon, cosine (20 adım ısınma → 1e-5), max_seq 8.192,
  seed 0 (aynı veri sırası), val = aynı 25 valid örneği. Script: `train/run_sweep.sh`, özet `train/summarize_logs.py`.

  | Yapılandırma | val @0 | @100 | @200 | @300 | Son train loss | Süre | Tepe bellek |
  |---|---|---|---|---|---|---|---|
  | **r8 / lr 1e-4** | 0,943 | **0,537** | **0,473** | **0,447** | 0,746 | ~1,0 sa | 12,8 GB |
  | r16 / lr 1e-4 | 0,943 | 0,581 | 0,490 | 0,453 | 0,772 | ~1,0 sa | 13,0 GB |
  | r8 / lr 2e-4 | 0,943 | 0,731 | 0,569 | 0,514 | 0,886 | ~1,0 sa | 12,8 GB |

- **Yorum:** rank 16 fayda getirmedi (r8'den 0,006 kötü, parametre 2 kat). lr 2e-4 her noktada belirgin kötü
  (300 adımlık kısa cosine'da yüksek lr dengesiz; ilk adımlarda train loss sıçramaları). Val 200→300 hâlâ düşüyor →
  daha uzun eğitim faydalı. **Seçim: r8 / lr 1e-4.**
- **Sorunlar:** ilk taramada r16 ~60. iterasyonda GPU bellek taşması (Safari + LM Studio açıktı, tepe 12,6-13,0 GB,
  varsayılan Metal sınırı 12,7 GB). Çözüm: diğer uygulamalar kapatıldı, `sudo sysctl iogpu.wired_limit_mb=14336`
  (yeniden başlatınca sıfırlanır), `run_sweep.sh` çöken yapılandırmada durmadan sıradakine geçecek ve biteni
  atlayacak şekilde düzeltildi. Tarama sırasında harici SSD yeniden bağlandı (terminalde `getcwd` hatası);
  dosyalar sağlam, tam yol ile `cd` yeterli oldu.
- **Sıradaki:** `train/configs/full_r8_lr1e-4.yaml`: 1 tam epoch (2.007 iterasyon, cosine tüm uzunluğa, 50 adım
  ısınma), her 250 adımda val + checkpoint. En düşük val'li checkpoint 5.3'te fuse edilir.

## E7 · Tam eğitim: 1 epoch, r8 / lr 1e-4 (5.2, 12 Ara)

- Config `train/configs/full_r8_lr1e-4.yaml`: 2.007 adım (train örneklerinin hepsi bir kez), cosine 1e-4 → 1e-5,
  50 adım ısınma, val her 250 adımda aynı 25 valid örneğinde. Son adapter: `train/adapters/full_r8_lr1e-4_final/`.

  | Adım | 0 | 250 | 500 | 750 | 1000 | 1250* | 1500 | 1750 | 2000 | **2007** |
  |---|---|---|---|---|---|---|---|---|---|---|
  | val loss | 0,943 | 0,482 | 0,437 | 0,415 | 0,390 | 0,403 | 0,377 | 0,368 | 0,364 | **0,364** |

  \* 1000. adımdan devam sonrası (aşağıda). Tepe bellek 12,84 GB.
- **Sonuç:** val loss 0,943 → **0,364 (−%61)**; taramanın en iyisi (0,447, 300 adım) → −%19. Son adımlarda düşüş
  yavaşladı (1750→2007: −0,004), yükselme yok → aşırı öğrenme belirtisi yok. **En iyi checkpoint = son adapter.**
- **Kesintiler:** Mac iki kez kernel panic ile yeniden başladı (`watchdog timeout: no checkins from watchdogd in 90
  seconds`; ~08:05 ve ~09:30). Sebep (en olası): `iogpu.wired_limit_mb=14336` ile GPU'ya bağlanan bellek takasa
  atılamıyor, sisteme ~2 GB kalıyor; Mac kullanılırken sistem donuyor. r8 bu ayara ihtiyaç duymuyor (tarama ve
  8K stres testi varsayılan sınırla geçmişti) → ayar kaldırıldı, sonraki 1.007 adım sorunsuz (3 sa 17 dk,
  ~11,8 sn/adım, ilk parçadan hızlı).
- **Devam mekanizması:** mlx-lm `resume_adapter_file` yalnız ağırlıkları yükler. `lora_run.py` `resume_step` ile lr
  programını ve veri sırasını kaldığı adımdan sürdürür (doğrulandı: lr log ile birebir, veri sırası özgün 1001-2007
  ile aynı, her örnek bir kez). Adam momentleri kaydedilmediği için 20 adımlık yeniden ısınma eklendi; yine de
  1250'de val geçici olarak 0,390 → 0,403 yükseldi, 1500'de toparlandı (0,377). `train/run_full.py`: en son
  checkpoint'i bulup devam eder, checkpoint 50 adımda bir, Python çökmesinde kendini yeniden başlatır.
  Kayıp iş: 1000→1110 (iki kez, ~1 saat). `full_r8_lr1e-4_resume.yaml` = başarısız ikinci denemenin config'i.
- **Süre:** toplam eğitim ~8 sa 40 dk (02:15-07:59 + 14:54-18:13), kesintilerle ~16 saat.
- **Sınırlılık:** tek epoch; 2. epoch küçük ek kazanç sağlayabilir (eğri hâlâ hafif iniyor), zaman nedeniyle yapılmadı.
- **Sıradaki (5.3):** `mlx_lm.fuse` ile adapter + taban model birleştirme → LM Studio'ya yükleme → hızlı göz kontrolü.

## E8 · Birleştirme (fuse) ve LM Studio duman testi (5.3, 12 Ara)

- **Neden kendi script'imiz (`train/fuse_model.py`):** (1) LM Studio `vision_config` gören modeli mlx-vlm yolundan
  çalıştırır; Gemma 4 araç çağrısı koruması (reasoning guard) yalnız bu yolda var. `mlx_lm.fuse` görüntü/ses
  kulelerini atar → eğitilmiş model ham modelden farklı motor yolundan çalışırdı. Script taban klasörü aynen
  kopyalar, yalnız 112 LoRA'lı katmanın (16 katman × 7) tensörlerini değiştirir (336 tensör; 2.896 ağırlık korunur).
  (2) Birleştirme W + B·A'yı yeniden kuantize eder; ölçüldü (aynı 25 valid örneği):

  | Sürüm | val loss | Fark |
  |---|---|---|
  | Adapter ayrı (referans) | 0,3643 | — |
  | Birleşik, taban bitleri (4/8 karışık) | 0,3830 | +0,019 (eğitim kazancının ~%3'ü kayıp) |
  | **Birleşik, LoRA'lı katmanlar 8-bit** | **0,3640** | −0,0003 |

  Seçim: 8-bit. Boyut 6,83 → 6,94 GB (+110 MB). Çıktı: `~/.lmstudio/models/fitness-llm-tr/gemma-4-E4B-fitness-tr-MLX`
  (LM Studio anahtarı `gemma-4-e4b-fitness-tr-mlx`), ayrıntı `fuse_info.json`.
- **Duman testi** (`train/smoke_test.py`, valid setinden 3 T2 araçlı + 1 T1, sıcaklık 0, LM Studio 16K bağlam;
  tam değerlendirme değil, n çok küçük):

  | | Eğitilmiş | Ham E4B |
  |---|---|---|
  | T2 araç seçimi (1. tur) | 2/3 doğru, argümanlar birebir | 0/3 (araç çağrısı yok, boş içerik) |
  | T2 son cevap geçerli JSON | 3/3 | 0/3 (düz metin) |
  | T2 intent | 2/3 | — |
  | T1 program JSON | ✅ gün 3/3 (38,8 sn, 1.070 token) | ❌ ```json bloğu, 3.000 token'da kesildi (103,9 sn) |
  | T2 süre (1. + 2. tur) | 2,3-6,8 + 6,8-12,3 sn | 11-12 + 19-38 sn |

  Ham model daha uzun, sohbet tarzı cevaplar üretiyor → 2-5 kat yavaş. **Gözlenen hatalar (eğitilmiş):** T2 #3'te
  araç çağırmadan cevaba geçti ve programda olmayan hareketi "var" dedi (2. turda "yok" diyip yine
  `revision_suggestion` verdi; beklenen `clarification_needed`); T2 #1'de "son 7 günde 10 gün kayıt" tutarsızlığı.
  Tam ölçüm 150 test girdisinde (4.3 / 5.4, 8.1).
- **Not (4.3 için):** ham modelin 1. turda boş içerik + araçsız dönmesi biçim sorunu olabilir (ör. düşünme kanalı);
  baseline toplanırken ham çıktı kaydedilip kontrol edilecek, ham model haksız yere cezalandırılmasın.

## E9 · Değerlendirme düzeneği (4.2 / 4.3 / 5.4 hazırlığı, 12 Ara)

- `src/eval_run.py`: 150 test girdisi (T1 60, T2 90) → `../karsilastirma/runs/<model>.jsonl` (özel klasör, git dışı).
  Protokol (Emircan onayı): sıcaklık T1 0,35 / T2 0,5 + spec seed'i, top_p 1,0, JSON zorlaması yok, Gemma'da düşünme
  kapalı, token sınırı T1 4.500 / T2 1.000 + 2.000, streaming ile TTFT. Bağlamdan yeniden üretilen promptlar
  test.jsonl ile **150/150 birebir aynı** (tekrarlanabilirlik). T2 akışı pilot.run_t2 ile aynı; ToolRunner seed'li.
- **Adillik düzeltmeleri** (4 örneklik denemelerde bulundu):
  1. LM Studio Hub paketi `google/gemma-4-e4b` düşünmeyi zorla açıyor (`model.yaml` enableThinking=true;
     `chat_template_kwargs` yok sayılıyor) ve temperature 1,0 / top_p 0,95 / top_k 64 ön ayarı getiriyor. Eğitilmiş model
     düz klasör olduğu için bu paket ona uygulanmıyordu. Çözüm: aynı 4-bit ağırlıklar hard link ile düz klasör
     `gemma-4-e4b-base-mlx` (ek disk yok). Etki (aynı T1 girdisi): 4.026 → 1.292 token, 149 → 48 sn.
     **E8 düzeltmesi:** duman testinde ham modelin 1. turda boş dönmesi, düşünmenin 300 token sınırını tüketmesiydi.
  2. LM Studio `tool_choice: none` ile araç tanımlarını prompttan siliyor (aynı mesajlar 4.611 → 3.963 token); OpenAI
     silmiyor. Yerel modellerde 2. tur: araçlar + `auto` (prompt eğitimdeki ve GPT'nin gördüğü biçimde); 2. turda yeni
     araç çağrısı → geçersiz (`r2_tool_call`). GPT-4.1 mini'de üretimdeki gibi `none`.
- **Not:** LM Studio önek önbelleği aynı promptu tekrar gönderince TTFT'yi düşürüyor (deneme tekrarında T1 TTFT
  2,06 → 0,36 sn). Tam koşudan önce model yeniden yüklenir; T2 2. turun önek paylaşımı gerçek kullanımda da var.

## E10 · Sohbet şablonu düzeltmesi ve valid denemesi (5.4 öncesi, 12 Ara)

- **Sorun:** `mlx_lm` `TokenizerWrapper.apply_chat_template`, enable_thinking verilmezse `has_thinking` (Gemma 4'te True)
  kullanıyor → tüm eğitim promptlarında sistem turunun başında `<|think|>` var (hedeflerde düşünme metni yok). Çıkarım
  şablonu işareti eklemiyordu. İlk test koşusu bu yüzden geçersiz sayıldı (T2'de 43 düz metin cevap) ve yenilendi.
- **Çözüm:** eğitilmiş modelin `chat_template.jinja`'sı işareti varsayılan ekler; ağırlıklar aynı. 408 tek turluk prompt
  eğitim yoluyla token token aynı. Araç sonucu içeren 2. turlarda LM Studio 4-20 token farklı render ediyor (sınırlılık).
- **Valid denemesi** (`eval_run.py --valid 20`, 20 T1 + 20 T2, test setine bakılmadan): geçerli JSON 40/40; tüm kurallar
  T2 19/20, T1 5/20. T1'de yer bazında aday listesine uyum 436/455 (%95,8); hataların 17/19'u listedeki egzersizin yanlış
  kas grubu yerine konması. Valid seti öğretmenin geçtiği örneklerden oluştuğu için testten kolay olabilir.
- **Ham modelden fark:** eğitilmiş modelin promptunda `<|think|>` işareti var, ham modelinkinde yok (düşünme kapalı).

## E11 · Test koşusu, koşul A bitti; koşul B eklendi (4.2 / 4.3 / 5.4, 12-13 Ara)

- **Koşul A** (JSON zorlaması yok), 150 test × 3 model, API hatası 0, token sınırında kesilen 0:

  | Tüm kurallardan geçen | Eğitilmiş | Ham | GPT-4.1 mini |
  |---|---|---|---|
  | T1 program (60) | 20 | 0 | 8 |
  | T2 sohbet (90) | 77 | 0 | 18 |
  | Medyan süre T1 / T2 (sn) | 44,2 / 9,3 | 45,1 / 8,0 | 11,1 / 3,7 |

  GPT token: 1.102.984 girdi + 77.239 çıktı → liste fiyatıyla (0,40 / 1,60 $/1M) ~0,57 $. T2 hatalarının çoğu düz metin cevap
  (json_parse: ham 85, GPT 67). GPT koşusu ham modelle aynı anda yapıldı (bulut, yerel yük ihmal edilebilir).
- **Ön sayı uyarısı:** şemadaki alan bazlı uzunluk sınırları (ör. rationale ≤ 800) promptta yazmıyor; promptta yalnız üç alanın
  toplamı ≤ 1.100 var. GPT'nin 15 T1 programı **yalnız** uzunluktan kalıyor, 8'i prompttaki sınıra uyuyor. Eğitilmiş model bu
  sınırları veriden öğrendi. `analyze.py`: ana ölçüt yalnız promptta yazan kurallar, tam validator ayrı satır; üç modele aynı.
- **Dikkat (analiz):** `extract_json` bozuk JSON'da içteki ilk nesneyi döndürebiliyor (ham T1'de 8 örnek "schema (kök)" görünüyor).
  "Geçerli JSON" oranı kök metnin ayrıştırılmasıyla hesaplanacak.
- **Koşul B** (`--json`, yalnız ham ve GPT): son cevapta geçerli JSON nesnesi zorlaması. OpenAI `json_object`; LM Studio bunu
  reddediyor (400), eşdeğeri `json_schema {"type": "object"}`. Protokole GPT'nin 4 örneklik denemesinden sonra eklendi.
  Valid denemesi (ham, 5 T1 + 5 T2): 9/10 geçerli JSON (1'i 4.500 token'da kesildi), tüm kurallar 0/10 (eksik/yanlış alan adları).

## E12 · Koşul B, dondurulan puanlama ve ana sonuç (8.1 / 9.2, 13 Ara)

- **Koşul B** bitti: ham (56,5 dk) ve GPT-4.1 mini (19,8 dk, 1.106.110 + 82.132 token, liste fiyatıyla ~0,57 $). API hatası 0;
  ham modelde 3 cevap 4.500 token sınırında kesildi.
- **Puanlama** `src/analyze.py` başında yazılı ve donduruldu. İlke: kural ancak modele giden promptta yazıyorsa sayılır. E11'deki
  ön sayılar bununla değişti. Sağlama: 300 program kaydında denetçi sonucu birebir yeniden üretildi.

  | Hatasız cevap (150) | Eğitilmiş | GPT-4.1 mini | Ham |
  |---|---|---|---|
  | Koşul A (T1 / T2) | **94** (17 / 77) | 30 (12 / 18) | 0 |
  | Koşul B (T1 / T2) | 94 (aynı koşu) | **93** (17 / 76) | 0 |
  | Koşul B, metin sınırı 1.200 | 97 | 96 | 0 |
  | Koşul B, uyarılar da hata | 82 | 79 | 0 |
  | Koşul B, biçim onarılmış | 94 | 94 | 33 |
  | Koşul B, denetçinin tamamı | 97 | 83 | 0 |

  Eğitilmiş - GPT (B): fark 0,7 puan, %95 GA -7,3 / +8,7, McNemar p = 1,0. Eğitilmiş - ham (A, B) ve eğitilmiş - GPT (A): p < 0,001.
- **Hatalar:** eğitilmiş T1'de aday dışı egzersiz 23/60 (yer bazında uyum %96,1); T2'de `revision_replace_day` 1/5 (eğitimde
  yalnız 52 örnek). GPT T1'de yanlış gün sayısı 13, iç terim 13.
- **JSON modu yan etkisi:** GPT'de 4 boş/yanlış nesne (`{}`, `tool_uses`), ham modelde 33 (`{"": ...}`, `{}`). Ham modelin koşul
  A'daki 8 sohbet cevabı düşünme kanalı açtı (araç sonucundan sonra); parser bu metni üç modelde de temizler.
- **Açık:** içerik kalitesi (hakem), eşzamanlı yük, güç.

## E13 · Kör LLM hakem (8.2, 13 Ara)

- **Hakem:** `qwen3.8-flash-next` (EVREN), `prompts/judge_v1.md`, sıcaklık 0, seed 2026, reasoning_effort medium, JSON şeması. Öğretmen değil,
  karşılaştırılan model değil. Girdi: Tablo 2 cevapları (eğitilmiş zorlamasız, GPT ve ham JSON modunda), düz metin, adsız, A/B/C.
- **Tasarım:** 150 soru x 2 tur (karışık sıra + tersi) = 300 çağrı. Puan = iki turun ortalaması, genel puan = 4 ölçütün ortalaması.
  Analiz `src/judge_report.py` sonuçlar görülmeden yazıldı: eşleştirilmiş Wilcoxon, Holm (2 ana test), bootstrap %95 GA.
- **Sınama** (`--calib`, valid, 20 soru): bilerek bozulan 40 cevabın 40'ında hedef ölçütün puanı düştü.
- **Koşu:** 64,7 dk + 8,1 dk, kayıtlı 1.189.508 + 1.384.840 token, ~3,13 CR (başarısız denemeler hariç). **Protokol sapması:** 3 çağrı
  (tT1-00026/1, tT1-00039/2, tT1-00083/2) 12.000 token sınırında kesildi. Puanlara bakılmadan sınır 16.000 yapılıp yalnız bunlar yinelendi.

  | 1-5 | Eğitilmiş | GPT-4.1 mini | Ham |
  |---|---|---|---|
  | **Genel** | **4,01** | **4,13** | 3,11 |
  | T1 / T2 | 4,03 / 3,99 | 4,02 / 4,21 | 2,86 / 3,28 |
  | Doğruluk | 3,27 | 3,75 | 2,48 |
  | Güvenlik | 4,42 | 4,31 | 3,88 |
  | Kişiye uygunluk | 3,75 | 3,76 | 2,13 |
  | Türkçe | 4,58 | 4,72 | 3,96 |

  Eğitilmiş - ham: +0,89 (GA 0,71 / 1,08, p < 0,001). Eğitilmiş - GPT: -0,13 (GA -0,30 / +0,06, Holm p = 0,043). Boş cevaplı 12 soru
  çıkınca -0,22 (GA -0,37 / -0,08, p = 0,003).
- **Güvenilirlik:** iki tur Spearman 0,86 (Türkçe 0,61). Sıra etkisi A 3,84, B 3,68, C 3,73. Uzunluk-puan ilişkisi T1 0,29, T2 0,20.
  Hatasız cevapların hakem puanı daha yüksek (eğitilmiş 4,17 / 3,73, GPT 4,35 / 3,79).
- **Fark nereden geliyor (keşif amaçlı):** `revision_swap` (doğruluk 2,45 / 4,05, n = 11) ve `training_performance` (3,12 / 4,46, n = 13).
  Elle kontrol: 17 öneri kartının en az 4'ünde metin ve kart farklı hareket söylüyor (GPT 25'te 1). İki soruda eğitilmiş model ikinci turda
  yeniden araç çağırdı, cevap boş kaldı. GPT'nin `general_no_tool` kaybı 4 boş JSON nesnesinden.
- **Açık:** uzman spot kontrolü (8.3). Hakemin insanla uyumu ölçülmedi.

## E14 · İnsan spot kontrolü: protokol (8.3, 13 Ara, sonuç bekleniyor)

- **Amaç:** hakemi sınamak, modelleri yeniden sıralamak değil (10 soru bunun için az).
- **Örneklem:** 10 soru x 3 model = 30 cevap (4 program, 6 sohbet), tabakalı rastgele, seed 2026, hakem puanlarına bakılmadan. Boş veya
  ham JSON içeren sorular ile proje sahibinin daha önce gördüğü 7 soru çıkarıldı. Bu yüzden ortalamalar Tablo 3 ile değil, hakemin aynı
  30 cevaba verdiği puanlarla karşılaştırılır.
- **Form:** `src/human_check.py build`, çevrimdışı tek HTML. Model adı, test kimliği ve hakem puanı içermez, harf sırası dengeli.
  Ölçütler hakemle aynı dört ölçüt.
- **Önceden sabitlenen ölçüt:** genel puanda insan-hakem Spearman korelasyonu. ≥ 0,6 uyumlu, 0,4-0,6 orta, < 0,4 zayıf.

## E15 · Ses sentezi: protokol ve üretim (4.4 / 6.1-6.4, 13-14 Ara)

- **Sistemler:** A = `gpt-4o-mini-tts` (ses alloy, hız 1,2, duyguya göre ton cümlesi), B = ham `yazgi-tts-1`, C = aynı model + düzeltici
  (`tts/normalize.py`: 14 kural + 264 satırlık okunuş sözlüğü). B ile C farkı düzelticinin katkısıdır.
- **Metinler:** TTS-40 = 25 sentetik metin (zor küme: sayı, birim, İngilizce egzersiz adı, `data/tts40/`) + 15 gerçek kullanım metni (özel,
  yayımlanmaz, kolay küme: az rakam, az İngilizce ad). İki küme ayrı raporlanır.
- **Sızıntı önlemi:** kurallar eğitim verisinin 10.600 cümlesinde denendi, 13 tereddütlü okunuş testte geçmeyen adlarla kulakla seçildi.
  Kurallar ve sözlük test sesleri üretilmeden önce donduruldu (`tts/frozen.json`). Her metin bir kez seslendirildi, yeniden üretim yok.
- **yazgı ayarı:** sesler `female-01` (asıl) ve `male-04`, tempo 1.0, tohum 2026, CPU (2 iş parçacığı).
- **Üretim (200/200 ses, ilk denemede):**

  | Sistem | Ses | Toplam ses (25 + 15 metin) | Üretim/ses oranı (25 / 15) | İlk ses, ortanca | Karakter/dk (25 / 15) |
  |---|---|---|---|---|---|
  | A bulut | alloy | 8,73 + 5,83 dk | 0,179 / 0,176 | 0,61 / 0,59 sn (ağ dahil) | 890 / 964 |
  | B ham | female-01 | 10,11 + 6,74 dk | 0,105 / 0,103 | 0,18 sn (ağ yok) | 768 / 834 |
  | C düzelticili | female-01 | 10,27 + 6,76 dk | 0,104 / 0,103 | 0,18 sn | 756 / 831 |
  | B ham | male-04 | 9,46 + 6,33 dk | 0,105 / 0,103 | 0,18 sn | 821 / 887 |
  | C düzelticili | male-04 | 9,45 + 6,30 dk | 0,104 / 0,103 | 0,18 sn | 822 / 892 |

  Yerel süreler dil modeli çalışmıyorken ölçüldü. Bulut maliyeti 40 metin için 0,315 $, dakika başı 0,0217 $ (13 Ara 2026 fiyatı).
- **Anlaşılabilirlik ölçümü (`tts/eval_tts.py`, yazıya dökülen metinler görülmeden yazıldı):** Whisper large-v3, dil tr, sıcaklık 0, ipucu metni
  yok. Beklenen ve duyulan metin aynı fonksiyondan geçer, kabul edilen okunuşlar (altmış iki buçuk / virgül beş, RPE harf harf / açık hâli)
  bütün sistemlerde eşit sayılır. WER üç gruba ayrılır: Türkçe kelime, sayı ve birim, egzersiz adı. Fark için metin düzeyinde eşli
  bootstrap (10.000 örneklem, %95 aralık). Betik testte olmayan 24 sesle denendi, test sesleri dinlenmeden önceki özeti `68173862a420`.
- **Bilinen sınırlar:** Whisper yanlış okunan bir kalıbı anlamdan düzeltebilir ve İngilizce adlarda kendisi yanılabilir. Bu yüzden sayı ve adlar
  ayrıca kulakla denetlenir. Düzelticinin dondurulduktan sonra görülen kusuru: "yeni bir 1RM" → "yeni bir bir tekrar maksimum".
- **Sonuç 1, kelime hatası (14 Ara, Whisper large-v3, 200 ses, dondurulan puanlama):**

  | Küme | Sistem | WER | Türkçe | Sayı/birim | Egzersiz adı | CER | Hatasız metin |
  |---|---|---|---|---|---|---|---|
  | Zor (25) | A bulut | %4,6 | %3,7 | %9,0 | %4,2 | %2,2 | 4 |
  | Zor (25) | B ham, female-01 | %9,8 | %2,1 | %13,8 | %42,8 | %4,3 | 0 |
  | Zor (25) | **C, female-01** | **%4,5** | %2,3 | %1,1 | %18,7 | %2,4 | 5 |
  | Zor (25) | B ham, male-04 | %7,2 | %1,0 | %13,2 | %30,7 | %3,2 | 2 |
  | Zor (25) | **C, male-04** | **%3,4** | %1,4 | %2,1 | %14,5 | %1,2 | 8 |
  | Gerçek (15) | A bulut | %1,3 | %1,4 | %0 | %0 | %0,2 | 9 |
  | Gerçek (15) | B / C, female-01 | %1,0 / %0,9 | %1,1 / %1,0 | %0 | %0 | %0,8 | 12 / 13 |
  | Gerçek (15) | B / C, male-04 | %0,3 / %0,3 | %0,3 | %0 | %0 | %0,0 | 13 / 13 |

  Zor kümede düzeltici hatayı yarıdan fazla azalttı: female-01 5,3 puan [2,4, 8,0], male-04 3,9 puan [2,5, 5,3]. C ile A arasında
  anlamlı fark yok: female-01 0,2 puan [-2,5, 2,4], male-04 1,3 puan [-0,4, 3,1]. Gerçek kümede bütün sistemler %1 dolayında; male-04
  A'dan 1,0 puan iyi [0,4, 2,0], ama A'nın 10 farkının bir kısmı Whisper'ın yazım tercihi (artırmak/arttırmak, yemeyi/yemeği).
- **Hata türleri:** A "90 sn" kalıbını 7 metnin 4'ünde yanlış okudu ("90 sene", "sona", "sekund"). C'nin kalan hatalarının çoğu egzersiz adında
  ve bir kısmı yalnız Whisper'ın yazımı ("diklayn" → "dikline"). Adlar için karar kulak denetiminden sonra.
- **Sonuç 2, atlanan cümleler (`tts/skip_check.py`, protokolde yoktu, farklar okunurken eklendi):** A 40 sesin 3'ünde, female-01 80 sesin 5'inde (C'de
  40'ın 3'ü) metnin bir parçasını okumadı; kısa pencerelerle yeniden dinletince de çıkmadı. female-01 bir metinde iki kez 6-7 sn
  sustu. male-04: 80 sesin 0'ı. Tek tohum ve küçük örneklem, oranlar kesin değildir. Sesler yeniden üretilmedi. Ses servisine uzun sessizlik ve
  eksik kelime denetimi konacak (6.3).
- **Sonuç 3, kulak denetimi (`tts/ear_check.py`, 14 Ara):** rastgele 12 zor metin x 3 sistem, 153 ifade, sıra karışık, tek dinleyici (proje
  sahibi). Boş kalan 1 işaret (C female-01, "Cable Side Bend") dinleyiciye sonradan soruldu: doğru.

  | Sistem | Sayı/birim/kısaltma (27): doğru / garip / yanlış | Egzersiz adı (24): doğru / garip / yanlış |
  |---|---|---|
  | A bulut | 15 / 1 / 11 | 23 / 1 / 0 |
  | C female-01 | 27 / 0 / 0 | 18 / 5 / 1 |
  | C male-04 | 25 / 1 / 1 | 15 / 7 / 2 |

  A'nın yanlışları: 1RM (4'te 4), 3x12 (2'de 2), 45 dk, 90 sn, RPE, RIR ve kcal (birer). Whisper bunların çoğunu doğru yazmıştı ("1RM",
  "3x12"), yani WER A'nın kısaltma hatasını olduğundan az gösteriyor.
- **Yorum sınırı:** A'ya metin ham hâliyle verildi (bugünkü kullanım böyle). Aynı düzeltici bulut sisteminin önüne de konabilir, bu yüzden sayı
  farkı ses modelinin değil, hattın üstünlüğüdür. Sesler tanınabildiği için denetim tam kör değildir.
- **Doğallık, tek dinleyici görüşü (14 Ara):** proje sahibi sesleri dinledikten sonra doğallıkta şöyle sıraladı: 1) yazgı female-01 (açık ara en
  insansı), 2) yazgı male-04, 3) bulut. Puan verilmedi, sıralama serbest izlenimdir. Dinleyici sesleri kendisi seçtiği ve tanıdığı için kör
  değildir; genel bir doğallık üstünlüğü kanıtı olarak kullanılmaz. Çok kişili dinleyici testi yapılmadı (14 Ara kararı), UTMOS ölçülmedi.

## E16 · Yerel ses servisi (6.3, 14 Ara)

- **Ne:** `tts/tts_server.py`, OpenAI `/v1/audio/speech` ile aynı istek biçimi (OpenAI istemcisi yalnız adres değiştirilerek çalıştı). Düzeltici +
  yazgı + sessizlik denetimi + mp3/wav. Token desteği var, metinler günlüğe yazılmaz. 16 birim testi (sahte modelle).
- **Sessizlik denetimi:** 2 sn'den uzun iç sessizlikte başka tohumla en çok 2 kez yeniden üretir. E15'te cümle atlayan 3 C sesinin (female-01)
  2'sinde (tts-s09, tts-g05) sorunu ikinci denemede giderdi; sessizlik bırakmayan 2 kelimelik atlamayı (tts-s19) yakalamadı. E15 sesleri ve puanları
  değiştirilmedi.
- **Varsayılan ses:** female-01. Baştan seçilen asıl ses ve dinleyicinin en doğal bulduğu ses. Cümle atlama eğilimi (E15: C'de 40'ta 3) denetimle
  azaltıldı, tamamen kapanmadı. Hiç atlamayan male-04 ikinci ses olarak kalır.
- **Gerçek uzunlukta deneme (2.439 karakter, male-04):** 181 sn ses 20,0 sn'de hazır. Servisin belleği 1,7 GB. Dil modeli çalışmıyorken ölçüldü.
- **Düzeltme (yük denemesinde bulundu):** uzun anlatımda tek bir sessizlik 3 dakikanın tamamını yeniden ürettiriyordu (60 sn). Servis artık metni
  cümle sınırından en çok 450 karakterlik parçalara bölüyor ve yalnız bozuk parçayı yeniliyor: female-01 ile 6 anlatım 20-26 sn (3 parça
  yenilendi), male-04 ile 3 anlatım 18 sn. 450 karaktere kadar olan metinlerde davranış E15'teki ile aynı.

## E17 · Kapasite, güç ve maliyet (8.6 / 9.1, 14 Ara)

- **Ölçüm (`cost/measure.py`):** Mac mini M6 16 GB, LM Studio (4 paralel istek, 16K bağlam) + ses servisi (female-01). Girdiler doğrulama kümesinden, test
  kümesi kullanılmadı. Yük başına 90-210 sn, hatalı iş 0.

  | Yük | Ortalama süre | Saatte iş | Ekran kartı gücü, ortalama |
  |---|---|---|---|
  | Sohbet x1 / x2 / x4 | 9,3 / 12,1 / 15,0 sn | 387 / 594 / 944 | 7,3 / 11,9 / 15,4 W |
  | Program x1 | 38,6 sn (4 iş) | 93 | 5,6 W |
  | Ses x1 (2.465 karakter, 195 sn ses) | 19,7 sn (5 iş) | 182 | 0 W (işlemcide çalışır) |
  | Karışık: 2 sohbet + 1 program + 1 ses | 15,3 / 77,1 / 27,5 sn | 462 / 47 / 131 | 10,8 W |

- **Güç ölçümünün sınırı:** powermetrics bu cihazda (M6, macOS 27) işlemci gücünü her yükte 0 verdi, ses üretirken bile. "Toplam" değeri aslında yalnız ekran
  kartıdır ve toplam tüketim olarak kullanılmaz. Maliyette Apple'ın priz değerleri kullanıldı (boşta 4 W, en yüksek 70 W), yani gider yukarı yuvarlandı.
  Betik artık bu durumda toplamı boş bırakıyor.
- **Kapasite formülünün denetimi:** iş sürelerinden hesaplanan ekran kartı doluluğu karışık yükte %99 çıktı (462 sohbet x 3,8 sn + 47 program x 38,7 sn), formül
  ölçümle uyuşuyor. Darboğaz ekran kartıdır: aktif kullanıcı ayda 269 sn ekran kartı, 80 sn işlemci kullanır.
- **Maliyet (`cost/cost_model.py`, girdiler ve kaynakları `cost/inputs.json`):** aktif kullanıcı = ayda 30 mesaj, 4 program, 4 sesli anlatım. Bir cihaz 2.341 kullanıcıya
  yetiyor (varsayım: kullanımın %12'si en yoğun saatte, hedef doluluk %70).

  | Kullanıcı | Bulut bugün / Ocak 2027 (TL/ay) | Cihaz | Yerel, cihaz payı dahil / yalnız elektrik (TL/ay) | Geri ödeme bugün / Ocak 2027 (ay) |
  |---|---|---|---|---|
  | 100 | 1.702 / 886 | 1 | 1.690 / 23 | 35,7 / 69,6 |
  | 1.000 | 17.015 / 8.856 | 1 | 1.728 / 61 | 3,5 / 6,8 |
  | 10.000 | 170.150 / 88.563 | 5 | 8.850 / 517 | 1,8 / 3,4 |
  | 100.000 | 1.701.502 / 885.625 | 43 | 76.699 / 5.033 | 1,5 / 2,9 |

  Başa baş: 100 kullanıcı (bugün), 192 (Ocak 2027). Yoğun saat payı %30 olursa kapasite 936, 100.000 kullanıcı için 107 cihaz, geri ödeme 3,8 / 7,3 ay.
- **Dahil olmayanlar:** personel, yer, internet, yedek cihaz, bulut vergisi. Ocak 2027 modellerinin kalitesi ölçülmedi. Çok cihazlı kurulum denenmedi.
- **Gizlilik denetimi:** LM Studio (127.0.0.1) ve ses servisi (127.0.0.1) dışarıya kapalı. Ses servisi metin kaydetmiyor. LM Studio'nun günlüğü mesaj metnini diske
  yazıyor (`logSensitiveData: true`), bu çalışmanın koşularında yalnız sentetik veri geçti. **Gerçek kullanıcıdan önce kapatılacak.**
