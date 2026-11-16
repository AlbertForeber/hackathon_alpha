"""
Transforming entities to material
- during night recalculation to add new materials or update old ones with changes
- in database we filtered entites by max(created_at, modified_at), so we obtain only changed or new entities
"""

from hashlib import sha256
from itertools import chain

from hackathon_alpha.const import SourceTypeEnum

from ..contracts import (
    ArticleSource,
    CalculatorSource,
    CourseSource,
    DocumentSource,
    GlossarySource,
    Material,
    MaterialFragment,
    OutlinePoint,
    PodcastSource,
    SourceEntity,
    SourceType,
    WebinarSource,
)
from ..normalization_base import build_non_duplicate_text, clean_text
from .client import main_system_client
from .lemmatization import calculate_complexity, get_term_counter
from .prepare_for_embeddings import (
    build_fragment_embedding_text_bacth,
    # build_fragment_embedding_text,
    build_material_embedding_text,
    extract_title,
    iter_conten_blocks_block_text,
    iter_course_block_text,
    iter_podcast_and_webinar_block_text,
    process_outline_points,
)

PREPARATION_VERSION = "qwen-q5-1-version"  # TODO сделать из докера
EMBEDDING_MODEL = "model"  # TODO docker


#### for all
def create_materials(
    drafts: list,
    fitted: list,
    material_hashes: dict[str, str],
    targets_by_id: dict[str, Material | dict] | None = None,
) -> tuple[list[Material], list[dict]]:

    embed_materials = []
    simple_update_materials = []

    for draft, (text, shortened) in zip(drafts, fitted, strict=True):
        text_hashed = sha256(text.encode("utf-8")).hexdigest()

        draft["embedding_text"] = text
        draft["text_hash"] = text_hashed
        draft["preparation_version"] = PREPARATION_VERSION

        flags = dict(draft.get("quality_flags", {}))
        # shortened флаг
        flags["embedding_text_shortened"] = shortened
        draft["quality_flags"] = flags

        if text_hashed == material_hashes.get(draft["material_id"]):
            target = Material(**draft).model_dump(
                mode="json",
                exclude={
                    "embedding",
                    "embedding_model",
                    "complexity_score",
                },
            )
            simple_update_materials.append(target)
        else:
            target = Material(**draft)
            embed_materials.append(target)

        if targets_by_id is not None:
            targets_by_id[draft["material_id"]] = target

    return (embed_materials, simple_update_materials)


def create_fragments(
    drafts_fragments: dict, fragment_hashes
) -> tuple[list[MaterialFragment], list[dict], list[tuple[str, int]]]:

    res_fragments = []
    del_fragments = []
    simple_update_fragments = []

    # функция добавления всех фрагментов, если новый материал
    def add_all_frags(adding_fragments, material_id: str):

        for frag in adding_fragments:
            text_hashed = sha256(frag["text"].encode("utf-8")).hexdigest()

            frag["material_id"] = material_id
            frag["preparation_version"] = PREPARATION_VERSION
            frag["embedding_model"] = EMBEDDING_MODEL
            frag["text_hash"] = text_hashed

            res_fragments.append(MaterialFragment(**frag))

    for material_id, fragments in drafts_fragments.items():
        # новый материал
        if material_id not in fragment_hashes:
            add_all_frags(fragments, material_id)
            continue

        # проверка кого удалить
        old_hashes = fragment_hashes.get(material_id, {})
        current_count = len(fragments)

        del_fragments.extend(
            (material_id, old_order) for old_order in old_hashes if old_order >= current_count
        )

        for frag in fragments:
            text_hashed = sha256(frag["text"].encode("utf-8")).hexdigest()

            frag["material_id"] = material_id
            frag["preparation_version"] = PREPARATION_VERSION
            frag["embedding_model"] = EMBEDDING_MODEL
            frag["text_hash"] = text_hashed

            fragment = MaterialFragment(**frag)
            old_hash = fragment_hashes.get(material_id, {}).get(frag["fragment_order"])

            if text_hashed == old_hash:
                simple_update_fragments.append(
                    fragment.model_dump(
                        include={
                            "material_id",
                            "fragment_order",
                            "source_refs",
                            "preparation_version",
                        },
                        mode="json",
                    )
                )
            else:
                res_fragments.append(fragment)

    return (
        res_fragments,
        simple_update_fragments,
        del_fragments,
    )


