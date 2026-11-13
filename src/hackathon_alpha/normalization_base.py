import html
import math
import re
import unicodedata

from bs4 import BeautifulSoup  # для парсинга HTML
from rapidfuzz import fuzz

TEXT_FIELDS = [
    "title",
    "navigation_title",
    "title_tag",
    "description",
    "card_description",
    "description_ext",
    "description_tag",
    "target_audience_text",
    "target_text",
    "subject_title",
    "document_type_title",
    "topics",
    "tags",
    "industry_labels",
    "industries",
    "audience_labels",
    "authors",
    "experts",
    "outline",
    "content_blocks",
    "legacy_content_raw",
    "calculator_metadata",
]

JSON_TEXT_KEYS = {
    "title",
    "name",
    "text",
    "html",
    "description",
    "description_ext",
    "position",
    "company",
    "letter",
}

TITLE_FUZZY_DEDUP_FIELDS = {
    "navigation_title",
    "title_tag",
    "title",
    "subject_title",
    "document_type_title",
}
# "target_audience_text", "target_text",

DESC_FUZZY_DEDUP_FIELDS = {
    "description",
    "card_description",
    "description_ext",
    "description_tag",
}


HTML_TAG_RE = re.compile(r"<[^>]+>")
SPACE_RE = re.compile(r"[ \t\r\f\v]+")
CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
INVISIBLE_CHARS_RE = re.compile(r"[\u00ad\u200b-\u200f\u202a-\u202e\u2060\ufeff]")
DATA_URI_RE = re.compile(r"data:[^;\s]+;base64,[a-z0-9+/=]+", re.IGNORECASE)
LONG_TOKEN_RE = re.compile(r"\S{200,}")


def is_missing_value(value):
    """Поддерживает None и обычный float('nan') без pandas."""
    return value is None or (isinstance(value, float) and math.isnan(value))


def normalize_plain_text(value):
    """Очищает пробелы, управляющие и невидимые символы."""
    if is_missing_value(value):
        return ""

    value = unicodedata.normalize("NFKC", html.unescape(str(value)))
    value = value.replace("\u00a0", " ")
    value = INVISIBLE_CHARS_RE.sub("", value)
    value = DATA_URI_RE.sub(" ", value)
    value = LONG_TOKEN_RE.sub(" ", value)
    value = CONTROL_RE.sub(" ", value)

    lines = []
    for line in value.splitlines():
        line = SPACE_RE.sub(" ", line).strip()
        if line:
            lines.append(line)

    return "\n".join(lines).strip()


def html_to_text(value):
    """Извлекает видимый текст, удаляя script/style/noscript/svg"""
    if is_missing_value(value):
        return ""

    source = html.unescape(str(value))
    if not source.strip():
        return ""

    soup = BeautifulSoup(source, "html.parser")
    for tag in soup(["script", "style", "noscript", "svg"]):
        tag.decompose()
    return normalize_plain_text(soup.get_text("\n"))


def clean_text(value):
    """Единая точка входа для обычного текста и HTML"""
    if is_missing_value(value):
        return ""

    raw = str(value).strip()
    if not raw:
        return ""

    if "<" in raw and ">" in raw:
        return html_to_text(raw)
    return normalize_plain_text(raw)


