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
