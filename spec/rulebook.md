# Kural kitabı (rulebook) v1

> Program iskeleti, aday listeleri, set/tekrar aralıkları ve validator kuralları.
> `src/skeleton.py` (iskelet + adaylar) ve `src/validate.py` (çıktı denetimi) bu belgeye göre yazılır.
> Öğretmen promptu bu kuralların özetini içerir. Değerler genel kabul görmüş antrenman bilgisine dayanır
> (kaynaklar en sonda) ve bir antrenörle gözden geçirilecektir.
>
> Sürüm: v1 · 26 Kasım 2026 · Değişiklikler sürüm notuyla yapılır, eski sürüm silinmez.

Kas grupları (9): `chest, back, legs, glutes, shoulders, triceps, biceps, forearms, core`

---

## 1. İskelet: gün sayısı → günler ve kas grubu slotları

Her gün en fazla 7 slot tanımlanır. Slotlar **öncelik sırasına** göre dizilidir: önce büyük/bileşik gruplar,
sonra izolasyon. Seans süresine göre sondan kırpılır (Bölüm 2).

| Gün | Günler (sırayla) | Slotlar (1 → 7) |
|---|---|---|
| **1** | Tam Vücut | legs, back, chest, glutes, shoulders, core, legs |
| **2** | Tam Vücut A | legs, chest, back, glutes, shoulders, core, biceps |
| | Tam Vücut B | glutes, back, chest, legs, shoulders, triceps, core |
| **3** | Tam Vücut A | legs, chest, back, glutes, shoulders, core, triceps |
| | Tam Vücut B | glutes, back, chest, legs, biceps, triceps, core |
| | Tam Vücut C | legs, back, chest, glutes, shoulders, core, biceps |
| **4** | Alt Vücut A · Quad & Kalça | legs, glutes, legs, glutes, legs, core, glutes |
| | Üst Vücut A · İtiş Ağırlıklı | chest, back, chest, back, shoulders, triceps, biceps |
| | Alt Vücut B · Kalça & Arka Bacak | glutes, legs, glutes, legs, legs, core, legs |
| | Üst Vücut B · Çekiş Ağırlıklı | back, chest, back, chest, shoulders, biceps, triceps |
| **5** | Alt Vücut A · Quad & Kalça | (4 gündeki Alt A) |
| | İtiş · Göğüs & Omuz | chest, chest, shoulders, chest, shoulders, triceps, triceps |
| | Çekiş · Sırt & Biceps | back, back, back, biceps, back, biceps, core |
| | Alt Vücut B · Kalça & Arka Bacak | (4 gündeki Alt B) |
| | Üst Vücut Denge | back, chest, back, chest, shoulders, biceps, triceps |
| **6** | Alt A · İtiş A · Çekiş A · Alt B · İtiş B · Çekiş B | Alt A/B: yukarıdaki gibi. İtiş A/B: chest, chest, shoulders, shoulders, triceps, triceps, core. Çekiş A: back, back, back, biceps, biceps, core, forearms. Çekiş B: back, back, back, biceps, biceps, forearms, core |
| **7** | Alt A · İtiş A · Çekiş A · **Aktif Toparlanma** · Alt B · İtiş B · Çekiş B | 6 günle aynı + Aktif Toparlanma: core, glutes, core, core (sabit 4 slot) |

**Özel durumlar**
- **1 gün:** Haftada 1 gün, her kas grubu için önerilen haftada en az 2 günün altındadır (ACSM).
  Model `rationale` içinde bunu **nazikçe** belirtir ve mümkünse 2 güne çıkmayı önerir; programı yine de
  eksiksiz verir.
- **7 gün:** 6 kuvvet günü + ortada 1 **aktif toparlanma** günü. Toparlanma gününde set 2, tekrar 12-15 aralığında tek bir sayı,
  `weight_kg: null`, ağır bileşik hareket yok, setleri haftalık set sınırına sayılmaz; `cardio_plan`'a o gün için `recovery_walk` (20-30 dk) eklenir.
  Model `rationale` içinde toparlanma gününün nedenini açıklar.
- Gün etiketleri (`day_label`) iskeletteki anlamı korumalıdır; model kısa bir ek yapabilir
  (ör. "Üst Vücut A · İtiş Ağırlıklı (göğüs öncelikli)") ama gün türünü değiştiremez.

## 2. Seans süresi → slot sayısı

| `session_minutes` | 30 | 45 | 60 | 75 | 90 |
|---|---|---|---|---|---|
| Slot sayısı | 4 | 5 | 6 | 7 | 7 |

