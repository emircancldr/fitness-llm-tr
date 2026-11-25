"""Egzersiz kataloğundaki `contraindicated_injuries` sütununu kural tabanlı doldurur.

Anlamı: "Bu bölgede ağrısı/sakatlığı olan birine, uzman onayı olmadan ÖNERİLMEMELİ."
Kurallar bilinçli olarak muhafazakârdır (şüphede işaretle). Sentetik veri üretiminde aday listeleri
ve validator bu sütunu kullanır. Değerler bir antrenörle gözden geçirilecektir (PROJECT_PLAN Bölüm 18).

Kullanım:
    uv run python src/contraindications.py spec/exercises.csv
"""
import argparse
import re
from pathlib import Path

import pandas as pd

INJURIES = ["knee", "lower_back", "shoulder", "wrist"]

# Her sakatlık için: (ID'de aranan regex kalıbı, gerekçe)
RULES: dict[str, list[tuple[str, str]]] = {
    "knee": [
        (r"squat", "yük altında derin diz fleksiyonu"),
        (r"lunge|split|step-?up|stepup", "tek bacak, diz önde yüklenme"),
        (r"leg-press|hack", "yük altında diz fleksiyonu"),
        (r"leg-extension|sissy|reverse-nordic", "dizde yüksek kesme kuvveti"),
        (r"pistol|cossack", "tek bacak derin fleksiyon"),
        (r"jump", "sıçrama / iniş darbesi"),
        (r"thruster", "squat + itiş"),
        (r"^(clean-barbell|clean-and-jerk|power-clean|hang-clean|snatch-barbell|power-snatch"
         r"|hang-snatch|snatch-balance|clean-and-press)$", "olimpik kaldırış, squat yakalama"),
    ],
    "lower_back": [
        (r"deadlift|rack-pull", "yerden çekiş, omurgaya eksenel yük"),
        (r"good-?morning", "kalçadan menteşe, bel yüklenmesi"),
        (r"bent-over|pendlay|t-bar-row|landmine-row|rear-delt-row|two-arm-kettlebell-row",
         "öne eğik destek almadan çekiş"),
        (r"back-squat|front-squat|overhead-squat|zercher|barbell-box-squat|jefferson|barbell-hack-squat"
         r"|stance-barbell-squat|smith-machine-squat", "omurgada eksenel yük"),
        (r"barbell-(lunge|walking-lunge|stepup|thruster|standing-calf-raise)|donkey-calf-raise",
         "sırtta barla eksenel yük"),
        (r"clean|snatch|jerk|swing|high-pull(-|$)", "patlayıcı kalça menteşesi"),
        (r"back-extension|superman|reverse-hyperextension", "yüklü bel ekstansiyonu"),
        (r"barbell-overhead-press|push-press", "ayakta baş üstü itiş, bel ekstansiyonu"),
        (r"(^|-)sit-up|v-up|jackknife|dragon-flag|leg-raise|flutter|russian-twist",
         "yüklü omurga fleksiyonu / kalça fleksörü çekişi"),
        (r"side-bend|windmill", "yüklü yan fleksiyon"),
        (r"ab-wheel|ab-rollout", "yüksek anti-ekstansiyon yükü"),
    ],
    "shoulder": [
        (r"overhead-press|military-press|shoulder-press|push-press|z-press|see-saw-press"
         r"|alternating-dumbbell-press|kettlebell-seated-press|two-arm-kettlebell-press"
         r"|clean-and-press|arnold|bradford", "baş üstü itiş"),
        (r"jerk|snatch|overhead-squat|thruster|turkish-get-up", "baş üstü kilitleme"),
        (r"handstand", "baş üstü vücut ağırlığı"),
        (r"behind-the-neck", "boyun arkası, aşırı dış rotasyon"),
        (r"upright-row|high-pull(-|$)", "sıkışma (impingement) riski"),
        (r"(^|-)dips?($|-)", "omuz ekstansiyonunda yük"),
        (r"pullover|around-the-world", "uç hareket açıklığında yük"),
        (r"muscle-up|clap-push-up", "patlayıcı, omuz kontrolü zor"),
        (r"wide-grip-bench", "geniş tutuş, ön omuz stresi"),
        (r"cuban", "baş üstü dış rotasyon"),
    ],
    "wrist": [
        (r"push-?up", "yük altında bilek ekstansiyonu"),
        (r"handstand|renegade|turkish-get-up", "bilek üzerinde vücut ağırlığı"),
        (r"front-squat|thruster", "ön rack pozisyonu"),
        (r"clean|snatch|jerk|overhead-squat", "rack / baş üstü bilek ekstansiyonu"),
        (r"wrist|gripper|finger-curl|pronation|supination", "doğrudan bilek yüklenmesi"),
        (r"(^|-)dips?($|-)", "bilek ekstansiyonunda vücut ağırlığı"),
        (r"^barbell-curl$|(close|wide)-grip-barbell-curl|drag-curl|reverse-barbell-curl",
         "düz barda zorunlu supinasyon"),
    ],
}

# Kalıba uyduğu hâlde o sakatlık için işaretlenmemesi gerekenler
ALLOW: dict[str, set[str]] = {
    "knee": {"leg-press-calf-raise"},  # baldır hareketi, diz bükülmez
    "lower_back": {"lying-t-bar-row",                   # göğüs destekli
                   "seated-bent-over-rear-delt-raise"},  # oturarak, hafif yük
    "shoulder": {"snatch-pull", "snatch-shrug", "snatch-deadlift"},  # yerden çekiş, baş üstü yok
    "wrist": {"clean-deadlift", "clean-pull", "clean-shrug", "snatch-pull", "snatch-shrug",
              "snatch-deadlift"},  # rack / yakalama yok
}


def injuries_for(exercise_id: str) -> list[str]:
    found = []
    for injury in INJURIES:
        if exercise_id in ALLOW[injury]:
            continue
        if any(re.search(pattern, exercise_id) for pattern, _ in RULES[injury]):
            found.append(injury)
    return found


def coverage_report(df: pd.DataFrame) -> None:
    """Her sakatlıkta, her kas grubu için işaretsiz kalan (güvenli) alternatif sayısı."""
    usable = df[df.tracking_mode != "unsupported"]
    groups = sorted(usable.muscle_group.unique())
    print(f"\n{'grup':10}" + "".join(f"{i:>12}" for i in ["toplam"] + INJURIES))
    for group in groups:
        sub = usable[usable.muscle_group == group]
        cells = [len(sub)] + [int((~sub.contraindicated_injuries.str.contains(i)).sum()) for i in INJURIES]
        flag = "  <- az" if min(cells[1:]) < 4 else ""
        print(f"{group:10}" + "".join(f"{c:>12}" for c in cells) + flag)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("catalog", type=Path)
    args = parser.parse_args()

    df = pd.read_csv(args.catalog, dtype=str, keep_default_na=False)
    df["contraindicated_injuries"] = df.id.map(lambda i: "|".join(injuries_for(i)))
    df.to_csv(args.catalog, index=False)

    for injury in INJURIES:
        n = df.contraindicated_injuries.str.contains(injury).sum()
        print(f"{injury:11} {n:3} egzersiz işaretlendi")
    print(f"{'hiçbiri':11} {(df.contraindicated_injuries == '').sum():3} egzersiz")
    coverage_report(df)


if __name__ == "__main__":
    main()
