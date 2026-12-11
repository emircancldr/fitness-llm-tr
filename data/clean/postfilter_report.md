# Kalite filtresi raporu (postfilter)

- Girdi: 2609 (`data/clean/clean.jsonl`) · **kalan: 2228** · çıkarılan: 381
- Çıkarma nedenleri: {'exclude': 188, 'low_bmi_target': 92, 'cardio_equipment': 69, 'applied_claim': 19, 'pull_day_no_back': 9, 'quad_day_no_quad': 3, 'english': 1}
- Onarılan (kesik metin kırpıldı): {'truncated_rationale': 54}
- Kalan dağılım: {'T2': 1109, 'edge': 252, 'T1': 749, 'safety': 118} · öğretmen: {'deepseek-v4.1-flash': 1979, 'gemma-4-31b': 249}
- Dışlama dosyaları: {'exclude_ai_T1.5.txt': 45, 'exclude_3.6_manual.txt': 13, 'exclude_ai_T1.txt': 66, 'exclude_ai_T2.txt': 70}
- Çıkarılanların öğretmen × neden dağılımı: {('gemma', 'cardio_equipment'): 39, ('deepseek', 'exclude'): 155, ('gemma', 'exclude'): 33, ('deepseek', 'low_bmi_target'): 77, ('gemma', 'low_bmi_target'): 15, ('deepseek', 'pull_day_no_back'): 8, ('deepseek', 'quad_day_no_quad'): 1, ('deepseek', 'cardio_equipment'): 30, ('deepseek', 'english'): 1, ('gemma', 'pull_day_no_back'): 1, ('deepseek', 'applied_claim'): 19, ('gemma', 'quad_day_no_quad'): 2}

