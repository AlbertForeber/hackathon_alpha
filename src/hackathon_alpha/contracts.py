"""Pydantic 2 contracts only. No SQLAlchemy, parsers or DB access.

Seven Source DTOs accept the existing source VIEW rows.
Root Source DTOs ignore auxiliary VIEW diagnostics; nested payloads are checked.
"""

from datetime import datetime
from typing import Literal, Self
from uuid import UUID

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, JsonValue, model_validator

SourceType = Literal[
    "courses",
    "articles",
    "webinars",
    "podcasts",
    "documents",
    "glossary",
    "calculators",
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


class RatingByType(DTO):
    entity_type_id: UUID
    is_primary: bool
    rating_avg: float
    rating_count: int = Field(ge=0)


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


class SubscriptionTariff(DTO):
    tariff_id: UUID
    title: str
    cost_raw: int
    discount_cost_raw: int | None
    recurrence_raw: int
    recurrence_value_raw: int
    is_main: bool
    url: str | None


class SubscriptionOption(DTO):
    subscription_id: UUID
    title: str
    url: str | None
    is_deleted: bool
    tariffs: list[SubscriptionTariff]


class CourseTariff(DTO):
    tariff_id: UUID
    title: str
    cost_raw: int
    is_main: bool
    description: str | None
    label: str | None


class MaterialAccess(Identity):
    """Complete row of app.material_access, including subscription products.

    These are material access conditions, not proof of a user's entitlement.
    Raw prices and recurrence codes retain their source units/semantics.
    """

    source_status_id: UUID
    settings_status_id: UUID | None
    is_published: bool
    is_deleted: bool
    is_closed: bool
    access_type: Literal["open", "subscription", "paid", "closed", "unknown"]
    access_type_title: str | None
    source_access_type_id: UUID | None
    settings_access_type_id: UUID | None
    access_type_conflict: bool
    status_conflict: bool
    settings_count: int = Field(ge=0)
    has_trial: bool
    is_public: bool | None
    is_registration_required: bool
    is_password_required: bool
    is_moderation_required: bool
    direct_cost_raw: int | None
    subscription_options: list[SubscriptionOption]
    course_tariffs: list[CourseTariff]
    access_details: dict[str, JsonValue]
    is_catalog_candidate: bool
    is_open_access_candidate: bool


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


class CourseOutlineNode(DTO):
    block_id: str
    kind: Literal["course_outline_node"]
    binding_id: UUID
    lesson_id: UUID
    parent_group_id: UUID | None = None
    title: str
    text: str | None = None
    is_group: bool
    depth: int | None = None
    sort_order: int | None = None
    lesson_type_id: UUID
    lesson_type_title: str | None = None
    duration_raw: str | None = None
    duration_seconds: int | None = None
    is_trial: bool
    is_closed: bool
    closed_until: datetime | None = None
    parent_missing: bool
    parent_not_group: bool
    hierarchy_unreachable: bool
    source_refs: list[SourceRef] = Field(default_factory=list)


class CourseInfoPoint(DTO):
    info_id: UUID
    info_type_id: UUID
    info_type: str
    title: str
    text: str | None = None
    sort_order: int | None = None
    is_main: bool
    tariff_id: UUID | None = None


class CourseQuestion(DTO):
    question_id: UUID
    question: str
    answer: str
    sort_order: int


class CourseActivityStats(DTO):
    enrollments_count: int
    learners_count: int
    completed_enrollments_count: int
    enrollments_with_lesson_activity: int
    completed_enrollments_share: float | None = None
    saved_progress_mismatches_count: int


class CourseSource(SourceEntity):
    """Course card metadata, curriculum and aggregate activity; no user IDs."""

    source_type: Literal["courses"] = source_field("courses")
    description_additional: str | None = None
    target_raw: str | None = None
    content_blocks: list[ContentBlock] = Field(default_factory=list)
    outline: list[CourseOutlineNode] = Field(default_factory=list)
    course_info: list[CourseInfoPoint] = Field(default_factory=list)
    faq: list[CourseQuestion] = Field(default_factory=list)
    activity_stats: CourseActivityStats
    declared_lesson_count: int
    current_lesson_count: int
    curriculum_nodes_count: int
    lesson_rating_avg: float | None = None
    lesson_rating_votes_count: int = 0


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
    rating_votes_by_type: list[RatingByType] = Field(default_factory=list)


class CourseLessonProgress(DTO):
    lesson_id: UUID
    completed_at: datetime | None
    started_at: datetime | None
    record_created_at: datetime | None
    in_current_curriculum: bool


class CourseUserProgress(DTO):
    """Complete row of app.course_user_progress, keyed by enrollment ID."""

    course_user_id: UUID
    user_id: UUID
    course_id: UUID
    material_id: str
    stream_id: UUID | None
    enrollment_created_at: datetime | None
    studying_started_at: datetime | None
    completed_at: datetime | None
    is_completed: bool
    status_raw: int
    content_access_raw: int
    is_paid_raw: bool
    subscription_id_raw: UUID | None
    buying_date: datetime | None
    saved_lessons_completed: int
    observed_completed_lessons: int = Field(ge=0)
    completed_current_lessons: int = Field(ge=0)
    current_lessons_count: int = Field(ge=0)
    progress_fraction: float | None = Field(ge=0, le=1)
    lesson_activity_rows_count: int = Field(ge=0)
    latest_lesson_completed_at: datetime | None
    lesson_progress: list[CourseLessonProgress]
    quality_flags: dict[str, bool]

    @model_validator(mode="after")
    def check_course_key(self) -> Self:
        if self.material_id != f"courses:{self.course_id}":
            raise ValueError("Progress material_id must match course_id")
        return self


class CourseContext(DTO):
    """Explicit combined input: course content, access and personal progress.

    user_progress=None means not loaded; [] means loaded with no enrollments.
    Each item corresponds to one CourseUserBindings row (possibly a stream).
    """

    course: CourseSource
    access: MaterialAccess
    user_progress: list[CourseUserProgress] | None = None

    @model_validator(mode="after")
    def check_same_course(self) -> Self:
        if self.access.source_type != "courses" or self.access.source_id != self.course.source_id:
            raise ValueError("Access conditions must belong to this course")
        if self.user_progress is not None and any(
            progress.course_id != self.course.source_id for progress in self.user_progress
        ):
            raise ValueError("Progress must belong to this course")
        return self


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
    outline: list[OutlinePoint | CourseOutlineNode] = Field(default_factory=list)
    related_materials: list[RelatedMaterial] = Field(default_factory=list)
    quality_flags: dict[str, bool] = Field(default_factory=dict)
    embedding_text: str
    embedding: list[float] | None = None
    embedding_model: str | None = None
    preparation_version: str
    text_hash: str


class MaterialFragment(DTO):
    fragment_id: int = Field(ge=1)
    material_id: str
    fragment_order: int = Field(ge=0)
    text: str
    embedding: list[float] | None = None
    embedding_model: str | None = None
    preparation_version: str
    text_hash: str
    source_refs: list[SourceRef] = Field(default_factory=list)

    @model_validator(mode="after")
    def check_text(self) -> Self:
        if self.text.strip() == "":
            raise ValueError("text should not be empty")

    @model_validator(mode="after")
    def check_material_id(self) -> Self:
        if self.material_id != f"{self.source_type}:{self.source_id}":
            raise ValueError("material_id must equal source_type:source_id")
        return self
