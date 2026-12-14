"""Faz 6.1: fitness metnini yazgı-tts-1'in doğru okuyacağı hâle çevirir. Kurallar: spec/tts_normalization.md (F1-F14).

İki adım: (1) fitness(): sayı, birim ve kısaltma kalıpları, (2) lexicon(): İngilizce egzersiz adları → Türkçe okunuş (lexicon.tsv).
Yalnız yazgı'nın yanlış okuduğu kalıplara dokunulur; kalan rakamları yazgı kendi ön işleyicisiyle yazıya çevirir.

Sözlük türleri:
  word       her yerde çevrilir, Türkçe ek alabilir (squatı, Deadlift'te)
  name_word  Türkçede başka anlamı olan kelime (band, ham, in, dip): yalnız egzersiz adının içinde, yani yan yana en az iki
             sözlük kelimesi varken çevrilir
  phrase     kelime kelime okununca bozulan ifade; önce bunlar eşleşir
  acronym    yalnız büyük harfle yazılınca çevrilir

Kullanım: uv run python tts/normalize.py "3x12 Bench Press, 62.5 kg"
"""
from __future__ import annotations

import csv
import re
import sys
import unicodedata
from functools import lru_cache
from pathlib import Path

from yazgi_tts.turkish_text import number_words

LEXICON = Path(__file__).with_name("lexicon.tsv")
UNITS = {"kg": "kilogram", "gr": "gram", "g": "gram", "km": "kilometre", "cm": "santimetre", "ml": "mililitre", "lt": "litre",
         "L": "litre", "l": "litre", "dk": "dakika", "sn": "saniye", "sa": "saat", "kcal": "kilokalori", "kkal": "kilokalori"}
WORD_UNITS = ["kilogram", "kilometre", "kilokalori", "kilo", "gram", "litre", "dakika", "saniye", "saat", "kalori", "adım", "gün",
              "seans", "set", "tekrar", "bardak", "puan", "yaş"]
PER = {"hafta": "haftada", "gün": "günde", "ay": "ayda", "seans": "seansta", "set": "sette", "sa": "saatte", "saat": "saatte",
       "dk": "dakikada", "kg": "kilogram başına"}
DAYS = {"Pzt": "Pazartesi", "Sal": "Salı", "Çar": "Çarşamba", "Per": "Perşembe", "Cum": "Cuma", "Cmt": "Cumartesi", "Paz": "Pazar"}
NUM = r"\d+(?:[.,]\d{1,2})?"
UNIT = "|".join(sorted(UNITS, key=len, reverse=True))
ANY_UNIT = "|".join(sorted([*UNITS, *WORD_UNITS], key=len, reverse=True))
L = "a-zçğıöşü"
BACK, VOICELESS = "aıou", "fstkçşhp"
COMPOUND = {"derecesi": "derece", "indeksi": "indeks", "ağrısı": "ağrı"}    # sözlükteki iyelikli tamlamaların yalın hâli


def add_suffix(word: str, suffix: str | None) -> str:
    """Kısaltmaya göre yazılmış eki açık hâline uydurur: kg'sın → kilogramsın, 1RM'nin → maksimumun, 3x12'yi → tekrarı."""
    if not suffix:
        return word
    suffix = suffix.lower()
    vowel_end = word[-1] in "aeıioöuü"
    if not vowel_end and len(suffix) > 1 and suffix[0] in "ynş" and suffix[1] in "aeıioöuü":
        suffix = suffix[1:]                                       # kaynaştırma harfi ünsüzden sonra düşer
    if vowel_end and suffix[0] in "aeıioöuü":
        suffix = ("n" if re.fullmatch("[ıiuü]n", suffix) else "y") + suffix    # cm'e → santimetreye, cm'in → santimetrenin
    out = word
    for c in suffix:
        last = next(x for x in reversed(out) if x in "aeıioöuü")
        if c in "ae":
            c = "a" if last in BACK else "e"
        elif c in "ıiuü":
            c = {"a": "ı", "ı": "ı", "o": "u", "u": "u", "e": "i", "i": "i", "ö": "ü", "ü": "ü"}[last]
        elif c in "dt" and out == word:
            c = "t" if word[-1] in VOICELESS else "d"
        out += c
    return out


