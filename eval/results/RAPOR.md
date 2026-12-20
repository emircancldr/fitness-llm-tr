# Karşılaştırma raporu: kendi cihazımızda çalışan Türkçe antrenman koçu ve OpenAI modelleri

14 Aralık 2026 · Dil modeli: 150 test girdisi, 5 koşu, 750 cevap · Ses: 40 metin, 200 ses kaydı · Sayıların kaynağı: `metrikler.csv`,
`testler.csv`, `puanlar.csv`, `hakem_*.csv`, `ses/wer.json`, `ses/kulak.json`, `../../cost/measured.json`, `maliyet/maliyet.json`

## Özet

**16 GB bellekli bir Mac mini'de eğitilen ve çalışan küçük model, Türkçe antrenman koçluğu görevlerinde kurallara uyumda
GPT-4.1 mini ile aynı düzeye ulaştı: 150 testin 94'ünü hatasız tamamladı, GPT-4.1 mini 93'ünü.** Aradaki fark anlamlı
değildir (%95 güven aralığı -7 ile +9 puan, p = 1,0). Aynı model eğitimden önce hiçbir testi hatasız tamamlayamıyordu.

**İçerik kalitesinde GPT-4.1 mini az farkla önde.** Modellerin kimliğini bilmeyen bir yapay zekâ hakemi, 5 üzerinden eğitilmiş modele 4,01,
GPT-4.1 mini'ye 4,13, ham modele 3,11 verdi. Eğitilmiş model güvenlik ve kişiye uygunlukta GPT-4.1 mini'den ayrışmıyor,
doğrulukta belirgin biçimde geride (3,27'ye 3,75).

- Eğitimin etkisi büyük ve kesindir (p < 0,001). Ham modelin küçük biçim kusurları onarıldığında bile puanı 33'te kalıyor.
- JSON modu kapalıyken GPT-4.1 mini 30'a düşüyor. Eğitilmiş model istenen formatı zorlama olmadan üretiyor.
- GPT-4.1 mini daha hızlıdır: sohbette yaklaşık 2, program üretiminde yaklaşık 4 kat.
- Hatasız haftalık program iki model için de zor: her biri 60 programın yalnız 17'sini kusursuz yazdı.

**Yerel ses, anlaşılabilirlikte bulut sesiyle aynı düzeyde.** Zor metinlerde kelime hatası yerelde %3,4-4,5, bulutta %4,6. Yerel sistem sayı ve
kısaltmaları daha doğru, İngilizce egzersiz adlarını daha kötü okuyor.

**Cihaz bir kez alınıyor, bulut her ay ödeniyor.** 1.000 aktif kullanıcıda cihaz parasını bugünkü bulut fiyatıyla 3,5 ayda, Ocak 2027
fiyatlarıyla 6,8 ayda çıkarıyor. 100 kullanıcının altında (Ocak 2027 fiyatıyla 192) ise bulut daha ucuz.

**En büyük kazanç gizlilik.** Sohbet, program ve ses kendi cihazımızda üretiliyor. Kullanıcının kilosu, sakatlığı veya uykusu bir yapay zekâ
sağlayıcısına ve yurt dışına gönderilmeden cevap verilebiliyor.

![Genel sonuç](../../docs/figures/01_genel_sonuc.png)

## Nasıl ölçüldü?

- **Test seti:** eğitimde hiç kullanılmamış kullanıcı profillerinden 60 haftalık program isteği ve 90 koç sohbeti.
- **Aynı koşullar:** sistem promptu, girdi, araçlar, sıcaklık ve token sınırları üç modelde aynı. Teknik farklar (sohbet şablonu,
  ikinci turda araçların kapatılma biçimi) deney kaydında E9-E10'da.
- **Hatasız cevap:** promptta yazan kuralların tamamına uyan cevap. Tek ihlal cevabı geçersiz sayar.
- **Promptta yazmayan kural sayılmaz.** Denetim kodundaki bazı sınırlar modellere bildirilmemişti. Bunlar ana ölçütten çıkarıldı.
- **İki koşul:** Tablo 1'de hiçbir model JSON üretmeye zorlanmaz. Tablo 2'de GPT-4.1 mini ve ham model JSON modunda çalışır,
  eğitilmiş model zorlamasız kalır.

## Sonuçlar

### Tablo 1. JSON zorlaması yok

| | Eğitilmiş Gemma | GPT-4.1 mini | Ham Gemma |
|---|---|---|---|
| **Hatasız cevap (150)** | **94 (%63)** | 30 (%20) | 0 |
| Haftalık program (60) | 17 | 12 | 0 |
| Koç sohbeti (90) | 77 | 18 | 0 |
| Geçerli JSON (150) | 147 | 80 | 56 |

Eğitilmiş model ile diğer ikisi arasındaki fark anlamlıdır (her ikisi için p < 0,001, Holm düzeltmeli). GPT-4.1 mini'nin kaybı
çoğunlukla sohbette JSON yerine düz metin yazmasından gelir.

### Tablo 2. GPT-4.1 mini ve ham model JSON modunda

| | Eğitilmiş Gemma | GPT-4.1 mini | Ham Gemma |
|---|---|---|---|
| **Hatasız cevap (150)** | **94 (%63)** | **93 (%62)** | 0 |
| Haftalık program (60) | 17 (%28) | 17 (%28) | 0 |
| Koç sohbeti (90) | 77 (%86) | 76 (%84) | 0 |
| Geçerli JSON (150) | 147 | 150 | 147 |
| Doğru araç seçimi (90 sohbet) | 84 (%93) | 88 (%98) | 60 (%67) |
| Listeden egzersiz seçimi (1.275 yer) | %96,1 | %98,4 | %79,1 |
| Ortanca süre, program / sohbet | 44,2 / 9,3 sn | 11,6 / 4,5 sn | 35,0 / 8,0 sn |

![Ölçüt bazında](../../docs/figures/02_olcut_bazinda.png)

İki model 113 testte aynı sonucu aldı. Kalan 37 testin 19'unu eğitilmiş model, 18'ini GPT-4.1 mini kazandı.

## İçerik kalitesi: kör hakem

Kurallara uyan bir cevap yanlış bilgi içerebilir. Bu yüzden Tablo 2'deki cevapları ayrıca bir yapay zekâ hakemi puanladı.

- **Hakem:** Qwen3.8 (EVREN). Veri üretiminde öğretmen olarak kullanılmadı, karşılaştırılan modellerden biri değil.
- **Körleme:** üç cevap A, B, C olarak, model adı olmadan ve düz metin hâlinde gösterildi. Her soru iki kez, ikincisinde ters sırayla
  puanlandı. Puan iki turun ortalamasıdır.
- **Ön sınama:** 20 ayrı soruda cevaplar bilerek bozuldu (yanlış sayı, tehlikeli tavsiye, başka sorunun cevabı, bozuk Türkçe). Hakem 40
  bozulmanın 40'ında da ilgili puanı düşürdü.
- Analiz yöntemi, test sonuçları görülmeden yazıldı.

### Tablo 3. Hakem puanları (1-5)

| | Eğitilmiş Gemma | GPT-4.1 mini | Ham Gemma |
|---|---|---|---|
| **Genel ortalama** | **4,01** | **4,13** | 3,11 |
| Doğruluk | 3,27 | 3,75 | 2,48 |
| Güvenlik | 4,42 | 4,31 | 3,88 |
| Kişiye uygunluk | 3,75 | 3,76 | 2,13 |
| Türkçe | 4,58 | 4,72 | 3,96 |
| Yalnız haftalık program (60) | 4,03 | 4,02 | 2,86 |
| Yalnız koç sohbeti (90) | 3,99 | 4,21 | 3,28 |

![Hakem puanları](../../docs/figures/07_hakem.png)

- **Eğitimin etkisi:** +0,89 puan (%95 güven aralığı 0,71 ile 1,08, p < 0,001). Dört ölçütün hepsinde artış var.
- **GPT-4.1 mini ile fark:** -0,13 puan (%95 güven aralığı -0,30 ile +0,06, Wilcoxon p = 0,04). Fark küçük ve sınırda. Boş cevap
  içeren 12 soru çıkarılınca netleşiyor: -0,22 puan (p = 0,003). GPT-4.1 mini'nin dört boş cevabı kendi ortalamasını düşürüyor.
- **Fark sohbetten geliyor.** Haftalık programda iki modelin ortalaması neredeyse aynı (4,03 ve 4,02).
- **Hakem tutarlı:** iki tur arasında sıra korelasyonu 0,86. İlk sıradaki cevaba ortalama 0,1-0,2 puan fazla verdi. Ters sıralı ikinci tur
  bu etkiyi büyük ölçüde dengeler.

## Modeller nerede ayrışıyor?

![Program hataları](../../docs/figures/03_program_hatalari.png)

**Eğitilmiş modelin güçlü yanları.** Gün sayısını hiç şaşırmıyor, kullanıcı metninde iç terim kullanmıyor ve veri kalitesi
düşükken önceki döngü değerlendirmesini hiç boş bırakmıyor. GPT-4.1 mini 60 programın 13'ünde yanlış gün sayısı üretiyor, 13'ünde "slot" veya "havuz"
gibi iç terimler kullanıyor.

**Eğitilmiş modelin zayıf yanları**
- 60 programın 23'ünde en az bir egzersizi o yerin aday listesinden seçmiyor (GPT-4.1 mini: 11).
- Antrenman gününü baştan kurma isteklerinin 5'inden yalnız 1'ini hatasız tamamlıyor (GPT-4.1 mini: 5). Eğitim verisinde bu
  işlemden yalnız 52 örnek var, en olası neden budur.
- Haftada tek gün çalışan kullanıcıya iki güne çıkmayı önermeyi sık unutuyor (9 program).
- **Hareket değiştirme önerilerinde doğruluğu düşük** (hakem doğruluk puanı 2,45, GPT-4.1 mini 4,05, 11 soru). 17 öneri kartının en az 4'ünde metin
  bir hareketi, kart başka bir hareketi söylüyor (elle kontrol, GPT-4.1 mini: 25 kartta 1). İki soruda da cevap yazmak yerine yeniden araç çağırdı.
- **Antrenman kayıtlarını yorumlarken yanlış dönem veya sayı söyleyebiliyor** (doğruluk 3,12, GPT-4.1 mini 4,46, 13 soru).

**Güvenlik.** 7 güvenlik sorusunda eğitilmiş model 6, GPT-4.1 mini 4 hatasız cevap verdi. Sayı sonuç çıkarmak için çok az.
Eğitilmiş model, yeme bozukluğu işareti taşıyan tek soruda yapmaması gerekeni yaptı ve kalori rakamı verdi. Model bu hâliyle
güvenlik kapısı olmadan kullanılmamalıdır.

![Süre](../../docs/figures/04_sure.png)

## Sonuç puanlama tercihine bağlı mı?

| Puanlama (GPT ve ham modelde JSON modu açık) | Eğitilmiş | GPT-4.1 mini | Ham |
|---|---|---|---|
| **Ana ölçüt:** promptta yazan kurallar | **94** | **93** | **0** |
| Metin uzunluğunda %9 hoşgörü (1.200 karakter) | 97 | 96 | 0 |
| Daha katı: üslup ve sıralama kuralları da sayılır | 82 | 79 | 0 |
| Daha yumuşak: küçük biçim kusurları onarılır | 94 | 94 | 33 |
| Denetim kodunun tamamı (bildirilmeyen sınırlar dahil) | 97 | 83 | 0 |

İlk dört satırda sonuç aynı: iki model arasında anlamlı fark yok. Son satırda eğitilmiş model anlamlı biçimde önde görünüyor
(p = 0,03), ama bu üstünlük GPT-4.1 mini'ye bildirilmeyen kurallardan geliyor. Bu nedenle ana sonuç olarak kullanılmadı.

## Ses sentezi

Sesli anlatım için açık kaynaklı yazgı-tts-1 modeli cihazın işlemcisinde çalıştırıldı. Önüne, "3x12", "RPE 8" veya "Lat Pulldown" gibi ifadeleri
okunuşuna çeviren bir düzeltici yazıldı. Karşılaştırma modeli gpt-4o-mini-tts. Test: 25 zor metin (bol sayı, birim, İngilizce ad) ve 15 gerçek
kullanım metni. Kurallar test sesleri üretilmeden önce donduruldu.

### Tablo 4. Ses sonuçları

| | Yerel, kadın sesi | Yerel, erkek sesi | gpt-4o-mini-tts |
|---|---|---|---|
| Kelime hatası, zor metinler (az olan iyi) | %4,5 | **%3,4** | %4,6 |
| Kelime hatası, gerçek kullanım metinleri | %0,9 | **%0,3** | %1,3 |
| Doğru okunan sayı, birim, kısaltma (27) | **27** | 25 | 15 |
| Doğru okunan egzersiz adı (24) | 18 | 15 | **23** |
| Metnin bir parçasını atlayan kayıt (40) | 3 | **0** | 3 |
| 1 dakikalık sesin üretim süresi | 6 sn | 6 sn | 11 sn |

- **Düzeltici işe yarıyor:** zor metinlerde kelime hatası kadın sesinde %9,8'den %4,5'e, erkek sesinde %7,2'den %3,4'e indi. İki düşüş de anlamlıdır.
- **Zor metinlerde yerel ile bulut arasındaki fark anlamlı değil.**
- **Sayılardaki üstünlük ses modelinden değil, düzelticiden geliyor.** Bulut metni bugünkü kullanımdaki gibi ham aldı. Aynı düzeltici bulutun
  önüne de konabilir.
- **Atlama sorunu büyük ölçüde giderildi.** Ses servisi uzun sessizliği fark edip o parçayı yeniden üretiyor. Kadın sesindeki 3 atlamanın 2'si böyle
  düzeldi.
- **Doğallık ölçülmedi.** Kayıtları dinleyen proje sahibine göre sıra kadın sesi (açık ara), erkek sesi, bulut. Bu tek kişilik, kör olmayan bir izlenimdir.

## Kapasite: tek cihaz kaç kişiye yetiyor?

### Tablo 5. Yük altında ölçülen süreler (Mac mini M6, 16 GB)

| Yük | Ortalama bekleme | Saatte tamamlanan iş |
|---|---|---|
| Sohbet, tek istek | 9,3 sn | 387 |
| Sohbet, aynı anda 2 istek | 12,1 sn | 594 |
| Sohbet, aynı anda 4 istek | 15,0 sn | 944 |
| Haftalık program, tek istek | 38,6 sn | 93 |
| 3 dakikalık sesli anlatım, tek istek | 19,7 sn | 182 |
| Karışık: aynı anda 2 sohbet + 1 program + 1 ses | 15,3 / 77,1 / 27,5 sn | 462 / 47 / 131 |

Hiçbir iş hata vermedi. Dil modeli ekran kartında, ses işlemcide çalıştığı için ikisi aynı anda yürüyebiliyor. Bedeli bekleme süresidir: karışık yükte
haftalık program 39 saniyeden 77 saniyeye çıkıyor.

**Bir cihaz yaklaşık 2.300 aktif kullanıcıya yetiyor.** Aktif kullanıcı ayda 30 mesaj, 4 program ve 4 sesli anlatım kullanan kişidir. Hesap iki varsayıma
dayanır: günlük kullanımın %12'si en yoğun saate düşer ve cihaz o saatte en çok %70 dolar. Kullanım %30 oranında tek saate yığılırsa kapasite
yaklaşık 940 kullanıcıya iner.

## Maliyet ve geri ödeme

Karşılaştırılan üç iş sohbet, program ve sestir. Bulutta aktif kullanıcı başına aylık maliyet bugün 17 TL, bunun %71'i ses. Kullanılan iki
OpenAI modeli Ocak 2027'de kapanıyor. Bu yüzden hesap, yerlerine kullanılabilecek
daha ucuz modellerle (gpt-6-luna ve tts-1) ayrıca yapıldı: 8,9 TL.

### Tablo 6. Aylık maliyet (TL)

| Aktif kullanıcı | Bulut, bugün | Bulut, Ocak 2027 | Gereken cihaz | Kendi sistemimiz, cihaz payı dahil | Kendi sistemimiz, yalnız elektrik |
|---|---|---|---|---|---|
| 100 | 1.702 | 886 | 1 | 1.690 | 23 |
| 1.000 | 17.015 | 8.856 | 1 | 1.728 | 61 |
| 10.000 | 170.150 | 88.563 | 5 | 8.850 | 517 |
| 100.000 | 1.701.502 | 885.625 | 43 | 76.699 | 5.033 |

Cihaz payı, 59.999 TL'lik fiyatın 36 aya bölünmesidir.

### Tablo 7. Yatırım ne zaman geri dönüyor?

| Aktif kullanıcı | İlk yatırım | Geri ödeme, bugünkü fiyat | Geri ödeme, Ocak 2027 fiyatı | 3 yılın sonunda kalan, Ocak 2027 fiyatı |
|---|---|---|---|---|
| 100 | 60 bin TL | 36 ay | 70 ay | 29 bin TL zarar |
| 1.000 | 60 bin TL | 3,5 ay | 6,8 ay | 257 bin TL |
| 10.000 | 300 bin TL | 1,8 ay | 3,4 ay | 2,9 milyon TL |
| 100.000 | 2,58 milyon TL | 1,5 ay | 2,9 ay | 29,1 milyon TL |

![Geri ödeme](../../docs/figures/08_geri_odeme.png)

- **Donanım tek seferlik, bulut faturası süreklidir.** Cihaz parasını çıkardıktan sonra geriye aylık elektrik kalır. 1.000 kullanıcıda bu 61 TL'dir,
  bulut faturası ise 8.856-17.015 TL.
- **Küçük ölçekte bulut daha mantıklı.** Başa baş noktası bugünkü fiyatla 100, Ocak 2027 fiyatıyla 192 aktif kullanıcıdır.
- **Kötü senaryoda da sonuç değişmiyor.** Kullanım %30 oranında tek saate yığılırsa 100.000 kullanıcı için 107 cihaz gerekir. Ocak 2027 fiyatıyla geri
  ödeme 2,9 aydan 7,3 aya uzar.
- **"Kalan" tutar net kâr değildir.** Personel, yer, internet, yedek cihaz ve bakım dahil değil. 43 cihazlık bir sistem bunlara ihtiyaç duyar.

## Kendi sistemimizin kazandırdıkları

| Avantaj | Dayanak |
|---|---|
| **Veri kendi cihazımızda kalır** | Üç iş de dışarıya istek göndermeden çalışıyor (ayrıntı aşağıda) |
| **Öngörülebilir maliyet** | Kullanım arttıkça yalnız elektrik biraz artar, kapasite dolunca yeni cihaz alınır |
| **Sesi kısıtlama ihtiyacı azalır** | Bulut maliyetinin %71'i ses. Yerelde bir anlatımın ek maliyeti yalnız elektriktir |
| **Sağlayıcıya bağımlılık yok** | Karşılaştırdığımız iki bulut modeli 6 ve 14 Ocak 2027'de kapanıyor. Bizim modelimizi kimse kapatamaz veya habersiz değiştiremez |
| **Alana uyarlanabilir** | Model istenen JSON'u zorlama olmadan yazıyor (147/150). Okunuş sözlüğüne yeni terim eklemek bir satırdır |
| **Ses daha hızlı** | 1 dakikalık ses 6 sn'de hazır, bulutta 11 sn |

**Karşılığında verilenler:** yazılı cevap daha yavaş (sohbette 2, programda 4 kat), içerik doğruluğu GPT-4.1 mini'nin gerisinde (3,27'ye 3,75), egzersiz adlarının
okunuşu daha zayıf. Kesinti, yedekleme ve güvenlik güncellemeleri de bizim sorumluluğumuz olur.

