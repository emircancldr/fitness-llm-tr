"""Ses puanlaması: kabul edilen okunuşlar eşit sayılır, gerçek hatalar sayılır. Cümleler bu dosya için yazıldı.

Çalıştırma: uv run --with pytest pytest tts/tests -q
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from eval_tts import canon, classes, score  # noqa: E402

SAME = [
    ("47,5 kg ile", "kırk yedi virgül beş kilogram ile"), ("47,5 kg ile", "47.5 kilo ile"), ("47,5 kg ile", "kırk yedi buçuk kg ile"),
    ("4x8 yap", "dört set sekiz tekrar yap"), ("4x8 yap", "4 çarpı 8 yap"), ("4x8 yap", "dörde sekiz yap"), ("4x8 yap", "4 x 8 yap"), ("4x8 yap", "4'e 8 yap"),
    ("4x15 yap", "4 set 15 tekrar yap"),
    ("1900 kcal hedefi", "bin dokuz yüz kalori hedefi"), ("1900 kcal hedefi", "1.900 kilokalori hedefi"),
    ("RPE 7'de", "ar pi i yedide"), ("RPE 7'de", "re pe e yedide"), ("RPE 7'de", "zorlanma derecesi 7'de"), ("RPE 7'de", "RPE yedide"), ("RPE 7'de", "RPE7'de"), ("RPE 7'de", "RP-E7'de"), ("RPE 7'de", "R.P.E. 7'de"),
    ("RIR 3 kalsın", "RIR3 kalsın"), ("RPE'yi 7'de tut", "RPE'yi yedide tut"),
    ("RIR 3 kalsın", "ar ay ar üç kalsın"), ("RIR 3 kalsın", "re ı re 3 kalsın"), ("RIR 3 kalsın", "R.I.R. 3 kalsın"),
    ("1RM'nin %85'i", "bir tekrar maksimumun yüzde seksen beşi"), ("yeni 1RM değeri", "yeni bir re me değeri"), ("yeni 1RM değeri", "yeni 1 RM değeri"),
    ("saat 18:45 gibi", "saat 18.45 gibi"), ("saat 18:45 gibi", "Saat on sekiz kırk beş gibi."), ("6-10 tekrar", "altı on tekrar"), ("6-10 tekrar", "6 ila 10 tekrar"),
    ("%25 artır", "yüzde yirmi beş artır"), ("3 Ocak'tan beri", "üç Ocak’tan beri"),
    ("Push-Up yap", "Pushup yap"), ("Barbell Hip Thrust yap", "barbel hip trast yap"), ("Lat Pulldown ile", "lat pull down ile"),
    ("Hâlâ gücün var mı?", "hala gücün var mı"), ("85 kiloya doğru", "85 kg'ye doğru"), ("on iki gün", "oniki gün"), ("İyi misin? Işık", "iyi misin ışık"),
]
WRONG = [("3x12 yap", "üçkson iki yap"), ("47,5 kg ile", "kırk yedi kilo ile"), ("80 kg kaldır", "seksen kilo kaldırma"), ("bugün dinlen", "dinlen"),
         ("bugün dinlen", "bugün iyi dinlen"), ("saat 18:45 gibi", "saat 18.15 gibi"), ("Barbell Row yap", "barbel kov yap"), ("4 set yap", "4 yap")]


@pytest.mark.parametrize("text,heard", SAME)
def test_accepted(text, heard):
    assert canon(text) == canon(heard) or not score(text, (), heard)["farklar"], (canon(text), canon(heard))


@pytest.mark.parametrize("text,heard", WRONG)
def test_errors_counted(text, heard):
    assert sum(score(text, (), heard)["hata"].values()) >= 1


def test_classes():
    ref = canon("Bugün Cable Fly'ı 4x8 yap, 47,5 kg ile bir adım ileri git.")
    kinds = dict(zip(ref, classes(ref, ("Cable Fly",))))
    assert kinds["keybıl"] == "ad" and kinds["sekiz"] == kinds["kilo"] == kinds["buçuk"] == "sayı" and kinds["bir"] == kinds["bugün"] == "türkçe"


def test_error_counts():
    r = score("Bugün Barbell Row yap ve 80 kg ile bitir.", ("Barbell Row",), "Bugün barbel kov yap ve doksan kilo ile bitir bitir.")
    assert r["hata"] == {"türkçe": 1, "sayı": 1, "ad": 1}
