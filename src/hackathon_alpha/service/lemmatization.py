import re
from collections import Counter
from collections.abc import Iterable, Mapping
from functools import lru_cache
from math import isfinite
from pathlib import Path

import pyarrow.parquet as pq
import pymorphy3

from hackathon_alpha.normalization_base import clean_text

from ..utils.personalization_formulas import (
    material_complexity,
    term_density,
    term_occurrence_count,
    unique_term_count,
)

GLOSSARY_PATH = str(Path(__file__).resolve().parents[1] / "files" / "glossary.parquet")


CONST_U: float = 16.00  # TODO docker
CONST_D: float = 39.672  # TODO docker


WORD = re.compile(r"[a-zа-яё0-9]+(?:-[a-zа-яё0-9]+)*", re.I)
END = object()


class TermCounter:
    def __init__(self, titles: Iterable[str]):
        self.morph = pymorphy3.MorphAnalyzer()

        self.lemma = lru_cache(maxsize=20_000)(self._lemma)
        self.index = {}

        for title in titles:
            term = tuple(self._words(clean_text(title)))
            if not term:
                continue
            node = self.index
            for word in term:
                node = node.setdefault(word, {})
            node[END] = " ".join(term)

    def _lemma(self, word: str) -> str:
        return self.morph.parse(word)[0].normal_form.replace("ё", "е")

    def _words(self, text: str | None) -> list[str]:
        text = clean_text(text).casefold().replace("ё", "е")
        return [self.lemma(word) for word in WORD.findall(text)]

    def measure(self, parts: Iterable[str | None]) -> dict:
        term_counts: Counter[str] = Counter()
        word_count = 0

        for part in parts:
            if not part:
                continue

            words = self._words(part)
            word_count += len(words)

            for start in range(len(words)):
                node = self.index
                for position in range(start, len(words)):
                    node = node.get(words[position])

                    if node is None:
                        break

                    if END in node:
                        term_counts[node[END]] += 1

        occurrences = term_occurrence_count(term_counts)
        unique = unique_term_count(term_counts)

        return {
            "O": occurrences,
            "U": unique,
            "D": term_density(occurrences, word_count),
        }


# создаем дерево, терминов немного, можно хранить в памяти
@lru_cache(maxsize=1)
def get_term_counter(glossary_path: str = GLOSSARY_PATH) -> TermCounter:
    names = pq.read_table(
        glossary_path,
        columns=["name"],
    )["name"].to_pylist()

    return TermCounter(names)


def normalize_feature(value: int | float, constant: float) -> float:
    """R(x) = min((1+x)/(1+ CONST),1)."""
    if constant is None:
        raise ValueError("Lemmatization| normalize_feature - Нужно задать константу нормализации")

    value = float(value)
    constant = float(constant)

    if not isfinite(value) or value < 0:
        raise ValueError(
            "Lemmatization| normalize_feature - Значение признака должно быть конечным и неотрицательны"
        )
    if not isfinite(constant) or constant < 0:
        raise ValueError(
            "Lemmatization| normalize_feature - Константа должна быть конечной и неотрицательной"
        )

    return min((1.0 + value) / (1.0 + constant), 1.0)


def calculate_complexity(
    features: Mapping[str, int | float],
) -> float | None:

    return material_complexity(
        unique_term_score=normalize_feature(features["U"], CONST_U),
        term_density_score=normalize_feature(features["D"], CONST_D),
        unique_weight=0.4,
        density_weight=0.6,
    )
