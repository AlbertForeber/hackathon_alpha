import re

from transformers import PreTrainedTokenizerBase

PUNCT = re.compile(r"[,:;.!?…—](?=\s|$)")


def _rollback_to_punctuation(text: str, end: int) -> str:
    last_end = 0

    for match in PUNCT.finditer(text):
        if match.end() > end:
            break
        last_end = match.end()

    return text[:last_end].rstrip()


def fit_embedding_texts(
    texts: list[str], tokenizer: PreTrainedTokenizerBase, max_tokens: int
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
