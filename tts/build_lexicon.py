"""Faz 6.2: lexicon_draft.tsv (388 ad, öğretmen model taslağı) → lexicon.tsv (kelime düzeyi sözlük).

Taslakta aynı kelimenin 22 kelimede birden fazla okunuşu vardı. Her kelimeye tek okunuş verilir: taslakta en sık geçen, aşağıdaki
FIX listesindekiler elle düzeltilmiş. Tereddütlü 13 okunuş 14 Ara 2026'da kulakla seçildi (lexicon_check.py). Ek kelimeler (EXTRA) eğitim verisindeki sıklığa göre seçildi, TTS-40 metinlerine bakılmadı.
Kullanım: uv run python tts/build_lexicon.py
"""
import csv
import re
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
FIX = {"extension": "ekstenşın", "hyperextension": "hayperekstenşın", "concentration": "konsantreyşın", "scaption": "skepşın",
       "machine": "meşin", "seated": "sitıd", "row": "rov", "up": "ap", "ups": "aps", "reverse": "rivörs", "smith": "smit", "snatch": "sneç",
       "lying": "laying", "morning": "morning", "overhead": "ovırhed", "rear": "riır", "legged": "legıd", "kneeling": "niling",
       "triceps": "triseps", "tricep": "trisep", "bicep": "bisep", "biceps": "biseps", "bars": "bars", "fly": "flay", "flyes": "flayz",
       "flye": "flay", "around": "ıraund", "hands": "hendz", "adduction": "addüksiyon", "prone": "pron", "crunches": "krançıs",
       "jammer": "cemır", "curls": "körls", "kick": "kik", "kicks": "kiks", "grip": "grip", "kettlebell": "ketılbel", "one": "van",
       "arm": "arm", "leg": "leg", "delt": "delt", "front": "front", "bent": "bent", "pendlay": "pendley", "dumbbells": "dambılz"}
# Türkçede de kelime olan ya da tek başına anlamı belirsiz olanlar: yalnız egzersiz adının içinde çevrilir.
NAME_ONLY = set("""bend in to the and with over up ups bar bars pin hip hips side see saw v z t l one two get fire flat high back power body hands
 deck balance double box arm band dip ham step split stance floor front rear low neck knee close wide single rack board world around
 behind through belt face heel chair flag dragon frog bug dead good morning monster finger seal trap spider cross captain's farmer's
 turkish russian romanian bulgarian nordic cuban arnold bradford jefferson tate zercher zottman pendlay pallof apart drag walking jump
 kick kicks clap twist hang hanging pec ab external internal rotation lateral horizontal parallel neutral assisted weighted alternate
 alternating roller gripper pendulum pistol tibialis abduction adduction pronation supination sumo hammer leg""".split())
PHRASES = {"jm press": "cey em pres", "skull crusher": "skal kraşır", "skullcrusher": "skal kraşır", "t-bar": "ti bar", "ez-bar": "izi bar",
           "warm up": "vorm ap", "cool down": "kul daun", "drop set": "drop set", "jumping jack": "camping cek", "full body": "ful badi",
           "superset": "süperset", "zone": "bölge"}
EXTRA = {"quad": "kuad", "quads": "kuads", "quadriceps": "kuadriseps", "core": "kor", "whey": "vey", "workout": "vörkaut"}
ACRONYMS = {"RPE": "zorlanma derecesi", "RIR": "ar ay ar", "HIIT": "hiit", "BMI": "beden kitle indeksi", "DOMS": "gecikmeli kas ağrısı", "RDL": "ar di el"}


def main() -> None:
    votes: dict[str, Counter] = defaultdict(Counter)
    for r in csv.DictReader((HERE / "lexicon_draft.tsv").open(encoding="utf-8"), delimiter="\t"):
        name = re.findall(r"[A-Za-z]+(?:'s)?", r["name"])
        reading = r["reading"].replace("-", " ").split()
        if len(name) == len(reading):
            for a, b in zip(name, reading):
                votes[a.lower()][b.lower()] += 1
        else:
            for a in name:
                votes[a.lower()] += Counter()
    rows = []
    for w in sorted(votes):
        if any(w in p.split("-") for p in ("ez-bar",)) or w in ("jm", "skullcrusher"):
            continue                                              # ifade listesinde
        if w not in FIX and not votes[w]:
            raise SystemExit(f"okunuşu yok: {w}")
        reading = FIX.get(w) or votes[w].most_common(1)[0][0]
        rows.append((w, reading, "name_word" if w in NAME_ONLY or len(w) == 1 else "word", "manual" if w in FIX else "draft"))
    have = {r[0] for r in rows}
    rows += [(w, FIX[w], "word", "manual") for w in FIX if w not in have]
    rows += [("bar", "bar", "name_word", "manual")] * ("bar" not in have)
    rows += [(k, v, "word", "manual") for k, v in EXTRA.items() if k not in have]
    # Bütün kelimeleri name_word olan adlar (Good Morning, Farmer's Walk) kelime kuralıyla yakalanmaz → ifade olarak eklenir.
    reading, kind = {r[0]: r[1] for r in rows}, {r[0]: r[2] for r in rows}
    for r in csv.DictReader((HERE / "lexicon_draft.tsv").open(encoding="utf-8"), delimiter="\t"):
        words = re.findall(r"[a-z]+(?:'s)?", r["name"].split(" (")[0].lower())
        if len(words) > 1 and all(kind.get(w) == "name_word" for w in words) and " ".join(words) not in PHRASES:
            PHRASES[" ".join(words)] = " ".join(reading[w] for w in words)
    rows += [(k, v, "phrase", "manual") for k, v in PHRASES.items()] + [(k, v, "acronym", "manual") for k, v in ACRONYMS.items()]
    with (HERE / "lexicon.tsv").open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter="\t", lineterminator="\n")
        w.writerow(("yazili", "okunus", "tur", "kaynak"))
        w.writerows(rows)
    print(f"{len(rows)} satır:", dict(Counter(r[2] for r in rows)))


if __name__ == "__main__":
    main()
