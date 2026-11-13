"""
Transforming entities to material
- during night recalculation to add new materials or update old ones with changes
- in database we filtered entites by max(created_at, modified_at), so we obtain only changed or new entities
"""

from hashlib import sha256

from ..contracts import ArticleSource, Material
from ..normalization_base import build_non_duplicate_text, clean_text
from .prepare_for_embeddings import (
    build_material_embedding_text,
    extract_title,
    fit_embedding_texts,
)

PREPARATION_VERSION = "qwen-q5-1-version"  # TODO сделать из докера


def article_to_dictionary(article: ArticleSource) -> dict:
    """Создание словаря из полей для Material, но с непроверенным embedding_text"""
    # создание описания
    description, desc_duplicates = build_non_duplicate_text(
        list([article.description, article.description_tag, article.card_description]), True
    )

    # название
    title, title_duplicates = build_non_duplicate_text(
        list(
            [
                article.title,
                article.title_tag,  # subject title пойдет как тема отдельно
                article.navigation_title,
            ]
        ),
        False,
    )

    # теги и топики
    topics = extract_title(article.topics)
    tags = extract_title(article.tags)
    topics_and_tags, tags_topics_duplicates = build_non_duplicate_text(
        topics + tags,
        isDescription=False,
    )
    clean_outline = "\n".join(clean_text(heading) for heading in article.outline if heading)
    # С опытом и без опыта
    audience_labels = ", ".join(extract_title(article.audience_labels))

    embedding_text = build_material_embedding_text(
        title=title,
        description=description,
        topics_and_tags=topics_and_tags,
        outline=clean_outline,
        subject_title=article.subject_title,
        audience_labels=audience_labels,
    )

    flags = dict(article.quality_flags)  # создаем копию
    flags["duplicates_description"] = desc_duplicates
    flags["duplicates_title"] = title_duplicates
    flags["tags_topics_duplicates"] = tags_topics_duplicates

    obj = {}
    obj["material_id"] = article.material_id
    obj["source_type"] = article.source_type
    obj["source_id"] = article.source_id
    obj["title"] = article.title
    obj["description"] = article.description
    obj["target_audience_text"] = clean_text(article.target_audience_text)
    obj["target_text"] = clean_text(article.target_text)
    obj["topics"] = article.topics
    obj["tags"] = article.tags
    obj["industry_labels"] = article.industry_labels
    obj["audience_labels"] = article.audience_labels
    obj["duration_minutes"] = article.duration_minutes
    obj["url"] = article.url
    obj["related_materials"] = article.related_materials
    obj["authors"] = article.authors
    obj["outline"] = article.outline
    obj["embedding_text"] = embedding_text
    obj["quality_flags"] = flags

    return obj


def transform_articles_to_material(articles: list[ArticleSource]) -> list[Material]:
    drafts = []
    texts = []

    for article in articles:
        draft = article_to_dictionary(article)
        drafts.append(draft)
        texts.append(draft["embedding_text"])

    fitted = fit_embedding_texts(texts)

    for draft, (text, shortened) in zip(drafts, fitted, strict=True):
        draft["embedding_text"] = text
        draft["text_hash"] = sha256(text.encode("utf-8")).hexdigest()
        draft["preparation_version"] = PREPARATION_VERSION

        flags = dict(draft.get("quality_flags", {}))
        flags["embedding_text_shortened"] = shortened
        draft["quality_flags"] = flags

    materials = [Material(**draft) for draft in drafts]
    return materials
