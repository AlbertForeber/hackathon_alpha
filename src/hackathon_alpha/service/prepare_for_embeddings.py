import re

from ..contracts import Label
from ..model.embbedding_model import get_embedding_model

PUNCT = re.compile(r"[,:;.!?…—](?=\s|$)")
MAX_TOKENS = 32768  # брать бы из докера


def _rollback_to_punctuation(text: str, end: int) -> str:
    last_end = 0

    for match in PUNCT.finditer(text):
        if match.end() > end:
            break
        last_end = match.end()

    return text[:last_end].rstrip()


def extract_title(items: list[Label]):
    if not items:
        return []

    titles = []

    for item in items:
        titles.append(item.title)
    return titles


def build_material_embedding_text(
    title: str,
    description: str | None,
    topics_and_tags: str | None,
    outline: str | None,
    subject_title: str | None,
    audience_labels: str | None,
):
    """Сбор первичного, необрезанного (если нужно) emb_text"""
    parts = []
    if title:
        parts.append(f"Название: {title}.")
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
    max_tokens: int = MAX_TOKENS,
) -> list[tuple[str, bool]]:

    tokenizer = get_embedding_model().embedding_model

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
