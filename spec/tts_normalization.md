# TTS fitness normalizasyonu: kural listesi v1

> `tts/normalize.py` bu belgeye göre yazılır (Adım 6.1). Her kural için birim testi (`tts/tests/`) yazılır.
> Sürüm: v1 · 26 Kasım 2026

## Hat içindeki yeri

```
metin ─► (1) fitness kuralları (bu belge, normalize.py) ─► (2) telaffuz sözlüğü (lexicon.tsv → pronunciations)
      ─► (3) yazgı ön işleyicisi (normalizer-tr 0.7.0: sayı, tarih, saat, para, yüzde) ─► (4) yazgı-tts-1
```

Kendi kurallarımız yazgı'nın ön işleyicisinden **önce** çalışır ve yalnız onun yanlış okuduğu kalıpları düzeltir.
Doğru okuduklarına dokunmayız (çift çeviri hatası riski).

## yazgı'nın zaten doğru okudukları (26 Kas testi, dokunulmaz)

| Yazılı | Okunuş |
|---|---|
| `3 set 10 tekrar` | üç set on tekrar |
| `80 kg`, `kg'a` | seksen kilogram, kilograma |
| `90 sn`, `20 dk`, `5 km`, `120 g` | doksan saniye, yirmi dakika, beş kilometre, yüz yirmi gram |
| `%10` | yüzde on |
| `3-4 gün`, `8-12 tekrar` | üç ila dört gün, sekiz ila on iki tekrar |
| `18:30`, `12 Aralık`, `2. set` | on sekiz otuz, on iki Aralık, ikinci set |

## Düzeltilecek kalıplar (26 Kas testinde yanlış okunanlar)

| # | Kalıp | Örnek | yazgı ham çıktı ❌ | Hedef okunuş ✅ |
|---|---|---|---|---|
| F1 | set × tekrar | `3x12`, `4 x 8`, `3×10-12` | "üçxon iki", "dört çarpı sekiz" | "üç set on iki tekrar", "üç set on ila on iki tekrar" |
| F2 | `N x` / `Nx` (kez) | `haftada 2x` | "ikix" | "haftada iki kez" |
| F3 | buçuklu sayı | `62.5 kg`, `62,5 kg`, `1.5 L` | "altmış iki nokta beş" | "altmış iki buçuk kilogram", "bir buçuk litre" |
| F4 | noktalı ondalık | `82.4 kg` | "seksen iki nokta dört" | önce `82,4` → "seksen iki virgül dört" |
| F5 | birim + kesme ekli | `82,4 kg'sın`, `20 dk'lık`, `5 km'lik` | "seksen iki,dört kg'sın" | "seksen iki virgül dört kilogramsın", "yirmi dakikalık" |
| F6 | bölü zaman | `150 dk/hafta`, `2 L/gün` | "yüz elli dakika hafta" | "haftada yüz elli dakika", "günde iki litre" |
| F7 | dakika:saniye | `1:30 dk dinlen` | (saat gibi okunur) | "bir dakika otuz saniye dinlen" |
| F8 | kcal | `2500 kcal` | "iki bin beş yüz kcal" | "iki bin beş yüz kilokalori" |
| F9 | 1RM / %1RM | `1RM`, `%80 1RM` | "birRM" | "bir tekrar maksimum", "bir tekrar maksimumun yüzde sekseni" |
| F10 | gün kısaltmaları | `Pzt, Çar, Cum` | okunmaz | "Pazartesi, Çarşamba, Cuma" |
| F11 | kısaltma/akronim | `RPE 8`, `RIR 2`, `HIIT`, `BMI`, `DOMS`, `zone 2` | "re pe e", "he ı ı te", "be me ı" (İngilizce I → ı hatası) | sözlükten (aşağıda); okunuş kulakla seçilir |
| F12 | emoji, sembol, madde işareti, markdown | `😅`, `•`, `**`, `#`, `@`, `→` | olduğu gibi kalır | silinir (`→` "sonra", `&` "ve") |

**Sıra önemli:** F7 → F1/F2 → F9 → F3/F4 → F5 → F6 → F8 → F10 → F12. (Örn. `3x62.5` önce set kalıbı
olarak yakalanmamalı; F1 yalnız `x`'in iki yanında tam sayı varsa çalışır.)

## Telaffuz sözlüğü (`tts/lexicon.tsv`)

- **Kelime düzeyi:** katalogdaki 388 İngilizce isim yalnız **225 farklı kelimeden** oluşur (en sık: dumbbell 64,
  press 60, barbell 49, cable 44, machine 42, curl 42, squat 30...). Kelime sözlüğü tüm kataloğu kapsar.
- **İfade düzeyi istisnalar:** kelime kelime okununca bozulanlar (ör. `push-up` → "puş ap", `pull-up`,
  `t-bar`, `good morning`, `farmer's walk`).
- **Akronimler (F11):** her biri için 2 aday okunuş, Adım 6.2'de kulakla seçilir:

| Akronim | Aday 1 (Türkçe harf / açılım) | Aday 2 (spor salonu dili) |
|---|---|---|
| RPE | "zorlanma derecesi" | "ar pi i" |
| RIR | "yedekte kalan tekrar" | "ar ay ar" |
| HIIT | "yüksek yoğunluklu aralıklı antrenman" | "hiit" |
| BMI | "beden kitle indeksi" | "bi em ay" |
| DOMS | "gecikmeli kas ağrısı" | "doms" |
| zone 2 | "zon iki" | "bölge iki" |

- Format: `yazılı<TAB>okunuş<TAB>tür(word|phrase|acronym)<TAB>kaynak(evren|manual)`.
- Taslak EVREN ile üretilir (Adım 3.7, 30 Kas'tan önce), TTS-40'ta geçenler kulakla düzeltilir (Adım 6.2).
- yazgı `pronunciations` parametresi uzun anahtarları önce uygular → ifadeler kelimelerden önce eşleşir.

## Hız

Üretimde `speed: 1.2`. yazgı'da hız parametresi yok → `ffmpeg -filter:a atempo=1.2` (perdeyi korur).

## Birim testi örnekleri (`tts/tests/test_normalize.py`)

Her F kuralı için en az 3 örnek + "dokunulmaz" listesinden 5 örnek (regresyon: kurallarımız doğru okunanı
bozmamalı). Beklenen değer, kurallarımızdan sonraki ara metin (yazgı'ya girecek hâl) olarak yazılır.
