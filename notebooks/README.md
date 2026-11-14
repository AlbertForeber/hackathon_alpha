Пока здесь находится три эксперимента

model_pseudo_labeling - использует qwen_embedding и qwen_reranker  для синтетической разметки данных
embedding_baseline_evaluation - необученный qwen_embedding и его метрики
embedding_lora_finetuning - обученный с помощью lora qwen_embedding, его метрики и сравнение с обычной моделью

## Сравнение baseline и LoRA

| Метрика | Baseline | Finetuned LoRA | Delta |
|---|---:|---:|---:|
| `ndcg_at_10` | 0.8285232225627903 | 0.8360197382448462 | +0.007496515682055893 |
| `precision_at_10` | 0.6900000000000001 | 0.7 | +0.009999999999999898 |
| `strong_recall_at_10` | 0.8749999999999998 | 0.8749999999999998 | 0.0 |
| `mrr` | 1.0 | 1.0 | 0.0 |

LoRA улучшила качество порядка рекомендаций и точность Top-10, сохранив recall и первое релевантное попадание на уровне baseline.
