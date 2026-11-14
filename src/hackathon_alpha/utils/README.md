# Формулы сложности и экспертности

`personalization_formulas.py` содержит функции без привязки к моделям
базы данных. Все веса и пороги передаются аргументами.

## Пример: сложность материала

```python
from utils import (
    material_complexity_from_counts,
    robust_log_normalize_many,
)

# Эти шкалы обучаются один раз на всём каталоге.
unique_scores, unique_cap = robust_log_normalize_many(unique_counts)
density_scores, density_cap = robust_log_normalize_many(term_densities)

complexity = material_complexity_from_counts(
    unique_terms=17,
    term_occurrences=52,
    word_count=1041,
    unique_term_cap=unique_cap,
    term_density_cap=density_cap,
    unique_weight=0.4,
    density_weight=0.6,
)
```

Для эксперимента с меньшим влиянием повторений можно вызвать
`term_occurrence_count(term_counts, max_per_term=3)` и поменять веса на
`unique_weight=0.6`, `density_weight=0.4`.

## Пример: экспертность и соответствие сложности

```python
from utils import (
    difficulty_fit,
    expertise_flag,
    expertise_thresholds,
    label_expertise,
    material_expertise,
    percentile_ranks,
)

catalog_percentiles = percentile_ranks(catalog_complexities)
beginner_threshold, expert_threshold = expertise_thresholds(
    supported_user_label_scores,
    beginner_quantile=0.33,
    expert_quantile=0.67,
)

score, support = label_expertise([0.55, 0.78, 0.83])
flag = expertise_flag(
    score,
    support,
    beginner_threshold,
    expert_threshold,
    min_support=2,
)

user_material_level = material_expertise(
    label_flags=[flag, -1],
    label_weights=[2.0, 1.0],
)
fit = difficulty_fit(user_material_level, complexity_percentile=0.8)
```

