from collections.abc import Mapping, Sequence
from math import isfinite, log1p

import numpy as np
from numpy.typing import ArrayLike, NDArray


def _check_probability(value: float, name: str) -> float:
    value = float(value)
    if not isfinite(value) or not 0.0 <= value <= 1.0:
        raise ValueError(f"{name} must be a finite number in [0, 1]")
    return value


def _nonnegative_finite_values(values: ArrayLike, name: str) -> NDArray[np.float64]:
    array = np.asarray(values, dtype=np.float64)
    if array.ndim != 1:
        raise ValueError(f"{name} must be one-dimensional")
    if array.size == 0:
        raise ValueError(f"{name} must not be empty")
    if not np.isfinite(array).all():
        raise ValueError(f"{name} must contain only finite values")
    return np.clip(array, 0.0, None)


def term_occurrence_count(
    term_counts: Mapping[str, int],
    *,
    max_per_term: int | None = None,
) -> int:
    """возвращает общее кол-во терминов из глоссария в тексте

    ``max_per_term=None`` положительная граница количевства кникального термина 
    для того чтобы огрничить вклад от частых терминов
    """

    if max_per_term is not None and max_per_term <= 0:
        raise ValueError("max_per_term must be positive or None")

    total = 0
    for count in term_counts.values():
        count = int(count)
        if count < 0:
            raise ValueError("term counts must be non-negative")
        total += count if max_per_term is None else min(count, max_per_term)
    return total


def unique_term_count(term_counts: Mapping[str, int]) -> int:
    """возвращает количесвто уникальных терминов в материала"""

    if any(int(count) < 0 for count in term_counts.values()):
        raise ValueError("term counts must be non-negative")
    return sum(int(count) > 0 for count in term_counts.values())


def term_density(
    occurrence_count: int | float,
    word_count: int | float,
    *,
    per_words: float = 1000.0, 
) -> float:
    """возвращает плотность терминов на ``per_words`` слов"""

    occurrence_count = float(occurrence_count)
    word_count = float(word_count)
    per_words = float(per_words)
    if occurrence_count < 0 or word_count < 0:
        raise ValueError("occurrence_count and word_count must be non-negative")
    if not all(isfinite(value) for value in (occurrence_count, word_count, per_words)):
        raise ValueError("density arguments must be finite")
    if per_words <= 0:
        raise ValueError("per_words must be positive")
    return per_words * occurrence_count / max(word_count, 1.0)


def fit_robust_log_cap(values: ArrayLike, *, cap_quantile: float = 0.95) -> float:
    """рассчитать верхнюю границу логарифмической шкалы"""

    cap_quantile = _check_probability(cap_quantile, "cap_quantile")
    array = _nonnegative_finite_values(values, "values")
    return float(np.quantile(np.log1p(array), cap_quantile))


def robust_log_normalize(value: int | float, cap: int | float) -> float:
    """робастная лог нормализация с верхней границой(которая должна уже быть вычислена)"""

    value = float(value)
    cap = float(cap)
    if not isfinite(value) or not isfinite(cap):
        raise ValueError("value and cap must be finite")
    if cap <= 0:
        return 0.0
    return min(log1p(max(value, 0.0)), cap) / cap


def robust_log_normalize_many(
    values: ArrayLike,
    *,
    cap_quantile: float = 0.95,
    cap: float | None = None,
) -> tuple[NDArray[np.float64], float]:
    """нормализация массива.

    cap передаётся если у нас до этого уже была вычислена верхняя граница.
    """

    array = _nonnegative_finite_values(values, "values")
    fitted_cap = fit_robust_log_cap(array, cap_quantile=cap_quantile) if cap is None else float(cap)
    if not isfinite(fitted_cap):
        raise ValueError("cap must be finite")
    if fitted_cap <= 0:
        return np.zeros_like(array), fitted_cap
    scores = np.minimum(np.log1p(array), fitted_cap) / fitted_cap
    return scores, fitted_cap