def attach(reading: str, suffix: str | None) -> str:
    """Sözlük okunuşuna kesmeyle ayrılmış eki uydurur: RDL'yi → ar di eli, RPE'yi → zorlanma derecesini, BMI'n → beden kitle indeksin."""
    head, _, last = reading.rpartition(" ")
    stem = COMPOUND.get(last)
    if suffix and stem:                                           # iyelikli tamlama: ek zamir n'siyle gelir
        s = suffix.lower()
        if re.fullmatch("s?[ıiuü]", s) and s[0] == "s":
            s = ""                                                # RPE'si → zorlanma derecesi
        elif re.fullmatch("y?[aeıiuü]", s):
            s = "n" + s[-1]
        elif re.fullmatch("[ıiuü]n", s):
            s = "n" + s
        elif s[0] in "dt" and s[1:2] in ("a", "e"):
            s = "nd" + s[1:]
        elif s[0] in "nm" and not re.fullmatch("n[ıiuü]n.*", s):
            last, s = stem, s if stem[-1] in "aeıioöuü" else "i" + s  # RPE'n → zorlanma derecen
        elif re.fullmatch("l[ae]r.*", s):
            last, s = stem, s if len(s) > 3 else s + "ı"
        suffix = s
    return f"{head} {add_suffix(last, suffix)}".strip()


def possessive(number: str) -> str:
    """80 → '80'i' (yazgı 'sekseni' okur). Aralıkta son sayıya göre."""
    last = number_words(int(re.findall(r"\d+", number)[-1]))[-1]
    return f"{number}'{add_suffix(last, 'sı' if last[-1] in 'aeıioöuü' else 'ı')[len(last):]}"


def _half(m: re.Match) -> str:
    return "yarım" if m[1] == "0" else f"{m[1]} buçuk"


def _days(m: re.Match) -> str:
    names = re.findall("|".join(DAYS), m[0])
    if len(names) == 1 and names[0] not in ("Pzt", "Cmt"):
        return m[0]                                               # tek başına "Sal", "Per", "Paz" başka kelime olabilir
    return re.sub("|".join(DAYS), lambda d: DAYS[d[0]], re.sub(r"\s*[-/]\s*", ", ", m[0]))


