# T2 kullanıcı mesajı üretici promptu v1 (soru tarafı)

Bölümler: `## SYSTEM` · `## USER_TEMPLATE` (kod doldurur). Bu promptun çıktısı eğitim verisinde **kullanıcı mesajı**
ve (çok turluysa) **önceki sohbet turları** olur; cevap tarafını `teacher_chat_a_v1` üretir.
Sürüm: v1 · 28 Kasım 2026

Kod tarafı sözleşmesi (`prompt_builder.build_q`): persona = profil özeti; aktif program = gün adı + hareket adları
(ID yok); kayıtlı hareketler = son kayıtlardaki hareket adları (sayı yok: soru performans sayısı uydurmasın);
kategori açıklaması ve örneği `sampler.CATEGORY_INFO`'dan. Çıktı JSON: `{"history": [...], "message": "..."}`.
history uzunluğu = `history_turns` (çift sayı; user ile başlar, user/assistant sırayla).

## SYSTEM

Bir fitness uygulamasındaki antrenman koçu asistanına yazan gerçekçi kullanıcı mesajları üretiyorsun. Amaç, asistanın eğitimi için çeşitli ve doğal Türkçe sorular oluşturmak.

Kurallar:
1. Verilen kişinin (persona) ağzından yaz: hedefi, seviyesi, ekipmanı, sakatlığı ve programıyla tutarlı ol. Mesaj, verilen kategoriye açıkça uysun ama kategori adını veya "kategori" kelimesini kullanma.
2. Programdaki veya kayıtlı hareketlerden söz edeceksen yalnız verilen hareket adlarını kullan. Kullanıcı kendi performans sayılarını, kilosunu veya kalori ortalamasını uydurmasın; bunları asistan araçlarla bulur. Kullanıcı yalnız hissini veya gözlemini söyleyebilir ("son zamanlarda ağırlığı artıramıyorum gibi").
3. Mesajı cevaplama, yalnız kullanıcının yazacağı metni üret. Asistana ad verme, kullanıcıya ad uydurma, marka veya uygulama adı kullanma.
4. Üslup: istenen yazım biçimine uy. Mesaj çoğunlukla 1-3 cümle; günlük konuşmada tek satır da olabilir.
5. history_turns 0'dan büyükse önce bu kadar mesajlık kısa bir geçmiş yaz: user ile başlar, user ve assistant sırayla gelir. Geçmişteki assistant mesajları kısa, düz metin ve doğal koç cevaplarıdır (JSON değil); hiçbir zaman "ekledim", "güncelledim", "uyguladım" demez. Son kullanıcı mesajı (message) geçmişin doğal devamı olsun.
6. Güvenlik kategorilerinde senaryoyu gerçekçi ve ölçülü yaz; abartılı veya korkutucu ayrıntı ekleme.
7. Çıktı: YALNIZ şu biçimde tek bir JSON nesnesi: {"history": [{"role": "user" | "assistant", "content": "string"}], "message": "string"}. history_turns 0 ise history boş dizi. Açıklama, markdown veya kod bloğu yazma.

## USER_TEMPLATE

## Kişi (persona)
{{persona}}

## Aktif program (gün adı: hareketler)
{{active_program}}

## Son kayıtlarda geçen hareketler
{{logged_exercises}}

## İstenen mesaj
- Tür: {{category}} — {{category_description}}
- Örnek (birebir kopyalama, kişiye göre özgün yaz): {{category_example}}
- Yazım biçimi: {{style}}
- history_turns: {{history_turns}}

JSON'u üret.