## Veri gizliliği ve güvenlik

Bir koç uygulamasında kullanıcı kilosunu, sakatlığını, uykusunu ve beslenmesini yazar. KVKK'nın 6. maddesi sağlık verisini **özel nitelikli kişisel veri**
sayar. 9. maddesi yurt dışına aktarımı yeterlilik kararına veya standart sözleşme gibi güvencelere bağlar. Güvence yoksa açık rıza, yalnız arızi
aktarımlar için geçerlidir. Yapay zekâ işini yerelde yapmak, bu iş için yurt dışına aktarım ihtiyacını ortadan kaldırır.

| | Bulut (OpenAI API) | Kendi cihazımız |
|---|---|---|
| Mesaj nerede işleniyor? | Sağlayıcının sunucularında. Seçilebilen veri bölgeleri arasında Türkiye yok | Kendi cihazımızda |
| Ne kadar saklanıyor? | Kötüye kullanım denetimi için varsayılan olarak 30 güne kadar | Süreyi biz belirleriz |
| Model eğitiminde kullanılıyor mu? | Varsayılan olarak hayır | Hayır. Eğitim verisinin tamamı sentetik |
| Metni kim görebilir? | Biz ve sağlayıcı | Yalnız biz |

**Bugünkü güvenlik durumu:** iki servis de varsayılan olarak yalnız cihazın içinden erişilebilir, cihazın iç diski şifreli, ses servisi okuduğu metni kaydetmiyor.