def fitness(text: str) -> str:
    t = unicodedata.normalize("NFC", text).replace(" ", " ").replace("×", "x").replace("−", "-").replace("’", "'")
    t = re.sub(r"(?<=\d)\s*[–—]\s*(?=\d)", "-", t)
    # F7 dakika:saniye (saat 14:30 biçimine dokunmaz: yalnız "dk/dakika" veya "dinlen-/mola" ile)
    def minsec(m):
        unit = f"{int(m[2])} saniye" if int(m[2]) else ""
        head, _, last = (f"{m[1]} dakika {unit}".strip()).rpartition(" ")
        return f"{head} {add_suffix(last, m[3])}"
    t = re.sub(rf"\b(\d{{1,2}}):([0-5]\d)\s*(?:dk|dakika)\b(?:'([{L}]+))?", minsec, t)
    t = re.sub(r"\b(\d):([0-5]\d)()(?=\s+(?:dinlen|mola))", minsec, t)
    # F14 ağırlık x tekrar
    t = re.sub(rf"({NUM})\s*kg\s*[xX]\s*(\d{{1,3}})(?!\d|[.,]\d)(?:'([{L}]+))?(?:\s*tekrar(?![{L}]))?",
               lambda m: f"{m[1]} kg'la {m[2]} {add_suffix('tekrar', m[3])}", t)
    # F1 set x tekrar. Arkasından süre/mesafe birimi gelirse tekrar denmez; ondalık sayı (2x2,5 kg) "çarpı" kalır.
    reps = r"(\d{1,3}(?:\s*-\s*\d{1,3})?)"
    t = re.sub(rf"(?<![\d.,])(\d{{1,2}})\s*[xX]\s*{reps}(?=\s*(?:sn|dk|saniye|dakika|km|cm|adım)\b)", r"\1 set \2", t)
    t = re.sub(rf"(?<![\d.,])(\d{{1,2}})\s*[xX]\s*{reps}(?![\d]|[.,]\d|\s*(?:kg|kilo)\b)(?:'([{L}]+))?(?:\s*tekrar(?![{L}]))?",
               lambda m: f"{m[1]} set {m[2]} {add_suffix('tekrar', m[3])}", t)
    t = re.sub(r"(?<=\d)\s*[xX]\s*(?=\d)", " çarpı ", t)
    t = re.sub(r"\b(set)\s*[xX]\s*(?=\d)", r"\1 ", t)                # "3 set x 12 tekrar"
    # F2 kez
    t = re.sub(r"\b(\d{1,2})\s?[xX](?![\w'])", r"\1 kez", t)
    # F9 1RM / 1TM
    t = re.sub(r"%\s?(\d+(?:\s*-\s*\d+)?)\s*1\s?[RT]M\b", lambda m: f"1 tekrar maksimumun %{possessive(m[1])}", t)
    t = re.sub(rf"\b(\d{{1,2}})\s?[RT]M\b(?:'([{L}]+))?", lambda m: f"{m[1]} tekrar {add_suffix('maksimum', m[2])}", t)
    # F6 bölü: önce payda söylenir
    t = re.sub(rf"(?<![\d.,])({NUM}(?:\s*-\s*{NUM})?)\s*({ANY_UNIT})/({'|'.join(sorted(PER, key=len, reverse=True))})(?![{L}])",
               lambda m: f"{PER[m[3]]} {m[1]} {m[2]}", t)
    # F3 buçuk, F4 öteki ondalıklar (21.25 → 21 virgül 25; yalnız birim önünde; yüzde ve sürüm numarası değil)
    t = re.sub(rf"(?<![\d.,%])({NUM})\s*-\s*({NUM})(?=\s*(?:{ANY_UNIT})(?![{L}]))",
               lambda m: f"{m[1]} ila {m[2]}" if re.search("[.,]", m[0]) else m[0], t)
    ila_next = rf"(?=(?:\s*ila\s*{NUM})?\s*(?:{ANY_UNIT})(?![{L}]))"
    t = re.sub(rf"(?<![\d.,%])(\d{{1,3}})[.,]50?{ila_next}", _half, t)
    t = re.sub(rf"(?<![\d.,%])(\d{{1,3}})[.,](\d{{1,2}}){ila_next}", r"\1 virgül \2", t)
    # F13 yüzde (yazgı "(%3,9" ve "%110'undasın" kalıplarında takılıyor) ve birimsiz virgüllü sayı ("27,3 sonra")
    t = re.sub(r"%\s?(?=\d)", "yüzde ", t)
    t = re.sub(r"(?<![\d.,])(\d+),(\d{1,2})(?![\d]|,\d)", r"\1 virgül \2", t)
    # F5, F8 birimleri aç, eki uydur
    t = re.sub(rf"(?<=[\d])\s*({UNIT})(?![{L}A-Z/])(?:'([{L}]+))?", lambda m: f" {add_suffix(UNITS[m[1]], m[2])}", t)
    t = re.sub(rf"\b(buçuk|yarım)\s*({UNIT})(?![{L}A-Z/])(?:'([{L}]+))?", lambda m: f"{m[1]} {add_suffix(UNITS[m[2]], m[3])}", t)
    t = re.sub(rf"(?<![\w/])({'|'.join(k for k in UNITS if len(k) > 1)})(?![\w/])", lambda m: UNITS[m[1]], t)
    t = re.sub(r"(?<=[^\W\d_]) x (?=[^\W\d_])", " çarpı ", t)
    t = re.sub(r"\b([Zz]one)(?=\d)", r"\1 ", t)
    # F10 gün kısaltmaları
    day = "|".join(DAYS)
    t = re.sub(rf"(?<!\w)(?:{day})(?:(?:\s*[,/-]\s*|\s+ve\s+)(?:{day}))*(?!\w)", _days, t)
    # F12 simge, emoji, işaretleme
    t = re.sub(r"(?<=\S)·(?=\S)", " ", t)
    t = t.replace("→", ", sonra ").replace("&", " ve ").replace("·", ", ").replace("~", "yaklaşık ")
    t = re.sub(r"^\s*(?:[-*•▪#]+|\d+\))\s+", "", t, flags=re.M)
    t = "".join(c for c in t if c == "°" or (unicodedata.category(c) not in ("So", "Sk", "Cs", "Cf") and c not in "*_`#@•️"))
    return re.sub(r"\s+([,.;:!?])", r"\1", " ".join(t.split()))