def normalize_for_comparison(text):
    """Нормализация для сравнения; исходный текст не изменяется"""
    text = clean_text(text)
    text = text.lower().replace("ё", "е")
    text = HTML_TAG_RE.sub(" ", text)
    text = re.sub(r"[^\w\s-]", " ", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def split_text_units(text):
    """Разделение текста по предложениям и переносам строк"""
    text = clean_text(text)
    text = re.sub(r"\r\n?", "\n", text)
    text = re.sub(r"[ \t]+", " ", text)
    units = re.split(r"(?<=[.!?…])\s+|\n+", text)
    return [unit.strip() for unit in units if unit.strip()]


def duplicate_match(candidate, reference, token_set_threshold=97, token_sort_threshold=90):
    """
    Проверяет, дублирует ли candidate из второго текста reference
    из первого, приоритетного текста.
    """
    candidate_normalized = normalize_for_comparison(candidate)
    reference_normalized = normalize_for_comparison(reference)

    scores = {
        "token_set_ratio": 0.0,
        "token_sort_ratio": 0.0,
    }

    if not candidate_normalized or not reference_normalized:
        return False, scores

    # Точные дубли удаляются независимо от длины.
    if candidate_normalized == reference_normalized:
        scores["token_set_ratio"] = 100.0
        scores["token_sort_ratio"] = 100.0
        return True, scores

    candidate_tokens = candidate_normalized.split()
    reference_tokens = reference_normalized.split()

    # Для коротких фраз fuzzy-сравнение слишком нестабильно.
    if min(len(candidate_tokens), len(reference_tokens)) < 4:
        return False, scores

    # Если нижний фрагмент заметно длиннее, он может содержать
    # новую информацию, поэтому целиком его не удаляем.
    if len(candidate_normalized) > len(reference_normalized) * 1.25:
        return False, scores

    set_score = fuzz.token_set_ratio(candidate_normalized, reference_normalized)
    sort_score = fuzz.token_sort_ratio(candidate_normalized, reference_normalized)
    scores["token_set_ratio"] = set_score
    scores["token_sort_ratio"] = sort_score

    candidate_is_subset = set(candidate_tokens).issubset(set(reference_tokens))
    is_duplicate = set_score >= token_set_threshold and (
        sort_score >= token_sort_threshold or candidate_is_subset
    )
    return is_duplicate, scores


def remove_duplicates_from_second(
    text_1,
    text_2,
    token_set_threshold=97,
    token_sort_threshold=90,
):

    priority_units = split_text_units(text_1)
    second_units = split_text_units(text_2)

    accepted_units = list(priority_units)
    result = []
    removed = []

    for candidate in second_units:
        best_match = None

        for reference in accepted_units:
            is_duplicate, scores = duplicate_match(
                candidate=candidate,
                reference=reference,
                token_set_threshold=token_set_threshold,
                token_sort_threshold=token_sort_threshold,
            )

            if is_duplicate:
                match = {
                    "removed_text": candidate,
                    "duplicate_of": reference,
                    **scores,
                }
                if best_match is None or match["token_set_ratio"] > best_match["token_set_ratio"]:
                    best_match = match

        if best_match is not None:
            removed.append(best_match)
        else:
            result.append(candidate)
            accepted_units.append(candidate)

    return "\n".join(result), removed


def extract_json_text(value: dict | str, fields):
    """Для Params из таблицы типа Embd, необходимо для нахождений полей,
      чтобы составить единый, без дубликатов текст
    - например для title, description"""
    if is_missing_value(value):
        return ""
    if isinstance(value, list):
        return " ".join(filter(None, (extract_json_text(item, fields) for item in value)))

    if isinstance(value, dict):
        parts = []
        for key, nested_value in value.items():
            if key in fields:
                parts.append(extract_json_text(nested_value, fields))
        return " ".join(filter(None, parts))

    return clean_text(value)


# def value_from_material(row, field_name):
#     value = getattr(row, field_name, None)
#     if not is_missing_value(value):
#         return value
#     return None


def build_non_duplicate_text(info: list, isDescription: bool) -> tuple[str, bool]:
    """Функция для удаления дубликатов и создания единого представления
    - например для title, description
    """
    accepted_text = ""
    accepted_keys = set()
    parts = []
    removed_check = False

    fields = DESC_FUZZY_DEDUP_FIELDS if isDescription else TITLE_FUZZY_DEDUP_FIELDS

    for value in info:
        if isinstance(value, (dict, list)):
            part = extract_json_text(value, fields)
        else:
            part = clean_text(value)

        if not part:
            continue

        comparison_key = normalize_for_comparison(part)
        # возвращает текст и храним его как ключ, чтобы не было дубликатов
        if not comparison_key:
            continue
        if comparison_key in accepted_keys:
            removed_check = True
            continue

        if accepted_text:
            part, removed = remove_duplicates_from_second(accepted_text, part)

            if removed:
                removed_check = True
            if not part:
                continue

            comparison_key = normalize_for_comparison(part)

        parts.append(part)
        accepted_keys.add(comparison_key)
        accepted_text = "\n".join(parts)

    return (accepted_text, removed_check)


# def build_material_text(row):
#     accepted_text = ""
#     accepted_keys = set()
#     parts = []

#     for field_name in TEXT_FIELDS:
#         value = value_from_material(row, field_name)
#         if isinstance(value, (list, dict)):
#             part = extract_json_text(value)
#         else:
#             part = clean_text(value)
#         if not part:
#             continue

#         comparison_key = normalize_for_comparison(part)
#         if not comparison_key or comparison_key in accepted_keys:
#             continue

#         if field_name in FUZZY_DEDUP_FIELDS and accepted_text:
#             part, removed = remove_duplicates_from_second(accepted_text, part)
#             if not part:
#                 continue
#             comparison_key = normalize_for_comparison(part)

#         parts.append(part)
#         accepted_keys.add(comparison_key)
#         accepted_text = "\n".join(parts)

#     return accepted_text
