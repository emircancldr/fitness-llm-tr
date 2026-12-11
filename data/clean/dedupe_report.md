# Tekrar ayıklama raporu

- Ham kayıt: 3270 · validator'dan geçmeyen deneme: 631 · geçen benzersiz id: 2611
- Kalan: **2609** · atılan (tekrar): 2 ({'near_t2_question': 2})
- Görev dağılımı: {('T1', 'T1'): 978, ('T2', 'T2'): 1219, ('T2', 'edge'): 277, ('T2', 'safety'): 135}
- Öğretmen dağılımı: {'gemma-4-31b': 339, 'deepseek-v4.1-flash': 2270}
- Prompt sürümleri: {'teacher_program_v2': 22, 'teacher_chat_a_v2': 1603, 'teacher_program_v2|v2.1': 8, 'teacher_program_v2.1': 948, 'teacher_chat_a_v3': 28}
- Eşikler (Jaccard, kelime 3'lü): {'t2_question': 0.6, 't2_reply': 0.75, 't1_rationale': 0.7}

## Atılanlar (ilk 50)

| id | kategori | neden | benzediği | benzerlik |
|---|---|---|---|---|
| gT2-00376 | body_progress | near_t2_question | gT2-00076 | 0.67 |
| gT2-02363 | mixed_multi_tool | near_t2_question | gT2-00574 | 0.6 |
