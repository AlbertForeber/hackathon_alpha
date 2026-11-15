import json
import re
from collections.abc import Iterable, Mapping, Sequence

from ..contracts import ContentBlock, CourseOutlineNode, Label, OutlinePoint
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
            return ""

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


def iter_podcast_and_webinar_block_text(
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