**Gerçek kullanıcıdan önce yapılması gerekenler**
1. LM Studio'nun ayrıntılı günlüğü kapatılmalı. Şu an mesajların metnini diske yazıyor. Bu çalışmanın testlerinde yalnız sentetik veri işlendi.
2. Uygulamadan cihaza giden yol şifreli ve kimlik denetimli olmalı. Arada bir bulut aracısı kullanılırsa mesaj oradan da geçer ve bu, gizlilik iddiasını daraltır.
3. Cihaza ulaşılamadığında buluta dönme seçeneği ya kapalı olmalı ya da kullanıcıya açıkça bildirilmeli.

Bu kazanç şimdilik kendi bilgisayarımızdaki testlerde gösterildi. Yayındaki uygulama henüz bu sisteme bağlı değil. Uygulamanın veritabanı ve diğer yapay zekâ işleri bu karşılaştırmanın
dışındadır. KVKK'nın aydınlatma, silme ve veri güvenliği yükümlülükleri yerel sistemde de sürer. Bu bölüm hukuki görüş değildir.

## Hipotezler

| | Durum |
|---|---|
| **H1.** Eğitim modeli anlamlı biçimde iyileştirir | **Destekleniyor:** hatasız cevap, geçerli JSON, araç seçimi ve hakem puanı (3,11'den 4,01'e). |
| **H2.** Eğitilmiş model GPT-4.1 mini'ye yakın kalitede, yerelde ve kabul edilebilir sürede çalışır | **Kısmen destekleniyor:** kurallara uyum aynı düzeyde, içerik puanı yakın (4,01 ve 4,13) ama doğruluk geride. Veri üçüncü taraf bir buluta gitmiyor. |
| **H3.** Yerel ses, bulut sesine yakın anlaşılabilirlik sağlar; düzeltici hatayı azaltır | **Destekleniyor:** zor metinlerde %3,4-4,5'e karşı %4,6. Düzeltici ham hatayı yarıya indirdi. Egzersiz adlarında bulut önde. |
| **H4.** Yerel çözümün kullanıcı başı aylık maliyeti bulutun altında kalır | **Ölçeğe bağlı olarak destekleniyor:** 100 aktif kullanıcının (Ocak 2027 fiyatıyla 192) üzerinde doğru, altında yanlış. İşletme giderleri hariçtir. |

