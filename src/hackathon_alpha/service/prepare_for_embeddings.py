import re

from ..contracts import CourseOutlineNode, Label, OutlinePoint
from ..model.embedding_model import get_embedding_model
from ..normalization_base import clean_text

PUNCT = re.compile(r"[,:;.!?…—](?=\s|$)")
MAX_TOKENS = 1024  # брать бы из докера

ALFA_RE = re.compile(r"alfa|альфа", re.IGNORECASE)
PROMO_LABELS = {"new", "популярное", "актуальное"}


def process_outline_points(points: list[OutlinePoint | CourseOutlineNode]):
    outline = []
    for point in points:
        part = []
        if point.title:
            part.append(f"Название пункта: {clean_text(point.title)}.")

        if getattr(point, "is_main", False):
            part.append("Основной пункт!")

        if point.text:
            part.append(f"Текст: {clean_text(point.text)}")

        outline.append(" ".join(part))
    return "\n".join(outline)


def _rollback_to_punctuation(text: str, end: int) -> str:
    last_end = 0

    for match in PUNCT.finditer(text):
        if match.end() > end:
            break
        last_end = match.end()

    return text[:last_end].rstrip()


def extract_title(items: list[Label], is_industry_label=False):
    if not items:
        return []

    titles = []

    if not is_industry_label:
        for item in items:
            if item.title:
                titles.append(item.title)
    else:
        for item in items:
            if not item.title or item.title.casefold() in PROMO_LABELS:
                continue

            titles.append("Альфа-Банк" if ALFA_RE.search(item.title) else item.title)
    return titles


def build_material_embedding_text(
    title: str,
    description: str | None,
    topics_and_tags: str | None,
    outline: str | None,
    subject_title: str | None,
    audience_labels: str | None,
    source_type: str,
    target_text: str | None,
    target_audience_text: str | None,
):
    """Сбор первичного, необрезанного (если нужно) emb_text"""
    parts = []
    if title:
        parts.append(f"Название: {title}.")
    if source_type:
        parts.append(f"Тип обьекта: {source_type}.")

    if target_text:
        parts.append(f"Результаты обучения: {target_text}")

    if target_audience_text:
        parts.append(f"Целевая аудитория: {target_audience_text}")

    if description:
        parts.append(f"Описание: {description}.")
    if subject_title:
        parts.append(f"Рубрика: {subject_title}.")
    if topics_and_tags:
        parts.append(f"Темы: {topics_and_tags}")
    if audience_labels:
        parts.append(f"Кому: {audience_labels}")
    if outline:
        parts.append(f"Разделы: {outline}.")

    embd_text = "\n\n".join(parts)

    return embd_text


def fit_embedding_texts(
    texts: list[str],
    tokenizer,
    max_tokens: int = MAX_TOKENS,
    
) -> list[tuple[str, bool]]:

    # tokenizer = get_embedding_model().embedding_model
    # я сделал отдельный доступ к токенизатору через поле класса
    if not texts:
        return []

    budget = max_tokens - tokenizer.num_special_tokens_to_add(pair=False)
    if budget < 1:
        raise ValueError("Лимит слишком мал")

    def tokenize(batch, special):
        return tokenizer(
            batch,
            add_special_tokens=special,
            padding=False,
            truncation=False,
            return_attention_mask=False,
            return_token_type_ids=False,
        )["input_ids"]

    result = [(text, False) for text in texts]
    pending = []

    # Один вызов токенизатора для всей порции.
    for index, ids in enumerate(tokenize(texts, False)):
        if len(ids) <= budget:
            continue

        prefix = tokenizer.decode(
            ids[:budget],
            skip_special_tokens=False,
            clean_up_tokenization_spaces=False,
        )
        shortened = _rollback_to_punctuation(texts[index], len(prefix))

        if not shortened:
            raise ValueError(f"Текст {index}: в лимите нет границы обрезки")

        result[index] = (shortened, True)
        pending.append(index)

    # Проверяем только сокращённые тексты, тоже пакетно.
    while pending:
        checked = tokenize(
            [result[index][0] for index in pending],
            True,
        )
        retry = []

        for index, ids in zip(pending, checked, strict=True):
            if len(ids) <= max_tokens:
                continue

            shortened = _rollback_to_punctuation(
                texts[index],
                len(result[index][0]) - 1,
            )
            if not shortened:
                raise ValueError(f"Текст {index}: в лимите нет границы обрезки")

            result[index] = (shortened, True)
            retry.append(index)

        pending = retry

    return result