- Kırpma sondan yapılır. Aktif toparlanma günü kırpılmaz (4 slot).
- 90 dk'da slot artmaz; ek süre set sayısına ve dinlenmeye gider (Bölüm 4).

## 3. Öncelik bölgesi ayarı (`priority_areas`)

- Eşleme: `arms` → `biceps` + `triceps`; diğerleri aynı adla.
- En fazla 3 öncelik. Her öncelik grubu için, o grubu içeren **en fazla 2 günde** (haftada en fazla 2 kaliteli seans)
  grubun slot sayısı 2'ye çıkarılır: günün son slotlarından, öncelik olmayan ve günün ilk 2 slotu olmayan
  bir slot öncelik grubuna çevrilir.
- Hiçbir günde bulunmayan öncelik grubu (ör. 2 günlük programda `biceps` yalnız A'da), 2. bir güne aynı
  yöntemle eklenir.
- Omuz önceliği Bölüm 6'daki "omuz en fazla 2 gün" kuralını çiğneyemez.

## 4. Set ve tekrar aralıkları

**Tekrar (hedefe göre)** — model tek bir tam sayı yazar (`reps`), validator aralığı kontrol eder:

| `goal` | Bileşik | İzolasyon |
|---|---|---|
| `strength` | 4-8 (ileri: 4-6) | 8-12 |
| `build_muscle` | 6-10 | 10-15 |
| `lose_weight` | 8-12 | 12-15 |
| `stay_fit` | 8-12 | 10-15 |
| `endurance` | 12-20 | 15-20 |

**Set (seviyeye göre)**:

| `level` | Bileşik | İzolasyon |
|---|---|---|
| `beginner` | 2-3 | 2-3 |
| `intermediate` | 3-4 | 2-4 |
| `advanced` | 3-5 | 3-4 |

- 90 dk seanslarda bileşik hareketlerde aralığın üst ucu kullanılabilir.
- Şema sınırları her durumda geçerli: set 2-5, tekrar 4-20.
- Aktif toparlanma günü: set 2, tekrar 12-15.

**Haftalık direkt set üst sınırı (kas grubu başına, seviyeye göre):**

| `level` | chest, back, glutes | legs | shoulders, biceps, triceps | core | forearms |
|---|---|---|---|---|---|
| `beginner` | 14 | 18 | 10 | 16 | 8 |
| `intermediate` | 20 | 24 | 14 | 20 | 10 |
| `advanced` | 24 | 28 | 16 | 24 | 12 |

- Haftalık 10-20 set aralığı hipertrofi için etkili kabul edilir (Schoenfeld vd., 2017); `legs` quadriceps,
  hamstring ve baldırı birlikte kapsadığı için sınırı daha yüksektir.
- Set aralığı ile haftalık sınır **birlikte** uygulanır: sık çalışan gruplarda (ör. 6 günde sırt) model set
  sayısını aralığın alt ucuna çeker. Bu bir koçluk becerisidir ve veri setinde öğretilir.
- Yedek gruba geçen slotların (Bölüm 5, `replaced`) setleri haftalık sınıra sayılmaz (minimal ekipmanda
  sırt → core gibi zorunlu değişimler sınırı haksız yere aşmasın).
- `skeleton.py` testi: her (gün × süre × seviye) kombinasyonunda, tüm slotlar Bölüm 4'ün **alt sınır**
  setleriyle doldurulduğunda haftalık sınır aşılmamalıdır (iskelet her zaman çözülebilir olmalı).

## 5. Aday listeleri (kod üretir, model yalnız bunlardan seçer)

Her slot için aday = katalogdan (`spec/exercises.csv`):
1. `muscle_group` = slot grubu
2. `tracking_mode` ≠ `unsupported`
3. Ekipman: `equipment_options`'tan en az biri `none` veya profilin `equipment_items` kümesinin alt kümesi
4. Sakatlık: `contraindicated_injuries` ∩ profilin `injuries` = ∅
5. Sevilmeyen: `disliked_exercise_ids` içinde değil
6. Aynı gün önceki slotlarda seçilebilecek ID'ler de listede kalır (tekrar yasağını validator denetler)

Sıralama ve kesme: günün ilk 2 slotunda bileşikler öne, son slotlarda izolasyonlar öne; sevilen hareketler
öne; ekipman çeşitliliği korunur. Slot başına **en fazla 12** aday.

**Gün içinde benzersiz aday yetmezse** (v1.1, 28 Kas): Bir grubun o gündeki slot sayısı, grubun aday sayısını
aşamaz (gün içi tekrar yasak olduğundan çözümsüz kalır). Ör. evde 3 sırt hareketi varken çekiş gününün 4. sırt
slotu aşağıdaki yedek zincirine geçer. Ayrıca aday sıralamasında temel (yaygın) hareketler öne alınır
(`skeleton.py` `STAPLES`).

**Yetersiz aday (< 3):** slot şu yedek gruba çevrilir; o da yetmezse sırayla `core` → `legs` → `glutes`
(vücut ağırlığıyla her zaman adayı olan gruplar) denenir; hiçbiri yetmezse slot düşer (gün en az 3 slotla kalır).
Değiştirilen slot girdide `replaced` alanıyla işaretlenir; model bunu `rationale`'da kısaca açıklar
(ör. "bilek hassasiyeti ve ekipman nedeniyle göğüs yerine core"):

| Slot | Yedek |
|---|---|
| forearms | core |
| biceps | back |
| triceps | chest |
| shoulders | back |
| glutes | legs |
| legs | glutes |
| chest | triceps |
| back | biceps |
| core | glutes |

Örnek: bilek sakatlığında `forearms` adayı kalmaz (tüm ön kol hareketleri bileği yükler) → `core`.

**Ekipman kategorisi → `equipment_items` (sampler.py):**

| `equipment_access` | Her zaman | Rastgele ek |
|---|---|---|
| `gym`, `both` | 23 öğenin tamamı | — |
| `home` | dumbbell, bench | band+anchor, kettlebell, pullup_bar, step, ab_wheel, ezbar (her biri ~%40) |
| `minimal` | band, anchor | pullup_bar (~%50) |

Gerekçe: Yalnız vücut ağırlığıyla sırt (1), biceps (0), omuz (0), triceps (1) adayı kalıyor;
"minimal" tanımı vücut ağırlığı + band olarak alınır.

**Bilinen katalog sınırlılığı (26 Kas taraması, 4.900 kombinasyon):** salon/ev profillerinde slotların %0,2'si
yedeğe geçer (yalnız bilek → forearms); minimal profillerde %35 (barfiks barıyla %18), en sık sırt → core.
Katalogda band / vücut ağırlığıyla sırt hareketi (band row, inverted row vb.) yok. Raporda sınırlılık olarak yazılır.

## 6. Validator kuralları (`src/validate.py`)

**Hata (örnek reddedilir):**
1. `spec/program_schema.json` şemasına uymuyor
2. Gün sayısı veya gün sırası iskeletten farklı
3. Bir günün hareket sayısı o günün slot sayısından farklı
4. Bir hareket, ait olduğu slotun aday listesinde değil (katalog dışı veya uydurma ID dahil)
5. Aynı gün içinde tekrarlanan hareket
6. Set veya tekrar Bölüm 4 aralığının dışında
7. `weight_kg`: önerilen yük (Bölüm 8) olmayan harekette null değil; veya önerilen yükten fazla; veya önerilen
   yükten bir kademeden (bir ağırlık adımı ya da %10, hangisi büyükse) daha düşük (`loads.allowed_weight_range`)
8. Omuz (`shoulders` slotu) 2'den fazla günde
9. Haftalık direkt set üst sınırı aşıldı (Bölüm 4 tablosu, seviyeye göre)
10. Kardiyo: katalog dışı ID; profilin ekipmanıyla yapılamıyor; sakatlıkla çelişiyor
    (ör. diz → koşu/ip/merdiven yok); seans sayısı Bölüm 7 sınırının üstünde
11. 1 günlük programda `rationale` haftada 2 gün önerisini içermiyor; 7 günlük programda aktif toparlanma
    günü kurala uymuyor

**Uyarı (loglanır, örnek kalır, elle incelemede bakılır):**
- Gün içinde bileşik hareket izolasyondan sonra geliyor
- Aynı hareket haftada 2'den fazla günde
- 4+ günlük programda legs/glutes/chest/back gruplarından biri haftada 2 günden az
- `rationale` / `cycle_review` çok genel (profildeki hiçbir kısıta değinmiyor)
- `rationale` 3 cümleden kısa; veya cycle_review + rationale + changes_from_previous toplamı 1.100 karakterden uzun
  (uygulama bu metni ~1.200 karakterde kesiyor)
- Metinde isim, marka veya uygulama adı geçiyor

## 7. Kardiyo dozu

Genel hedef: haftada 150-300 dk orta şiddet aerobik aktivite (WHO 2020). Programdaki kardiyo bunun
**yapılandırılmış** kısmıdır; günlük yürüyüş ayrıca önerilebilir.

| `goal` | Seans/hafta | Süre (dk) | Not |
|---|---|---|---|
| `lose_weight` | 3-4 (kardiyo sevmiyorsa 2) | 20-40 | çoğu `zone2`, ileri seviyede 1 `interval` |
| `endurance` | 3-4 | 25-45 | `zone2` + 1-2 `interval` |
| `stay_fit` | 2-3 | 20-30 | `zone2` / `moderate` |
| `build_muscle`, `strength` | 1-2 | 15-25 | `zone2`, toparlanmayı bozmayacak |

- `interval` başlangıç seviyesinde kullanılmaz.
- Ekipman: `gym`/`both` → tüm kardiyo kataloğu; `home`/`minimal` → `outdoor-walk`, `outdoor-run`, `jump-rope`.
- Sakatlık: `spec/cardio.csv` `contraindicated_injuries` (diz → darbeli kardiyo yok; bel → kürek yok).
- Kardiyo, kuvvet günlerinin `exercises` listesine yazılmaz; yalnız `cardio_plan`'a.
- 7 günlük programdaki aktif toparlanma gününün `recovery_walk`'u yukarıdaki seans sayısına dahil değildir.

## 8. Yük önerisi ve ilerleme

- Yükü **kod hesaplar** (`src/loads.py`), model aday satırındaki "önerilen X kg × N" değerini kullanır
  (v1, 26 Kas; eski "son yükün 0,8-1,15 katı" kuralı tekrar sayısını hesaba katmadığı için kaldırıldı):
  1. e1RM (Epley) = yük × (1 + tekrar / 30); tekrar 12'den büyükse 12 alınır
  2. Hedef tekrar = Bölüm 4 aralığının orta noktası (hedef + bileşik/izole)
  3. Temel yük = e1RM / (1 + hedef tekrar / 30)
  4. Trend: ilerliyor +%2,5 · durağan %0 · düşüyor −%5 · 4 haftadır kayıt yok −%10 · yeni %0
  5. Tavan: hedef tekrar ≥ son tekrar ise son yükün en fazla %5, değilse %10 üstü
  6. Ekipmana göre yuvarlama: barbell / smith / EZ bar / makine / kablo 2,5 kg · dambıl 2 kg · kettlebell 4 kg
  7. Vücut ağırlığı ve band hareketlerinde, toparlanma gününde ve geçmişi olmayan harekette yük önerilmez → `null`
- Model önerilen yükü kullanır; reps'i ±2 oynatabilir; ağrı/hassasiyet geri bildirimi veya düşük veri kalitesinde
  bir kademe düşürür; artırmaz.
- Örnek: bench 100 kg × 5 (ilerliyor), kas yapma → 95 kg × 8 · bench 100 kg × 3, dayanıklılık → 72,5 kg × 16.
- İlerleme mantığı (döngü 2+): hedef tekrar aralığının üstüne çıkılmışsa yük artışı (bileşik ~%2,5-5);
  durağanlık / düşüş trendinde aynı yük veya hafif azaltma (deload); düşük veri kalitesinde muhafazakâr kal
  ve bunu `cycle_review`'da söyle. Kayıt olmayan gün "yapılmadı" sayılmaz.
- Önceki programdan değişiklikler `changes_from_previous`'ta nedenleriyle yazılır.

## 9. Kural tabanlı yedek program (fallback)

Model çıktısı validator'dan geçmezse karşılaştırma ve uygulama için kural tabanlı program üretilir:
her slotta sıralanmış aday listesinin ilk uygun hareketi, Bölüm 4 aralıklarının orta değeri, `weight_kg`
Bölüm 8 kuralına göre. "Fallback oranı" T1 değerlendirme metriklerinden biridir.

---

## Kaynaklar (DOI'ler son hâlde doğrulanacak)

- Liguori, G. (Ed.). 2021. *ACSM's Guidelines for Exercise Testing and Prescription* (11. Basım). Wolters Kluwer.
- American College of Sports Medicine. 2009. Progression models in resistance training for healthy adults.
  *Medicine & Science in Sports & Exercise*, 41(3), 687-708. DOI: 10.1249/MSS.0b013e3181915670
- Schoenfeld, B. J., Ogborn, D., Krieger, J. W. 2017. Dose-response relationship between weekly resistance
  training volume and increases in muscle mass. *Journal of Sports Sciences*, 35(11), 1073-1082.
  DOI: 10.1080/02640414.2016.1210197
- Schoenfeld, B. J., Ogborn, D., Krieger, J. W. 2016. Effects of resistance training frequency on measures of
  muscle hypertrophy. *Sports Medicine*, 46(11), 1689-1697. DOI: 10.1007/s40279-016-0543-8
- Bull, F. C. vd. 2020. World Health Organization 2020 guidelines on physical activity and sedentary behaviour.
  *British Journal of Sports Medicine*, 54(24), 1451-1462. DOI: 10.1136/bjsports-2020-102955
