"""Pydantic 2 contracts only. No SQLAlchemy, parsers or DB access.

Six Source DTOs accept the existing source VIEW rows. CourseSource defines
the proposed contract for a course VIEW, which has not been written yet.
Root Source DTOs ignore auxiliary VIEW diagnostics; nested payloads are checked.
"""

from datetime import datetime
from typing import Literal, Self
from uuid import UUID

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, model_validator

SourceType = Literal[
    "courses",
    "articles",
    "webinars",
    "podcasts",
    "documents",
    "glossary",
    "calculators",
]


class DTO(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class Label(DTO):
    id: UUID
    title: str
    sort_order: int | None = None


class SourceRef(DTO):
    table: str
    id: UUID
    fields: list[str] = Field(default_factory=list)


class Author(DTO):
    author_id: UUID
    title: str | None = None
    description: str | None = None
    description_ext: str | None = None
    url_slug: str | None = None
    image_path: str | None = None
    sort_order: int | None = None
    ref_sources: list[str] = Field(default_factory=list)
    is_placeholder: bool = False
    # Webinar legacy authors have a separate identity namespace.
    author_key: str | None = None
    source_table: str | None = None
    position: str | None = None
    company: str | None = None


class Expert(DTO):
    expert_id: UUID
    title: str | None = None
    position: str | None = None
    company: str | None = None
    photo_path: str | None = None
    sort_order: int | None = None
    is_placeholder: bool = False


class ContentBlock(DTO):
    block_id: str
    kind: Literal["embed_item", "calculator_widget"] = "embed_item"
    type_raw: int
    html: str | None = None
    # Intentionally a string: the source column is citext, not JSONB.
    params_raw: str | None = None
    sort_order: int | None = None
    source_refs: list[SourceRef] = Field(default_factory=list)


class OutlinePoint(DTO):
    block_id: str | None = None
    kind: Literal["outline_item"] = "outline_item"
    title: str | None = None
    text: str | None = None
    sort_order: int | None = None
    is_main: bool = False
    source_refs: list[SourceRef] = Field(default_factory=list)


class RelatedMaterial(DTO):
    # An unknown polymorphic target remains unresolved, not silently dropped.
    material_id: str | None = None
    source_code: str | None = None
    source_id: UUID
    entity_type_id: UUID | None = None
    sort_order: int | None = None
    relation_source: str | None = None


class FileRef(DTO):
    file_id: UUID
    source_field: str | None = None
    sort_order: int | None = None
    file_found: bool
    is_deleted: bool | None = None
    url: str | None = None
    extension: str | None = None
    size_raw: int | None = None


class CalculatorMetadata(DTO):
    calculator_id: UUID
    title: str | None = None
    description: str | None = None
    title_tag: str | None = None
    description_tag: str | None = None
    url_slug: str | None = None
    image_path: str | None = None
    rating_group_id: UUID | None = None
    source_modified_at: datetime | None = None


class Identity(DTO):
    material_id: str
    source_type: SourceType = Field(validation_alias=AliasChoices("source_type", "source_code"))
    source_id: UUID

    @model_validator(mode="after")
    def check_material_id(self) -> Self:
        if self.material_id != f"{self.source_type}:{self.source_id}":
            raise ValueError("material_id must equal source_type:source_id")
        return self


class SourceEntity(Identity):
    # SELECT * may include counters and other diagnostic fields from the VIEW.
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    title: str = Field(min_length=1)
    description: str | None = None
    target_audience_text: str | None = None
    target_text: str | None = None
    topics: list[Label] = Field(default_factory=list)
    tags: list[Label] = Field(default_factory=list)
    industry_labels: list[Label] = Field(
        default_factory=list,
        validation_alias=AliasChoices("industry_labels", "industries"),
    )
    audience_labels: list[Label] = Field(default_factory=list)
    duration_minutes: int | None = Field(default=None, ge=0)
    duration_seconds: int | None = Field(default=None, ge=0)
    duration_raw: str | None = None
    url: str | None = Field(default=None, validation_alias=AliasChoices("url", "url_slug"))
    authors: list[Author] = Field(default_factory=list)
    related_materials: list[RelatedMaterial] = Field(default_factory=list)
    quality_flags: dict[str, bool] = Field(default_factory=dict)
    title_tag: str | None = None
    description_tag: str | None = None
    navigation_title: str | None = None
    image_path: str | None = None
    published_at: datetime | None = None
    source_created_at: datetime | None = None
    source_modified_at: datetime | None = None
    rating_source: float | None = None
    rating_votes_avg: float | None = None
    rating_votes_count: int | None = Field(default=None, ge=0)


def source_field(value: str):
    return Field(default=value, validation_alias=AliasChoices("source_type", "source_code"))


class ArticleSource(SourceEntity):
    source_type: Literal["articles"] = source_field("articles")
    content_blocks: list[ContentBlock] = Field(default_factory=list)
    outline: list[str] = Field(default_factory=list)
    outline_raw: str | None = None
    legacy_content_raw: str | None = None
    card_description: str | None = None
    subject_id: UUID | None = None
    subject_title: str | None = None
    rating_group_id: UUID | None = None


class CourseSource(SourceEntity):
    """Agreed input for a future course VIEW; not a model of public.Courses."""

    source_type: Literal["courses"] = source_field("courses")
    description_additional: str | None = None
    target_raw: str | None = None
    content_blocks: list[ContentBlock] = Field(default_factory=list)
    outline: list[OutlinePoint] = Field(default_factory=list)


class WebinarSource(SourceEntity):
    source_type: Literal["webinars"] = source_field("webinars")
    description_ext: str | None = None
    outline: list[OutlinePoint] = Field(default_factory=list)
    file_refs: list[FileRef] = Field(default_factory=list)
    video_id: UUID | None = None
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    completed_at: datetime | None = None
    start_type: str | None = None
    state_id: UUID | None = None


class PodcastSource(SourceEntity):
    """Здесь outline - это content_blocks"""

    source_type: Literal["podcasts"] = source_field("podcasts")
    description_ext: str | None = None
    content_blocks: list[OutlinePoint] = Field(default_factory=list)
    experts: list[Expert] = Field(default_factory=list)
    file_refs: list[FileRef] = Field(default_factory=list)
    video_id: UUID | None = None


class DocumentSource(SourceEntity):
    source_type: Literal["documents"] = source_field("documents")
    content_blocks: list[ContentBlock] = Field(default_factory=list)
    document_type_id: UUID
    document_type_title: str | None = None
    file_extension: str | None = None
    file_size_raw: int | None = None
    file_refs: list[FileRef] = Field(default_factory=list)
    linked_documents: list[RelatedMaterial] = Field(default_factory=list)


class GlossarySource(SourceEntity):
    source_type: Literal["glossary"] = source_field("glossary")
    content_blocks: list[ContentBlock] = Field(default_factory=list)
    outline: list[str] = Field(default_factory=list)
    letter: str | None = None
    source_author_id: UUID | None = None


class CalculatorSource(SourceEntity):
    source_type: Literal["calculators"] = source_field("calculators")
    content_blocks: list[ContentBlock] = Field(default_factory=list)
    outline: list[str] = Field(default_factory=list)
    calculator_id: UUID | None = None
    calculator_found: bool = False
    calculator_ref_source: str | None = None
    calculator_widget_count: int = Field(default=0, ge=0)
    calculator_widget_block_id: UUID | None = None
    calculator_metadata: CalculatorMetadata | None = None
    rating_group_id: UUID | None = None
    rating_votes_entity_type_id: UUID | None = None


class Material(Identity):
    """Common prepared output. Field names follow reco.materials.

    Processors normalize input-specific outline formats to OutlinePoint.
    A separate embedding stage fills embedding and embedding_model.
    """

    title: str = Field(min_length=1)
    description: str | None = None
    target_audience_text: str | None = None
    target_text: str | None = None

    topics: list[Label] = Field(default_factory=list)
    tags: list[Label] = Field(default_factory=list)
    industry_labels: list[Label] = Field(default_factory=list)
    audience_labels: list[Label] = Field(default_factory=list)

    duration_minutes: int | None = Field(default=None, ge=0)

    url: str | None = None
    authors: list[Author] = Field(default_factory=list)
    outline: list[OutlinePoint] = Field(default_factory=list)
    related_materials: list[RelatedMaterial] = Field(default_factory=list)

    # content_text: str
    quality_flags: dict[str, bool] = Field(default_factory=dict)

    embedding_text: str
    embedding: list[float] | None = None
    embedding_model: str | None = None
    preparation_version: str
    text_hash: str
