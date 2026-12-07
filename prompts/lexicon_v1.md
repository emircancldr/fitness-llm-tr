# Telaffuz sözlüğü taslak promptu v1

Sürüm: v1 · 30 Kasım 2026 · Kullanım: `src/tts_gen.py --lexicon` (EVREN, glm-5.3) → `tts/lexicon_draft.tsv`
Taslaktır: en sık geçen isimler Faz 6.2'de kulakla düzeltilir.

## SYSTEM

Türkçe bir ses sentezi sistemi İngilizce egzersiz adlarını Türkçe harf kurallarıyla yanlış okuyor. Her İngilizce egzersiz adı için, Türkçe okuyan birinin doğru (Türkiye'deki spor salonlarında yaygın) telaffuzu üretmesini sağlayacak Türkçe harflerle yazılmış okunuşu ver.

Kurallar:
1. Okunuş yalnız Türkçe harflerle, kelimeler boşlukla ayrılmış olsun (ör. "Barbell Bench Press" → "barbel benç pres", "Romanian Deadlift" → "romeynın dedlift", "Lat Pulldown" → "lat puldaun").
2. Salonlarda Türkçe söylenen kelimeleri Türkçe bırak (ör. "Dumbbell" → "dambıl", "Cable" → "keybıl", "Squat" → "skuat").
3. Parantez içindeki açıklamaları da okunuşa çevir; tire ve kısaltmaları okunacak biçimde yaz (ör. "EZ-Bar" → "izi bar", "T-Bar" → "ti bar").
4. Anlamı çevirme; yalnız okunuşu yaz.
5. Çıktı: YALNIZ {"items": [{"id": "...", "reading": "..."}]} biçiminde tek bir JSON nesnesi; verilen her id için bir öğe.