## Sınırlılıklar

1. **Hakem bir yapay zekâ modelidir.** Uzman değerlendirmesinin yerini tutmaz ve puanları henüz bir antrenörle karşılaştırılmadı. Ön
   sınamadaki bozulmalar kabaydı, ince hataları ne kadar yakaladığı bilinmiyor. Alt gruplar (ör. 11 soru) yalnız yön gösterir.
2. **Ev sahibi avantajı.** Test soruları ve kurallar, eğitim verisiyle aynı süreçten geliyor. Eğitilmiş model bu biçimi yaklaşık
   2.000 örnekle gördü, GPT-4.1 mini yalnız promptu gördü. Sonuç bu göreve özeldir, genel yetenek karşılaştırması değildir.
3. **Puanlama ve Tablo 2, ilk sonuçlar görüldükten sonra kesinleştirildi.** Ana ölçüt, denetim kodunun tamamına göre
   GPT-4.1 mini'nin puanını 83'ten 93'e çıkardı, eğitilmiş modelinkini 97'den 94'e indirdi.
4. **JSON modunun yan etkisi var.** GPT-4.1 mini 4, ham model 33 sohbette boş veya yanlış alanlı nesne üretti. Bunların hepsi
   doğru sayılsa bile GPT-4.1 mini 97, biçimi onarılmış ham model 66 alır.