### Article-------------------------------------------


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
    industry_lables = extract_title(article.industry_labels, is_industry_label=True)
    topics = extract_title(article.topics)
    tags = extract_title(article.tags)
    topics_and_tags, tags_topics_duplicates = build_non_duplicate_text(
        topics + tags + industry_lables,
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
        source_type=article.source_type,
        target_audience_text=clean_text(article.target_audience_text) or None,
        target_text=clean_text(article.target_text) or None,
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
    obj["outline"] = [
        OutlinePoint(title=heading, sort_order=index)
        for index, heading in enumerate(article.outline)
    ]

    obj["embedding_text"] = embedding_text
    obj["quality_flags"] = flags

    return obj


async def transform_any(
    source_type: SourceType,
    entities: list[SourceEntity],
    material_hashes: dict[str, str],
    fragment_hashes: dict[str, dict[int, str]],
):
    match source_type:
        case SourceTypeEnum.ARTICLES:
            return await transform_articles_to_material(entities, material_hashes, fragment_hashes)
        case SourceTypeEnum.DOCUMENTS:
            return await transform_documents_to_material(entities, material_hashes, fragment_hashes)
        case SourceTypeEnum.GLOSSARIES:
            return await transform_glossary_to_material(entities, material_hashes, fragment_hashes)
        case SourceTypeEnum.COURSES:
            return await transform_course_to_material(entities, material_hashes, fragment_hashes)
        case SourceTypeEnum.CALCULATORS:
            return await transform_calculator_to_material(
                entities, material_hashes, fragment_hashes
            )
        case SourceTypeEnum.WEBINARS:
            return await transform_webinars_to_material(entities, material_hashes, fragment_hashes)
        case SourceTypeEnum.PODCASTS:
            return await transform_podcasts_to_material(entities, material_hashes, fragment_hashes)


async def transform_articles_to_material(
    articles: list[ArticleSource],
    material_hashes: dict[str, str],
    fragment_hashes: dict[str, dict[int, str]],
) -> tuple[
    list[Material],
    list[dict],
    list[MaterialFragment],
    list[dict],
    list[tuple[str, int]],
]:
    drafts = []
    texts = []

    possible_fragments_texts = {}
    possible_fragmnets_blocks = {}

    targets_by_id = {}

    for article in articles:
        draft = article_to_dictionary(article)
        drafts.append(draft)
        texts.append(draft["embedding_text"])

        (
            possible_fragments_texts[draft["material_id"]],
            possible_fragmnets_blocks[draft["material_id"]],
        ) = iter_conten_blocks_block_text(article.content_blocks)

    fitted = await main_system_client.fit_texts(texts)
    drafts_fragments = await build_fragment_embedding_text_bacth(
        possible_fragments_texts, possible_fragmnets_blocks
    )

    # обновляем материалы, и делим на те, которым надо эмббединг изменить,
    #  и у кого простые изменения, не повлиявшие на text_hash
    embed_materials, simple_update_materials = create_materials(
        drafts, fitted, material_hashes, targets_by_id=targets_by_id
    )

    # изменения фрагментов, на удаляемые и изменяемые
    res_fragments, simple_update_fragments, del_fragments = create_fragments(
        drafts_fragments, fragment_hashes
    )

    if del_fragments or embed_materials or res_fragments:
        changed_ids = {m.material_id for m in embed_materials}
        changed_ids.update(f.material_id for f in res_fragments)
        changed_ids.update(mid for mid, _ in del_fragments)

        counter = get_term_counter()

        for material_id in changed_ids:
            target = targets_by_id[material_id]

            if isinstance(target, dict):
                title = target.get("title")
                description = target.get("description")
            else:
                title = target.title
                description = target.description

            parts = chain(
                (clean_text(title), clean_text(description)),
                possible_fragments_texts[material_id],
            )

            features = counter.measure(parts)
            score = calculate_complexity(features)

            if isinstance(target, dict):
                target["complexity_score"] = score
            else:
                target.complexity_score = score

    return (
        embed_materials,
        simple_update_materials,
        res_fragments,
        simple_update_fragments,
        del_fragments,
    )


### WEBINAR--------------------------------------------------------
def webinar_to_dictionary(webinar: WebinarSource) -> dict:

    description, desc_duplicates = build_non_duplicate_text(
        list([webinar.description, webinar.description_ext, webinar.description_tag]), True
    )

    title, title_duplicates = build_non_duplicate_text(
        list([webinar.title, webinar.title_tag, webinar.navigation_title]),
        False,
    )

    industry_lables = extract_title(webinar.industry_labels, is_industry_label=True)
    topics = extract_title(webinar.topics)
    tags = extract_title(webinar.tags)
    topics_and_tags, tags_topics_duplicates = build_non_duplicate_text(
        topics + tags + industry_lables,
        isDescription=False,
    )
    audience_labels = ", ".join(extract_title(webinar.audience_labels))
    clean_outline = process_outline_points(webinar.outline)

    embedding_text = build_material_embedding_text(
        title=title,
        description=description,
        source_type=webinar.source_type,
        topics_and_tags=topics_and_tags,
        outline=clean_outline,
        subject_title=None,
        audience_labels=audience_labels,
        target_audience_text=clean_text(webinar.target_audience_text) or None,
        target_text=clean_text(webinar.target_text) or None,
    )

    flags = dict(webinar.quality_flags)
    flags["duplicates_description"] = desc_duplicates
    flags["duplicates_title"] = title_duplicates
    flags["tags_topics_duplicates"] = tags_topics_duplicates

    obj = {}
    obj["material_id"] = webinar.material_id
    obj["source_type"] = webinar.source_type
    obj["source_id"] = webinar.source_id
    obj["title"] = webinar.title
    obj["description"] = webinar.description
    obj["target_audience_text"] = clean_text(webinar.target_audience_text)
    obj["target_text"] = clean_text(webinar.target_text)
    obj["topics"] = webinar.topics
    obj["tags"] = webinar.tags
    obj["industry_labels"] = webinar.industry_labels
    obj["audience_labels"] = webinar.audience_labels
    obj["duration_minutes"] = webinar.duration_minutes
    obj["url"] = webinar.url
    obj["related_materials"] = webinar.related_materials
    obj["authors"] = webinar.authors
    obj["outline"] = webinar.outline
    obj["embedding_text"] = embedding_text
    obj["quality_flags"] = flags

    return obj


async def transform_webinars_to_material(
    webinars: list[WebinarSource],
    material_hashes: dict[str, str],
    fragment_hashes: dict[str, dict[int, str]],
) -> tuple[
    list[Material],
    list[dict],
    list[MaterialFragment],
    list[dict],
    list[tuple[str, int]],
]:
    drafts = []
    texts = []

    targets_by_id = {}

    possible_fragments_texts = {}
    possible_fragmnets_blocks = {}

    for web in webinars:
        draft = webinar_to_dictionary(web)
        drafts.append(draft)
        texts.append(draft["embedding_text"])

        (
            possible_fragments_texts[draft["material_id"]],
            possible_fragmnets_blocks[draft["material_id"]],
        ) = iter_podcast_and_webinar_block_text(web.outline)

    drafts_fragments = await build_fragment_embedding_text_bacth(
        possible_fragments_texts, possible_fragmnets_blocks
    )
    fitted = await main_system_client.fit_texts(texts)

    embed_materials, simple_update_materials = create_materials(
        drafts, fitted, material_hashes, targets_by_id=targets_by_id
    )

    # фрагменты: просто изменяется, изменения с эмбеддингом, удалить
    res_fragments, simple_update_fragments, del_fragments = create_fragments(
        drafts_fragments, fragment_hashes
    )

    if embed_materials or del_fragments or res_fragments:
        # вебинар изменяться не должны, поэтому будут те, у кого просто не было еще оценки
        # то есть новодобавленные - три проверки на робастность
        changed_ids = {m.material_id for m in embed_materials}
        changed_ids.update(f.material_id for f in res_fragments)
        changed_ids.update(mid for mid, _ in del_fragments)

        counter = get_term_counter()

        for material_id in changed_ids:
            target = targets_by_id[material_id]

            if isinstance(target, dict):
                title = target.get("title")
                description = target.get("description")
            else:
                title = target.title
                description = target.description

            parts = chain(
                (clean_text(title), clean_text(description)), possible_fragments_texts[material_id]
            )

            features = counter.measure(parts)
            score = calculate_complexity(features)

            if isinstance(target, dict):
                target["complexity_score"] = score
            else:
                target.complexity_score = score

    return (
        embed_materials,
        simple_update_materials,
        res_fragments,
        simple_update_fragments,
        del_fragments,
    )


### PODCAST --------------------------------------------
def podcast_to_dictionary(podcast: PodcastSource) -> dict:
    description, desc_duplicates = build_non_duplicate_text(
        list([podcast.description, podcast.description_tag, podcast.description_ext]), True
    )

    # название
    title, title_duplicates = build_non_duplicate_text(
        list(
            [
                podcast.title,
                podcast.title_tag,
                podcast.navigation_title,
            ]
        ),
        False,
    )

    # теги и топики
    industry_lables = extract_title(podcast.industry_labels, is_industry_label=True)
    topics = extract_title(podcast.topics)
    tags = extract_title(podcast.tags)
    topics_and_tags, tags_topics_duplicates = build_non_duplicate_text(
        topics + tags + industry_lables,
        isDescription=False,
    )
    clean_outline = process_outline_points(podcast.content_blocks)
    # С опытом и без опыта
    audience_labels = ", ".join(extract_title(podcast.audience_labels))

    embedding_text = build_material_embedding_text(
        title=title,
        description=description,
        topics_and_tags=topics_and_tags,
        outline=clean_outline,
        subject_title=None,
        audience_labels=audience_labels,
        source_type=podcast.source_type,
        target_audience_text=clean_text(podcast.target_audience_text) or None,
        target_text=clean_text(podcast.target_text) or None,
    )

    flags = dict(podcast.quality_flags)  # создаем копию
    flags["duplicates_description"] = desc_duplicates
    flags["duplicates_title"] = title_duplicates
    flags["tags_topics_duplicates"] = tags_topics_duplicates

    obj = {}
    obj["material_id"] = podcast.material_id
    obj["source_type"] = podcast.source_type
    obj["source_id"] = podcast.source_id
    obj["title"] = podcast.title
    obj["description"] = podcast.description
    obj["target_audience_text"] = clean_text(podcast.target_audience_text)
    obj["target_text"] = clean_text(podcast.target_text)
    obj["topics"] = podcast.topics
    obj["tags"] = podcast.tags
    obj["industry_labels"] = podcast.industry_labels
    obj["audience_labels"] = podcast.audience_labels
    obj["duration_minutes"] = podcast.duration_minutes
    obj["url"] = podcast.url
    obj["related_materials"] = podcast.related_materials
    obj["authors"] = podcast.authors
    obj["outline"] = podcast.content_blocks

    obj["embedding_text"] = embedding_text
    obj["quality_flags"] = flags

    return obj


async def transform_podcasts_to_material(
    podcasts: list[PodcastSource],
    material_hashes: dict[str, str],
    fragment_hashes: dict[str, dict[int, str]],
) -> tuple[
    list[Material],
    list[dict],
    list[MaterialFragment],
    list[dict],
    list[tuple[str, int]],
]:
    drafts = []
    texts = []
    possible_fragments_texts = {}
    possible_fragmnets_blocks = {}

    targets_by_id = {}

    for podcast in podcasts:
        draft = podcast_to_dictionary(podcast)
        drafts.append(draft)
        texts.append(draft["embedding_text"])
        # content block is an OutlinePoint
        (
            possible_fragments_texts[draft["material_id"]],
            possible_fragmnets_blocks[draft["material_id"]],
        ) = iter_podcast_and_webinar_block_text(podcast.content_blocks)

    fitted = await main_system_client.fit_texts(texts)
    drafts_fragments = await build_fragment_embedding_text_bacth(
        possible_fragments_texts, possible_fragmnets_blocks
    )

    # обновляем материалы, и делим на те, которым надо эмббединг изменить,
    #  и у кого простые изменения, не повлиявшие на text_hash
    embed_materials, simple_update_materials = create_materials(
        drafts, fitted, material_hashes, targets_by_id=targets_by_id
    )

    # изменения фрагментов, на удаляемые и изменяемые
    res_fragments, simple_update_fragments, del_fragments = create_fragments(
        drafts_fragments, fragment_hashes
    )

    if embed_materials or del_fragments or res_fragments:
        # подкаст изметься не должны, поэтому будут те, у кого просто не было еще оценки
        # то есть новодобавленные - три проверки на робастность
        changed_ids = {m.material_id for m in embed_materials}
        changed_ids.update(f.material_id for f in res_fragments)
        changed_ids.update(mid for mid, _ in del_fragments)

        counter = get_term_counter()

        for material_id in changed_ids:
            target = targets_by_id[material_id]

            if isinstance(target, dict):
                title = target.get("title")
                description = target.get("description")
            else:
                title = target.title
                description = target.description

            parts = chain(
                (clean_text(title), clean_text(description)), possible_fragments_texts[material_id]
            )

            features = counter.measure(parts)
            score = calculate_complexity(features)

            if isinstance(target, dict):
                target["complexity_score"] = score
            else:
                target.complexity_score = score

    return (
        embed_materials,
        simple_update_materials,
        res_fragments,
        simple_update_fragments,
        del_fragments,
    )


### DOCUMENT-----------------------
def document_to_dictionary(doc: DocumentSource) -> dict:

    description, desc_duplicates = build_non_duplicate_text(
        list(
            [
                doc.description,
                doc.description_tag,
            ]
        ),
        True,
    )

    title, title_duplicates = build_non_duplicate_text(
        list([doc.title, doc.title_tag, doc.navigation_title, doc.document_type_title]),
        False,
    )

    industry_lables = extract_title(doc.industry_labels, is_industry_label=True)
    topics = extract_title(doc.topics)
    tags = extract_title(doc.tags)
    topics_and_tags, tags_topics_duplicates = build_non_duplicate_text(
        topics + tags + industry_lables,
        isDescription=False,
    )
    audience_labels = ", ".join(extract_title(doc.audience_labels))
    clean_outline = None

    embedding_text = build_material_embedding_text(
        title=title,
        description=description,
        topics_and_tags=topics_and_tags,
        outline=clean_outline,
        subject_title=doc.document_type_title,
        audience_labels=audience_labels,
        source_type=doc.source_type,
        target_audience_text=clean_text(doc.target_audience_text) or None,
        target_text=clean_text(doc.target_text) or None,
    )

    flags = dict(doc.quality_flags)  # создаем копию
    flags["duplicates_description"] = desc_duplicates
    flags["duplicates_title"] = title_duplicates
    flags["tags_topics_duplicates"] = tags_topics_duplicates

    obj = {}
    obj["material_id"] = doc.material_id
    obj["source_type"] = doc.source_type
    obj["source_id"] = doc.source_id
    obj["title"] = doc.title
    obj["description"] = doc.description
    obj["target_audience_text"] = clean_text(doc.target_audience_text)
    obj["target_text"] = clean_text(doc.target_text)
    obj["topics"] = doc.topics
    obj["tags"] = doc.tags
    obj["industry_labels"] = doc.industry_labels
    obj["audience_labels"] = doc.audience_labels
    obj["duration_minutes"] = doc.duration_minutes
    obj["url"] = doc.url
    obj["related_materials"] = doc.related_materials
    obj["authors"] = doc.authors
    obj["outline"] = []  # содержание фрагментов это идет отдельно, это не содержание самого

    obj["embedding_text"] = embedding_text
    obj["quality_flags"] = flags

    return obj


async def transform_documents_to_material(
    documents: list[DocumentSource],
    material_hashes: dict[str, str],
    fragment_hashes: dict[str, dict[int, str]],
) -> tuple[
    list[Material],
    list[dict],
    list[MaterialFragment],
    list[dict],
    list[tuple[str, int]],
]:
    drafts = []
    texts = []

    possible_fragments_texts = {}
    possible_fragmnets_blocks = {}

    targets_by_id = {}

    for doc in documents:
        draft = document_to_dictionary(doc)
        drafts.append(draft)
        texts.append(draft["embedding_text"])

        (
            possible_fragments_texts[draft["material_id"]],
            possible_fragmnets_blocks[draft["material_id"]],
        ) = iter_conten_blocks_block_text(doc.content_blocks)

    fitted = await main_system_client.fit_texts(texts)
    drafts_fragments = await build_fragment_embedding_text_bacth(
        possible_fragments_texts, possible_fragmnets_blocks
    )

    # обновляем материалы, и делим на те, которым надо эмббединг изменить,
    #  и у кого простые изменения, не повлиявшие на text_hash
    embed_materials, simple_update_materials = create_materials(
        drafts, fitted, material_hashes, targets_by_id=targets_by_id
    )

    # изменения фрагментов, на удаляемые и изменяемые
    res_fragments, simple_update_fragments, del_fragments = create_fragments(
        drafts_fragments, fragment_hashes
    )

    if embed_materials or del_fragments or res_fragments:
        # документы изметься не должны, поэтому будут те, у кого просто не было еще оценки
        # то есть новодобавленные - три проверки на робастность
        changed_ids = {m.material_id for m in embed_materials}
        changed_ids.update(f.material_id for f in res_fragments)
        changed_ids.update(mid for mid, _ in del_fragments)

        counter = get_term_counter()

        for material_id in changed_ids:
            target = targets_by_id[material_id]

            if isinstance(target, dict):
                title = target.get("title")
                description = target.get("description")
            else:
                title = target.title
                description = target.description

            parts = chain(
                (clean_text(title), clean_text(description)), possible_fragments_texts[material_id]
            )

            features = counter.measure(parts)
            score = calculate_complexity(features)

            if isinstance(target, dict):
                target["complexity_score"] = score
            else:
                target.complexity_score = score

    return (
        embed_materials,
        simple_update_materials,
        res_fragments,
        simple_update_fragments,
        del_fragments,
    )


### COURSE --------------------
def course_to_dictionary(course: CourseSource) -> dict:

    description, desc_duplicates = build_non_duplicate_text(
        list([course.description, course.description_additional, course.description_tag]), True
    )

    title, title_duplicates = build_non_duplicate_text(
        list([course.title, course.title_tag, course.navigation_title]),
        False,
    )

    industry_lables = extract_title(course.industry_labels, is_industry_label=True)
    topics = extract_title(course.topics)
    tags = extract_title(course.tags)
    topics_and_tags, tags_topics_duplicates = build_non_duplicate_text(
        topics + tags + industry_lables,
        isDescription=False,
    )
    audience_labels = ", ".join(extract_title(course.audience_labels))
    clean_outline = None  # уроки считаются как фрагменты, а не как часть для эмбеддинга материала

    embedding_text = build_material_embedding_text(
        title=title,
        description=description,
        source_type=course.source_type,
        topics_and_tags=topics_and_tags,
        outline=clean_outline,
        subject_title=None,
        audience_labels=audience_labels,
        target_audience_text=clean_text(course.target_audience_text) or None,
        target_text=clean_text(course.target_text) or None,
    )

    flags = dict(course.quality_flags)
    flags["duplicates_description"] = desc_duplicates
    flags["duplicates_title"] = title_duplicates
    flags["tags_topics_duplicates"] = tags_topics_duplicates

    obj = {}
    obj["material_id"] = course.material_id
    obj["source_type"] = course.source_type
    obj["source_id"] = course.source_id
    obj["title"] = course.title
    obj["description"] = course.description
    obj["target_audience_text"] = clean_text(course.target_audience_text)
    obj["target_text"] = clean_text(course.target_text)
    obj["topics"] = course.topics
    obj["tags"] = course.tags
    obj["industry_labels"] = course.industry_labels
    obj["audience_labels"] = course.audience_labels
    obj["duration_minutes"] = course.duration_minutes
    obj["url"] = course.url
    obj["related_materials"] = course.related_materials
    obj["authors"] = course.authors
    obj["outline"] = course.outline
    obj["embedding_text"] = embedding_text
    obj["quality_flags"] = flags

    return obj


async def transform_course_to_material(
    courses: list[CourseSource],
    material_hashes: dict[str, str],
    fragment_hashes: dict[str, dict[int, str]],
) -> tuple[
    list[Material],
    list[dict],
    list[MaterialFragment],
    list[dict],
    list[tuple[str, int]],
]:
    drafts = []
    texts = []
    possible_fragments_texts = {}
    possible_fragmnets_blocks = {}

    targets_by_id = {}

    for course in courses:
        draft = course_to_dictionary(course)
        drafts.append(draft)
        texts.append(draft["embedding_text"])

        (
            possible_fragments_texts[draft["material_id"]],
            possible_fragmnets_blocks[draft["material_id"]],
        ) = iter_course_block_text(course.outline)

    fitted = await main_system_client.fit_texts(texts)
    drafts_fragments = await build_fragment_embedding_text_bacth(
        possible_fragments_texts, possible_fragmnets_blocks
    )

    # обновляем материалы, и делим на те, которым надо эмббединг изменить,
    #  и у кого простые изменения, не повлиявшие на text_hash
    embed_materials, simple_update_materials = create_materials(
        drafts, fitted, material_hashes, targets_by_id=targets_by_id
    )

    # изменения фрагментов, на удаляемые и изменяемые
    res_fragments, simple_update_fragments, del_fragments = create_fragments(
        drafts_fragments, fragment_hashes
    )

    if del_fragments or embed_materials or res_fragments:
        changed_ids = {m.material_id for m in embed_materials}
        changed_ids.update(f.material_id for f in res_fragments)
        changed_ids.update(mid for mid, _ in del_fragments)

        counter = get_term_counter()

        for material_id in changed_ids:
            target = targets_by_id[material_id]

            if isinstance(target, dict):
                title = target.get("title")
                description = target.get("description")
            else:
                title = target.title
                description = target.description

            parts = chain(
                (clean_text(title), clean_text(description)), possible_fragments_texts[material_id]
            )

            features = counter.measure(parts)
            score = calculate_complexity(features)

            if isinstance(target, dict):
                target["complexity_score"] = score
            else:
                target.complexity_score = score

    return (
        embed_materials,
        simple_update_materials,
        res_fragments,
        simple_update_fragments,
        del_fragments,
    )


### Glossary-------------
def glossary_to_dictionary(glossary: GlossarySource) -> dict:

    description, desc_duplicates = build_non_duplicate_text(
        list(
            [
                glossary.description,
                glossary.description_tag,
            ]
        ),
        True,
    )

    # название
    title, title_duplicates = build_non_duplicate_text(
        list(
            [
                glossary.title,
                glossary.title_tag,
                glossary.navigation_title,
            ]
        ),
        False,
    )

    # теги и топики
    industry_lables = extract_title(glossary.industry_labels, is_industry_label=True)
    topics = extract_title(glossary.topics)
    tags = extract_title(glossary.tags)
    topics_and_tags, tags_topics_duplicates = build_non_duplicate_text(
        topics + tags + industry_lables,
        isDescription=False,
    )
    clean_outline = None
    # С опытом и без опыта
    audience_labels = ", ".join(extract_title(glossary.audience_labels))

    embedding_text = build_material_embedding_text(
        title=title,
        description=description,
        topics_and_tags=topics_and_tags,
        outline=clean_outline,
        subject_title=None,
        audience_labels=audience_labels,
        source_type=glossary.source_type,
        target_audience_text=clean_text(glossary.target_audience_text) or None,
        target_text=clean_text(glossary.target_text) or None,
    )

    flags = dict(glossary.quality_flags)  # создаем копию
    flags["duplicates_description"] = desc_duplicates
    flags["duplicates_title"] = title_duplicates
    flags["tags_topics_duplicates"] = tags_topics_duplicates

    obj = {}
    obj["material_id"] = glossary.material_id
    obj["source_type"] = glossary.source_type
    obj["source_id"] = glossary.source_id
    obj["title"] = glossary.title
    obj["description"] = glossary.description
    obj["target_audience_text"] = clean_text(glossary.target_audience_text)
    obj["target_text"] = clean_text(glossary.target_text)
    obj["topics"] = glossary.topics
    obj["tags"] = glossary.tags
    obj["industry_labels"] = glossary.industry_labels
    obj["audience_labels"] = glossary.audience_labels
    obj["duration_minutes"] = glossary.duration_minutes
    obj["url"] = glossary.url
    obj["related_materials"] = glossary.related_materials
    obj["authors"] = glossary.authors
    obj["outline"] = []

    obj["embedding_text"] = embedding_text
    obj["quality_flags"] = flags

    return obj


async def transform_glossary_to_material(
    glossaries: list[GlossarySource],
    material_hashes: dict[str, str],
    fragment_hashes: dict[str, dict[int, str]],
) -> tuple[
    list[Material],
    list[dict],
    list[MaterialFragment],
    list[dict],
    list[tuple[str, int]],
]:
    drafts = []
    texts = []
    possible_fragments_texts = {}
    possible_fragmnets_blocks = {}

    for gloss in glossaries:
        draft = glossary_to_dictionary(gloss)
        # нет сложности
        draft["complexity_score"] = 0.0

        drafts.append(draft)
        texts.append(draft["embedding_text"])

        (
            possible_fragments_texts[draft["material_id"]],
            possible_fragmnets_blocks[draft["material_id"]],
        ) = iter_conten_blocks_block_text(gloss.content_blocks)

    fitted = await main_system_client.fit_texts(texts)
    drafts_fragments = await build_fragment_embedding_text_bacth(
        possible_fragments_texts, possible_fragmnets_blocks
    )

    # обновляем материалы, и делим на те, которым надо эмббединг изменить,
    #  и у кого простые изменения, не повлиявшие на text_hash
    embed_materials, simple_update_materials = create_materials(
        drafts, fitted, material_hashes, targets_by_id=None
    )

    # изменения фрагментов, на удаляемые и изменяемые
    res_fragments, simple_update_fragments, del_fragments = create_fragments(
        drafts_fragments, fragment_hashes
    )

    return (
        embed_materials,
        simple_update_materials,
        res_fragments,
        simple_update_fragments,
        del_fragments,
    )


### Calculator-------------------
def calculator_to_dictionary(calculator: CalculatorSource) -> dict:

    description, desc_duplicates = build_non_duplicate_text(
        list([calculator.description, calculator.description_tag]), True
    )

    # название
    title, title_duplicates = build_non_duplicate_text(
        list(
            [
                calculator.title,
                calculator.title_tag,
                calculator.navigation_title,
            ]
        ),
        False,
    )

    # теги и топики
    industry_lables = extract_title(calculator.industry_labels, is_industry_label=True)
    topics = extract_title(calculator.topics)
    tags = extract_title(calculator.tags)
    topics_and_tags, tags_topics_duplicates = build_non_duplicate_text(
        topics + tags + industry_lables,
        isDescription=False,
    )
    clean_outline = None
    # С опытом и без опыта
    audience_labels = ", ".join(extract_title(calculator.audience_labels))

    embedding_text = build_material_embedding_text(
        title=title,
        description=description,
        topics_and_tags=topics_and_tags,
        outline=clean_outline,
        subject_title=None,
        audience_labels=audience_labels,
        source_type=calculator.source_type,
        target_audience_text=clean_text(calculator.target_audience_text) or None,
        target_text=clean_text(calculator.target_text) or None,
    )

    flags = dict(calculator.quality_flags)  # создаем копию
    flags["duplicates_description"] = desc_duplicates
    flags["duplicates_title"] = title_duplicates
    flags["tags_topics_duplicates"] = tags_topics_duplicates

    obj = {}
    obj["material_id"] = calculator.material_id
    obj["source_type"] = calculator.source_type
    obj["source_id"] = calculator.source_id
    obj["title"] = calculator.title
    obj["description"] = calculator.description
    obj["target_audience_text"] = clean_text(calculator.target_audience_text)
    obj["target_text"] = clean_text(calculator.target_text)
    obj["topics"] = calculator.topics
    obj["tags"] = calculator.tags
    obj["industry_labels"] = calculator.industry_labels
    obj["audience_labels"] = calculator.audience_labels
    obj["duration_minutes"] = calculator.duration_minutes
    obj["url"] = calculator.url
    obj["related_materials"] = calculator.related_materials
    obj["authors"] = calculator.authors
    obj["outline"] = []

    obj["embedding_text"] = embedding_text
    obj["quality_flags"] = flags

    return obj


async def transform_calculator_to_material(
    calculators: list[CalculatorSource],
    material_hashes: dict[str, str],
    fragment_hashes: dict[str, dict[int, str]],
) -> tuple[
    list[Material],
    list[dict],
    list[MaterialFragment],
    list[dict],
    list[tuple[str, int]],
]:
    drafts = []
    texts = []
    possible_fragments_texts = {}
    possible_fragmnets_blocks = {}

    for calc in calculators:
        draft = calculator_to_dictionary(calc)
        # нет сложности
        draft["complexity_score"] = 0.0

        drafts.append(draft)
        texts.append(draft["embedding_text"])

        (
            possible_fragments_texts[draft["material_id"]],
            possible_fragmnets_blocks[draft["material_id"]],
        ) = iter_conten_blocks_block_text(calc.content_blocks)

    drafts_fragments = await build_fragment_embedding_text_bacth(
        possible_fragments_texts, possible_fragmnets_blocks
    )
    fitted = await main_system_client.fit_texts(texts)

    # обновляем материалы, и делим на те, которым надо эмббединг изменить,
    #  и у кого простые изменения, не повлиявшие на text_hash
    embed_materials, simple_update_materials = create_materials(
        drafts, fitted, material_hashes, targets_by_id=None
    )

    # изменения фрагментов, на удаляемые и изменяемые
    res_fragments, simple_update_fragments, del_fragments = create_fragments(
        drafts_fragments, fragment_hashes
    )

    return (
        embed_materials,
        simple_update_materials,
        res_fragments,
        simple_update_fragments,
        del_fragments,
    )