def material_complexity(
    unique_term_score: int | float,
    term_density_score: int | float,
    *,
    unique_weight: float = 0.4,
    density_weight: float = 0.6,
) -> float:
    """упрощённая формула для просчёта сложности текста"""

    unique_term_score = _check_probability(unique_term_score, "unique_term_score")
    term_density_score = _check_probability(term_density_score, "term_density_score")
    unique_weight = float(unique_weight)
    density_weight = float(density_weight)
    if not all(isfinite(value) and value >= 0 for value in (unique_weight, density_weight)):
        raise ValueError("complexity weights must be finite and non-negative")
    weight_sum = unique_weight + density_weight
    if weight_sum <= 0:
        raise ValueError("at least one complexity weight must be positive")
    return (unique_weight * unique_term_score + density_weight * term_density_score) / weight_sum


def material_complexity_from_counts(
    *,
    unique_terms: int,
    term_occurrences: int,
    word_count: int,
    unique_term_cap: float,
    term_density_cap: float,
    unique_weight: float = 0.4,
    density_weight: float = 0.6,
    per_words: float = 1000.0,
) -> float:
    """нормализация для сырых метрик и вывод итоговой формулы сложности"""

    density = term_density(term_occurrences, word_count, per_words=per_words)
    return material_complexity(
        robust_log_normalize(unique_terms, unique_term_cap),
        robust_log_normalize(density, term_density_cap),
        unique_weight=unique_weight,
        density_weight=density_weight,
    )


def percentile_ranks(values: ArrayLike) -> NDArray[np.float64]:
    """возвращает ранки процентиля [0, 1]."""

    array = np.asarray(values, dtype=np.float64)
    if array.ndim != 1 or array.size == 0:
        raise ValueError("values must be a non-empty one-dimensional sequence")
    if not np.isfinite(array).all():
        raise ValueError("values must contain only finite values")

    order = np.argsort(array, kind="mergesort")
    sorted_values = array[order]
    _, first_indices, counts = np.unique(
        sorted_values,
        return_index=True,
        return_counts=True,
    )
    sorted_ranks = np.empty(array.size, dtype=np.float64)
    for first_index, count in zip(first_indices, counts, strict=True):
        average_rank = first_index + (count + 1.0) / 2.0
        sorted_ranks[first_index : first_index + count] = average_rank / array.size

    ranks = np.empty_like(sorted_ranks)
    ranks[order] = sorted_ranks
    return ranks


def center_complexity_percentile(complexity_percentile: int | float) -> float:
    """центрирование сложности по процентилю (мы меняем диапазон с [0, 1] на [-1, 1])"""

    percentile = _check_probability(complexity_percentile, "complexity_percentile")
    return 2.0 * percentile - 1.0


def label_expertise(completed_course_complexities: Sequence[float]) -> tuple[float | None, int]:
    """для каждого тега возвращается сложность и кол-во завершённых курсов"""

    support = len(completed_course_complexities)
    if support == 0:
        return None, 0
    scores = np.asarray(completed_course_complexities, dtype=np.float64)
    if not np.isfinite(scores).all():
        raise ValueError("course complexities must be finite")
    if ((scores < 0) | (scores > 1)).any():
        raise ValueError("course complexities must be in [0, 1]")
    return float(scores.mean()), support


def expertise_thresholds(
    supported_expertise_scores: ArrayLike,
    *,
    beginner_quantile: float = 0.33,
    expert_quantile: float = 0.67,
) -> tuple[float, float]:
    """просчитывание низжних и верхник квантилей (границы начинающего и эксперта)"""

    beginner_quantile = _check_probability(beginner_quantile, "beginner_quantile")
    expert_quantile = _check_probability(expert_quantile, "expert_quantile")
    if beginner_quantile >= expert_quantile:
        raise ValueError("beginner_quantile must be smaller than expert_quantile")
    scores = np.asarray(supported_expertise_scores, dtype=np.float64)
    if scores.ndim != 1 or scores.size == 0 or not np.isfinite(scores).all():
        raise ValueError("supported_expertise_scores must be a finite non-empty sequence")
    if ((scores < 0) | (scores > 1)).any():
        raise ValueError("expertise scores must be in [0, 1]")
    beginner, expert = np.quantile(scores, [beginner_quantile, expert_quantile])
    return float(beginner), float(expert)