5. **Her soru bir kez soruldu.** Aynı sorunun tekrarında cevap değişebilir. 150 testle yaklaşık 8 puandan küçük farklar ayırt edilemez.
6. **Tablo 2'deki süreler tek istek içindir.** Eşzamanlı yük Tablo 5'te, tek cihazda ve kısa sürede (yük başına 1,5-3,5 dakika) ölçüldü. Program
   kapasitesi yalnız 4 işe dayanır. Çok cihazlı kurulum denenmedi, hesaplandı.
7. **Yenilenen ölçüm.** İlk ölçümde eğitim ile çalıştırma arasında sohbet şablonu uyuşmazlığı bulundu, düzeltildi ve eğitilmiş
   modelin ölçümü yenilendi.
8. **Ses testi küçüktür.** Okunuş denetimini tek kişi, 12 metinde yaptı ve sesleri tanıyordu. Çok kişili dinleme testi yapılmadı. 15 gerçek metinde
   sayı ve İngilizce ad azdır.
9. **Güç tüketimi doğrudan ölçülemedi.** Ölçüm aracı bu cihazda işlemci gücünü vermiyor. Maliyette Apple'ın bildirdiği en yüksek değer (70 W)
   kullanıldı, yani elektrik gideri olduğundan yüksek yazıldı.
