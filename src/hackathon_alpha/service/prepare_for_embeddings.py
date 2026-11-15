import json
import re
from collections.abc import Iterable, Mapping, Sequence

from ..contracts import ContentBlock, CourseOutlineNode, Label, OutlinePoint, SourceRef
from ..normalization_base import clean_text
from .client import main_system_client

PUNCT = re.compile(r"[,:;.!?…—](?=\s|$)")
MAX_TOKENS = 1024  # брать бы из докера

ALFA_RE = re.compile(r"alfa|альфа", re.IGNORECASE)
PROMO_LABELS = {"new", "популярное", "актуальное"}
FragmentBlock = ContentBlock | OutlinePoint | CourseOutlineNode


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


# TODO не нужен
# def _rollback_to_punctuation(text: str, end: int) -> str:
#     last_end = 0

#     for match in PUNCT.finditer(text):
#         if match.end() > end:
#             break
#         last_end = match.end()

#     return text[:last_end].rstrip()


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


# TODO не нуджен
# def fit_embedding_texts(
#     texts: list[str],
#     tokenizer,
#     max_tokens: int = MAX_TOKENS,
# ) -> list[tuple[str, bool]]:

#     # tokenizer = get_embedding_model().embedding_model
#     # я сделал отдельный доступ к токенизатору через поле класса
#     if not texts:
#         return []

#     budget = max_tokens - tokenizer.num_special_tokens_to_add(pair=False)
#     if budget < 1:
#         raise ValueError("Лимит слишком мал")

#     def tokenize(batch, special):
#         return tokenizer(
#             batch,
#             add_special_tokens=special,
#             padding=False,
#             truncation=False,
#             return_attention_mask=False,
#             return_token_type_ids=False,
#         )["input_ids"]

#     result = [(text, False) for text in texts]
#     pending = []

#     # Один вызов токенизатора для всей порции.
#     for index, ids in enumerate(tokenize(texts, False)):
#         if len(ids) <= budget:
#             continue

#         prefix = tokenizer.decode(
#             ids[:budget],
#             skip_special_tokens=False,
#             clean_up_tokenization_spaces=False,
#         )
#         shortened = _rollback_to_punctuation(texts[index], len(prefix))

#         if not shortened:
#             raise ValueError(f"Текст {index}: в лимите нет границы обрезки")

#         result[index] = (shortened, True)
#         pending.append(index)

#     # Проверяем только сокращённые тексты, тоже пакетно.
#     while pending:
#         checked = tokenize(
#             [result[index][0] for index in pending],
#             True,
#         )
#         retry = []

#         for index, ids in zip(pending, checked, strict=True):
#             if len(ids) <= max_tokens:
#                 continue

#             shortened = _rollback_to_punctuation(
#                 texts[index],
#                 len(result[index][0]) - 1,
#             )
#             if not shortened:
#                 raise ValueError(f"Текст {index}: в лимите нет границы обрезки")

#             result[index] = (shortened, True)
#             retry.append(index)

#         pending = retry

#     return result


## fragments

# TODO убрать
# def build_fragment_embedding_text(
#     texts: Iterable[tuple[str, ContentBlock|OutlinePoint| CourseOutlineNode]],
#     tokenizer,
#     max_tokens = MAX_TOKENS
# )-> list[dict]:
#     def fits(text: str)->bool:
#         ids = tokenizer.encode(
#             text, add_special_tokens = True,
#             truncation=False
#         )
#         return len(ids)<=max_tokens

#     fragments = []
#     cur = ""
#     cur_refs: list[SourceRef] = []
#     order = 0

#     for block_text, block in texts:
#         block_text = block_text.strip()

#         if not block_text:
#             continue

#         candidate = (cur + "\n" + block_text if cur else block_text)

#         if fits(candidate):
#             cur = candidate
#             cur_refs.extend(block.source_refs)
#             continue

#         if cur:
#             fragments.append({
#                 "text": cur,
#                 "source_refs": cur_refs.copy(),
#                 "fragment_order": order,
#             })
#             order+=1
#             cur = ""
#             cur_refs = []

#         if not fits(block_text):
#             block_text, _ = fit_embedding_texts(
#                 [block_text],
#                 tokenizer=tokenizer,
#                 max_tokens=max_tokens,
#             )[0]

#         cur = block_text
#         cur_refs = list(block.source_refs)


#     if cur:
#         fragments.append({
#             "text": cur,
#             "source_refs": cur_refs.copy(),
#             "fragment_order":order
#         })


#     return fragments


# если все то, то удалить TODO
async def build_fragment_embedding_text(
    texts: Iterable[tuple[str, ContentBlock | OutlinePoint | CourseOutlineNode]],
) -> list[dict]:
    # 1) локальная предобработка — индексы стабильны относительно этого списка
    cleaned: list[tuple[str, object]] = []
    for block_text, block in texts:
        block_text = block_text.strip()
        if not block_text:
            continue
        cleaned.append((block_text, block))

    if not cleaned:
        return []

    # 2) один RPC — вся токенизация, группировка и обрезка
    plan = await main_system_client.build_plan(block_texts=[t for t, _ in cleaned])

    # 3) восстановление source_refs по индексам
    fragments = []
    for order, frag in enumerate(plan):
        refs: list[SourceRef] = []
        for idx in frag["block_indexes"]:
            refs.extend(cleaned[idx][1].source_refs)
        fragments.append(
            {
                "text": frag["text"],
                "source_refs": refs,
                "fragment_order": order,
            }
        )
    return fragments


