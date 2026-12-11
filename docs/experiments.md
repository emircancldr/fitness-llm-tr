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