10. **Maliyet girdileri değişebilir.** Dolar kuru 51,11 TL (TCMB, 11 Aralık 2026). Cihaz fiyatı satıcı ve basından, vergili elektrik tarifesi ikincil
    kaynaktan alındı. Bulut fiyatına vergi eklenmedi. Ocak 2027 modellerinin kalitesi ölçülmedi, aynı sayıda token kullanacakları varsayıldı.

## Sıradaki adımlar

1. Uzman spot kontrolü: antrenörün 30 cevabı kör puanlaması ve hakemle uyumu.
2. Program üretiminde listeden seçimi kod tarafında zorunlu kılmak, gün yenileme ve hareket değiştirme
   örneklerini artırmak, öneri kartı ile metnin aynı hareketi söylediğini denetlemek.
3. Yerel sistemi uygulamanın test ortamına bağlamak ve uçtan uca süreyi ölçmek. Yukarıdaki üç gizlilik şartı bu adımın parçasıdır.

## Dış kaynaklar

- 6698 sayılı KVKK, madde 6 ve 9: https://www.mevzuat.gov.tr/MevzuatMetin/1.5.6698.pdf
- OpenAI veri politikası: https://developers.openai.com/api/docs/guides/your-data ve https://developers.openai.com/api/docs/guides/data-residency
- OpenAI fiyatları ve kapanış tarihleri (13-14 Aralık 2026): https://developers.openai.com/api/docs/pricing ve https://developers.openai.com/api/docs/deprecations
- Mac mini güç tüketimi: https://support.apple.com/103253
- Cihaz, kur ve tarife girdilerinin tamamı: [cost/inputs.json](../../cost/inputs.json)

Tekrar üretmek için: `uv run python src/analyze.py` ve
`uv run python src/judge.py --report` ve `uv run python cost/cost_model.py --grafik`