def expertise_flag(
    expertise_score: float | None,
    support: int,
    beginner_threshold: float,
    expert_threshold: float,
    *,
    min_support: int = 2,
) -> int:
    """пороговая функция для экспертизы"""

    if support < 0 or min_support <= 0:
        raise ValueError("support must be non-negative and min_support must be positive")
    beginner_threshold = _check_probability(beginner_threshold, "beginner_threshold")
    expert_threshold = _check_probability(expert_threshold, "expert_threshold")
    if beginner_threshold > expert_threshold:
        raise ValueError("beginner_threshold must not exceed expert_threshold")
    if expertise_score is None or support < min_support:
        return 0
    expertise_score = _check_probability(expertise_score, "expertise_score")
    if expertise_score <= beginner_threshold:
        return -1
    if expertise_score >= expert_threshold:
        return 1
    return 0


def label_type_weight(
    taxonomy_type: str,
    *,
    topic_weight: float = 2.0,
    tag_weight: float = 1.0,
    overrides: Mapping[str, float] | None = None,
) -> float:
    """вес для тегов. у топиков вес больше так как он объясняет основную тему материала, когда теги - подтемы"""

    weights = {"topic": float(topic_weight), "tag": float(tag_weight)}
    if overrides:
        weights.update({key: float(value) for key, value in overrides.items()})
    if taxonomy_type not in weights:
        raise ValueError(f"unknown taxonomy_type: {taxonomy_type!r}")
    weight = weights[taxonomy_type]
    if not isfinite(weight) or weight < 0:
        raise ValueError("label weights must be finite and non-negative")
    return weight


def material_expertise(
    label_flags: Sequence[int | float],
    label_weights: Sequence[int | float],
    *,
    default: float = 0.0,
) -> float:
    """считает уровень пользователя относительно мтериала"""

    flags = np.asarray(label_flags, dtype=np.float64)
    weights = np.asarray(label_weights, dtype=np.float64)
    if flags.ndim != 1 or weights.ndim != 1 or flags.size != weights.size:
        raise ValueError("label_flags and label_weights must be one-dimensional and equally sized")
    if flags.size == 0:
        return float(default)
    if not np.isfinite(flags).all() or ((flags < -1) | (flags > 1)).any():
        raise ValueError("label flags must be finite and in [-1, 1]")
    if not np.isfinite(weights).all() or (weights < 0).any():
        raise ValueError("label weights must be finite and non-negative")
    weight_sum = float(weights.sum())
    if weight_sum <= 0:
        return float(default)
    return float(np.dot(flags, weights) / weight_sum)


def difficulty_fit(user_material_expertise: float, complexity_percentile: float) -> float:
    """возвращает итоговы boost/penalty"""

    expertise = float(user_material_expertise)
    if not isfinite(expertise) or not -1.0 <= expertise <= 1.0:
        raise ValueError("user_material_expertise must be finite and in [-1, 1]")
    return expertise * center_complexity_percentile(complexity_percentile)


def apply_difficulty_fit(
    base_score: int | float,
    fit_score: int | float,
    *,
    difficulty_weight: float = 0.1,
) -> float:
    """просто добавляет текущей оценке boost/penalty по сложности с своим весом
    """

    base_score = float(base_score)
    fit_score = float(fit_score)
    difficulty_weight = float(difficulty_weight)
    if not all(isfinite(value) for value in (base_score, fit_score, difficulty_weight)):
        raise ValueError("score arguments must be finite")
    if not -1.0 <= fit_score <= 1.0:
        raise ValueError("fit_score must be in [-1, 1]")
    if difficulty_weight < 0:
        raise ValueError("difficulty_weight must be non-negative")
    return base_score + difficulty_weight * fit_score