@lru_cache
def load_lexicon(path: Path = LEXICON) -> dict[str, dict[str, str]]:
    table: dict[str, dict[str, str]] = {"word": {}, "name_word": {}, "phrase": {}, "acronym": {}}
    with path.open(encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f, delimiter="\t"):
            table[r["tur"]][r["yazili"] if r["tur"] == "acronym" else r["yazili"].lower()] = r["okunus"]
    return table


SUFFIX = re.compile(r"(?:l[ae]r)?(?:[ıiuü]m[ıiuü]z|[ıiuü]n[ıiuü]z|s?[ıiuü]n?|[ıiuü]m|y?[ae]|n?[dt][ae](?:n|ki)?|y?l[ae]|l[ıiuü]k|[ıiuü]n[ae])?")
TOKEN = re.compile(r"[^\W\d_]+(?:'s(?![^\W\d_]))?")


def lexicon(text: str, table: dict | None = None) -> str:
    table = table or load_lexicon()
    words, every = table["word"], {**table["word"], **table["name_word"]}
    for k in sorted(table["acronym"], key=len, reverse=True):
        text = re.sub(rf"(?<!\w){re.escape(k)}(?:'([{L}]+))?(?!\w)", lambda m: attach(table["acronym"][k], m[1]), text)
    for k in sorted(table["phrase"], key=len, reverse=True):
        text = re.sub(rf"(?<!\w){re.escape(k).replace(chr(92) + ' ', '[ -]').replace(chr(92) + '-', '[ -]')}(?:'([{L}]+))?(?!\w)",
                      lambda m: attach(table["phrase"][k], m[1]), text, flags=re.I)
    out, pos, tokens = [], 0, list(TOKEN.finditer(text))
    i = 0
    while i < len(tokens):
        j = i
        while j < len(tokens) and tokens[j][0].lower() in every and (j == i or re.fullmatch(r"[ -]", text[tokens[j - 1].end():tokens[j].start()])):
            j += 1
        run = tokens[i:j]
        names = [t[0].lower() for t in run]
        if any(n in words for n in names):                        # ad: en az bir kesin İngilizce kelime
            out += [text[pos:run[0].start()], " ".join(every[n] for n in names)]
            pos = run[-1].end()
        elif not run:                                             # bitişik Türkçe ek: squatı, deadliftte
            w, low = tokens[i], tokens[i][0].lower()
            stem = next((k for k in sorted(words, key=len, reverse=True) if len(k) >= 3 and low.startswith(k) and SUFFIX.fullmatch(low[len(k):])), None)
            if stem:
                out += [text[pos:w.start()], words[stem] + low[len(stem):]]
                pos = w.end()
        i = max(j, i + 1)
    return "".join(out) + text[pos:]


def prepare(text: str) -> str:
    """Hattın tamamı (C sistemi): çıktı yazgı'ya verilir."""
    return lexicon(fitness(text))


if __name__ == "__main__":
    from yazgi_tts.frontend import normalize

    for s in sys.argv[1:]:
        print(f"yazılı : {s}\nbiz    : {prepare(s)}\nyazgı  : {normalize(prepare(s))}\n")
