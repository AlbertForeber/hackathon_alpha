import re
import unicodedata

from ..contracts import Material

TITLE_ALIASES = {
    "Маркeтплейсы": "Маркетплейсы",  # латинская e
    "Постановка целeй": "Постановка целей",
    "Прoдажи": "Продажи",  # латинская o
}


def explanation_template(crossed_labels_name, unique_labels_name):
    if len(crossed_labels_name) == 0 and len(unique_labels_name) == 0:
        return ""
    elif len(unique_labels_name) == 0:
        return (
            f"Мы рекомендуем данный материал из-за совпавших тем: {', '.join(crossed_labels_name)}"
        )
    elif len(crossed_labels_name) == 0:
        return (
            f"В данном материале найдёте теорию по следующим темам {', '.join(unique_labels_name)}"
        )
    else:
        return f"Мы рекомендуем данный материал из-за совпавших тем: {', '.join(crossed_labels_name)}. Также в данном материале вы найдёте следующие темы: {', '.join(unique_labels_name)}"


def clean_label_title(value):
    text = unicodedata.normalize("NFKC", value or "")
    text = re.sub(r"[\u200b\ufeff]", "", text)  # невидимые символы
    text = re.sub(r"\s+", " ", text).strip()  # пробелы, табуляции, переносы

    return TITLE_ALIASES.get(text, text)


def explanation_label_generation(materials: list[Material], top_k=3):
    res = []
    crossed_labels_all = {
        title
        for material in materials[:top_k]
        for label in [*material.tags, *material.topics]
        if (title := clean_label_title(label.title))
    }
    for material in materials:
        unique_labels = []
        crossed_labels = []
        for topic in material.topics:
            title = clean_label_title(topic.title)
            if not title:
                continue
            if title not in crossed_labels_all:
                unique_labels.append(title)
            else:
                crossed_labels.append(title)
        for tag in material.tags:
            title = clean_label_title(tag.title)
            if not title:
                continue
            if title not in crossed_labels_all:
                unique_labels.append(title)
            else:
                crossed_labels.append(title)
        crossed_labels = list(
            dict.fromkeys(crossed_labels)
        )  # у нас есть совпадения по названию тегов и топиков
        unique_labels = list(dict.fromkeys(unique_labels))
        res.append((material, explanation_template(crossed_labels, unique_labels)))
    return res