# если все ок, то это оставить
async def build_fragment_embedding_text_bacth(
    texts: Mapping[str, list[str]], blocks: Mapping[str, Sequence[FragmentBlock]]
) -> dict[str, list[dict]]:

    if texts.keys() != blocks.keys():
        raise ValueError("Не совпали material_id текстов и блоков")
    result = {}
    payload = {}
    for material_id, material_texts in texts.items():
        result[material_id] = []

        if len(material_texts) != len(blocks[material_id]):
            raise ValueError(f"{material_id}: не совпало количество текстов и блоков")

        if material_texts:
            payload[material_id] = material_texts

    if not payload:
        return result

    plan = await main_system_client.build_plans(payload)
    if plan.keys() != payload.keys():
        raise ValueError("Эмбеддер вернул другой набор material_id")

    # 3) восстановление source_refs по индексам
    for material_id, plan in plan.items():
        material_blocks = blocks[material_id]

        for order, frag in enumerate(plan):
            refs = [
                ref for idx in frag["block_indexes"] for ref in material_blocks[idx].source_refs
            ]
            result[material_id].append(
                {"text": frag["text"], "source_refs": refs, "fragment_order": order}
            )

    return result


def process_params_json(params: str | None, type_raw: int) -> str:

    if not params or not params.strip():
        return ""

    info = json.loads(params)

    if not isinstance(info, dict):
        raise ValueError("Params должен содержать JSON-объект")

    # для карточке с ссылками на другие материалы
    if type_raw == 0 and (info.get("hasSidebar") or info.get("link")):
        return ""

    parts = []

    def add_field(label: str, value):
        if not isinstance(value, str):
            return

        text = clean_text(value)
        if text:
            parts.append(f"{label}: {text}")

    add_field("Название", info.get("title"))
    add_field("Описание", info.get("description"))

    items = info.get("items")
    if isinstance(items, list):
        item_texts = []

        for item in items:
            if isinstance(item, str):
                text = clean_text(item)

            elif isinstance(item, dict):
                text = "\n".join(
                    clean_text(item[key])
                    for key in ("title", "description", "text")
                    if isinstance(item.get(key), str)
                )

            else:
                continue

            if text:
                item_texts.append(f"- {text}")

        if item_texts:
            parts.append("Список:\n" + "\n".join(item_texts))

    add_field("Файл", info.get("fileName"))
    add_field("Текст", info.get("text"))

    add_field("Подпись", info.get("alt"))

    images = info.get("images")
    if isinstance(images, list):
        image_texts = []

        for image in images:
            if not isinstance(image, dict):
                continue

            alt = image.get("alt")
            if not isinstance(alt, str):
                continue

            text = clean_text(alt)
            if text:
                image_texts.append(f"- {text}")

        if image_texts:
            parts.append("Подписи фото:\n" + "\n".join(image_texts))

    return "\n".join(parts)


def iter_webinar_block_text(
    blocks: Iterable[OutlinePoint],
) -> tuple[list[str], list[OutlinePoint]]:
    texts = []
    selected_blocks = []

    for block in blocks:
        title = clean_text(block.title)
        text = clean_text(block.text)

        if not title and not text:
            continue

        parts = []

        if title:
            parts.append(f"Подтема: {title}")

        if block.is_main:
            parts.append("Основная тема.")

        if text:
            parts.append(f"Описание подтемы: {text}")

        texts.append("\n".join(parts))
        selected_blocks.append(block)

    return texts, selected_blocks


def iter_podcast_block_text(
    blocks: Iterable[OutlinePoint],
) -> tuple[list[str], list[OutlinePoint]]:
    texts = []
    selected_blocks = []

    for block in blocks:
        title = clean_text(block.title)
        text = clean_text(block.text)

        if not title and not text:
            continue

        parts = []

        if title:
            parts.append(f"Подтема: {title}.")
        if block.is_main:
            parts.append("Основная тема!")
        if text:
            parts.append(f"Описание: {text}")

        texts.append("\n".join(parts))
        selected_blocks.append(block)

    return texts, selected_blocks


def iter_course_block_text(
    blocks: Iterable[CourseOutlineNode],
) -> tuple[list[str], list[CourseOutlineNode]]:
    """CourseLessonBindings используется для создания фрагментов курса"""
    texts = []
    selected_blocks = []

    for block in blocks:
        part = []
        if block.title:
            part.append(f"Подтема: {block.title}.")
        if block.text:
            part.append(f"Описание: {block.text}.")

        if block.is_closed:
            part.append("Недоступен всем.")
        else:
            part.append("Открытый урок.")

        mini_parts_from_lessons = []
        for mini_block in block.content_blocks:
            if mini_block.html:
                mini_parts_from_lessons.append(clean_text(mini_block.html))
            if mini_block.params_raw:
                mini_parts_from_lessons.append(
                    process_params_json(mini_block.params_raw, mini_block.type_raw)
                )
        if mini_parts_from_lessons:
            part.append("Части: ")
            part.append(" ".join(mini_parts_from_lessons))

        if part:
            texts.append(" ".join(part))
            selected_blocks.append(block)
    return texts, selected_blocks


def iter_conten_blocks_block_text(
    blocks: Iterable[ContentBlock],
) -> tuple[list[str], list[ContentBlock]]:
    texts = []
    selected_blocks = []

    for block in blocks:
        html_text = clean_text(block.html)
        params_text = process_params_json(
            block.params_raw,
            block.type_raw,
        )
        if not html_text and not params_text:
            continue

        full_text = " ".join(part for part in (html_text, params_text) if part)

        if full_text.strip():
            texts.append(" ".join(part for part in (html_text, params_text) if part))
            selected_blocks.append(block)
    return texts, selected_blocks


### material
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
