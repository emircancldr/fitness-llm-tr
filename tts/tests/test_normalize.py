"""F1-F14 kuralları + dokunulmaması gerekenler + sözlük. Beklenen değer, yazgı'nın seslendireceği son metindir (iki aşama birlikte).

Örnekler bu dosya için yazıldı; TTS-40 test metinlerinden alınmadı. Çalıştırma: uv run --with pytest pytest tts/tests -q
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from normalize import fitness, lexicon, prepare  # noqa: E402
from yazgi_tts.frontend import normalize as spoken  # noqa: E402

RULES = [
    # F1 set x tekrar
    ("5x5 çalış", "beş set beş tekrar çalış"), ("4 x 8", "dört set sekiz tekrar"), ("3×10-12", "üç set on ila on iki tekrar"),
    ("3x15 tekrar yap", "üç set on beş tekrar yap"), ("4x6'yı bitir", "dört set altı tekrarı bitir"), ("3x30 sn tut", "üç set otuz saniye tut"),
    ("2x2,5 kg ekle", "iki çarpı iki buçuk kilogram ekle"),
    ("4 set x 12 tekrar", "dört set on iki tekrar"),
    # F2 kez
    ("haftada 2x", "haftada iki kez"), ("günde 3 x yap", "günde üç kez yap"), ("haftada 4x.", "haftada dört kez."),
    # F3 buçuk
    ("47,5 kg", "kırk yedi buçuk kilogram"), ("102.5 kilo", "yüz iki buçuk kilo"), ("1.5 L su", "bir buçuk litre su"),
    ("0,5 kg", "yarım kilogram"), ("6,5 saat uyku", "altı buçuk saat uyku"), ("2,5-5 kg ekle", "iki buçuk ila beş kilogram ekle"),
    # F4 noktalı ondalık
    ("78.4 kg", "yetmiş sekiz virgül dört kilogram"), ("21.25 kilo", "yirmi bir virgül yirmi beş kilo"), ("0.3 kg", "sıfır virgül üç kilogram"),
    # F5 birim + ek
    ("78,4 kg'sın", "yetmiş sekiz virgül dört kilogramsın"), ("25 dk'lık", "yirmi beş dakikalık"), ("5 km'lik", "beş kilometrelik"),
    ("52,5 kg'a çık", "elli iki buçuk kilograma çık"), ("60 kg'lık", "altmış kilogramlık"), ("45 sn'den az", "kırk beş saniyeden az"),
    # F6 bölü
    ("150 dk/hafta", "haftada yüz elli dakika"), ("2 L/gün", "günde iki litre"), ("4 gün/hafta", "haftada dört gün"),
    ("1,8 g/kg protein", "kilogram başına bir virgül sekiz gram protein"),
    # F7 dakika:saniye
    ("1:30 dk dinlen", "bir dakika otuz saniye dinlen"), ("2:00 dk ara", "iki dakika ara"), ("1:45 dinlen", "bir dakika kırk beş saniye dinlen"),
    # F8 kcal
    ("1900 kcal", "bin dokuz yüz kilokalori"), ("2.350 kcal'lik", "iki bin üç yüz elli kilokalorilik"), ("300 kcal'den", "üç yüz kilokaloriden"),
    # F9 1RM
    ("1RM", "bir tekrar maksimum"), ("1RM'nin", "bir tekrar maksimumun"), ("%85 1RM", "bir tekrar maksimumun yüzde seksen beşi"),
    ("%70-75 1RM", "bir tekrar maksimumun yüzde yetmiş ila yetmiş beşi"), ("1RM'inin %60'ı", "bir tekrar maksimumunun yüzde altmışı"),
    # F10 gün kısaltmaları
    ("Pzt, Çar, Cum", "Pazartesi, Çarşamba, Cuma"), ("Sal/Per", "Salı, Perşembe"), ("Cmt günü", "Cumartesi günü"), ("Sal ve Cum", "Salı ve Cuma"),
    # F11 kısaltmalar (okunuş sözlükten)
    ("RPE 7", "zorlanma derecesi yedi"), ("RIR 3'te", "ar ay ar üçte"), ("zone 3", "bölge üç"),
    ("RPE'yi düşük tut", "zorlanma derecesini düşük tut"), ("RPE'de kal", "zorlanma derecesinde kal"), ("RPE'nin anlamı", "zorlanma derecesinin anlamı"),
    ("RPE'n yüksek", "zorlanma derecen yüksek"), ("BMI'n 24,1", "beden kitle indeksin yirmi dört virgül bir"), ("BMI'si", "beden kitle indeksi"),
    ("BMI'ye bak", "beden kitle indeksine bak"), ("DOMS'ten korkma", "gecikmeli kas ağrısından korkma"), ("RDL'yi bitir", "ar di eli bitir"),
    ("RDL'de", "ar di elde"), ("Zone'da kal", "bölgede kal"),
    # F13 yüzde ve birimsiz virgüllü sayı, F14 ağırlık x tekrar, 1TM (eğitim verisi taramasında çıktı)
    ("(%4,7 düşüş)", "(yüzde dört virgül yedi düşüş)"), ("hedefin %105'indesin", "hedefin yüzde yüz beşindesin"),
    ("31,4, sonra", "otuz bir virgül dört, sonra"), ("80,3 cm'e indi", "seksen virgül üç santimetreye indi"),
    ("70 kg x 6", "yetmiş kilogramla altı tekrar"), ("42,5 kgx9'u geç", "kırk iki buçuk kilogramla dokuz tekrarı geç"),
    ("tahmini 1TM", "tahmini bir tekrar maksimum"), ("zone2 yürüyüş", "bölge iki yürüyüş"), ("(kg x tekrar)", "(kilogram çarpı tekrar)"),
    # F12 simgeler
    ("Harika 💪 devam", "Harika devam"), ("**Bacak** günü", "Bacak günü"), ("• Su iç", "Su iç"), ("Isın → başla", "Isın, sonra başla"),
    ("Göğüs & sırt", "Göğüs ve sırt"),
]
UNTOUCHED = ["3 set 10 tekrar", "80 kg", "90 sn", "%10", "%2,5", "3-4 gün", "8-12 tekrar", "18:30'da başla", "12 Aralık'ta", "2. set", "5 km koş",
             "10.000 adım", "Paz gelmeden", "Per", "band ile çalış", "ham protein", "bar çok ağır", "dip noktada dur", "and içtim", "to do",
             "site", "Pazar günü", "Kasım 2026", "elli fincan", "Salı günü"]
NAMES = [
    ("Barbell Hip Thrust", "barbel hip trast"), ("Push-Up", "puş ap"), ("Lat Pulldown (Close Grip)", "lat puldaun (klouz grip)"),
    ("T-Bar Row", "ti bar rov"), ("EZ-Bar Preacher Curl", "izi bar priçır körl"), ("Band Pull Apart", "bend pul apart"),
    ("Farmer's Walk", "farmırs vok"), ("Good Morning", "gud morning"), ("Deadlift'te", "dedlift'te"), ("squatı", "skuatı"), ("squatlar", "skuatlar"),
    ("bench press yap", "benç pres yap"), ("core kasları", "kor kasları"), ("Bench Press, Squat ve Plank", "benç pres, skuat ve plank"),
]


@pytest.mark.parametrize("written,expected", RULES)
def test_rules(written, expected):
    assert spoken(prepare(written)) == expected


@pytest.mark.parametrize("text", UNTOUCHED)
def test_untouched(text):
    assert spoken(prepare(text)) == spoken(text)


@pytest.mark.parametrize("written,expected", NAMES)
def test_names(written, expected):
    assert lexicon(written) == expected


def test_catalog_fully_covered():
    """388 adın hiçbirinde okunuşu olmayan İngilizce kelime kalmaz."""
    import csv
    import re
    from normalize import load_lexicon
    table = load_lexicon()
    known = {*table["word"], *table["name_word"], *(p for k in table["phrase"] for p in re.split("[ -]", k))}
    for r in csv.DictReader((Path(__file__).resolve().parents[2] / "spec" / "exercises.csv").open(encoding="utf-8")):
        missing = [w for w in re.findall(r"[A-Za-z]+(?:'s)?", r["name"]) if w.lower() not in known]
        assert not missing, (r["name"], missing)


def test_idempotent_on_plain_text():
    text = "Bugün sakin bir tempoda çalış, sonra dinlen."
    assert fitness(text) == text == prepare(text)
