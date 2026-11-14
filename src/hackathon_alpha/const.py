from enum import StrEnum

from hackathon_alpha.contracts import (
    ArticleSource,
    CalculatorSource,
    CourseSource,
    DocumentSource,
    GlossarySource,
    PodcastSource,
    WebinarSource,
)

APP_SCHEMA_NAME = "reco"


class SourceTypeEnum(StrEnum):
    COURSES = ("courses",)
    ARTICLES = ("articles",)
    WEBINARS = ("webinars",)
    PODCASTS = ("podcasts",)
    DOCUMENTS = ("documents",)
    GLOSSARIES = ("glossary",)
    CALCULATORS = ("calculators",)


SOURCE_BINDINGS = {
    SourceTypeEnum.ARTICLES: ["article_source", ArticleSource],
    SourceTypeEnum.DOCUMENTS: ["document_source", DocumentSource],
    SourceTypeEnum.CALCULATORS: ["calculator_source", CalculatorSource],
    SourceTypeEnum.COURSES: ["course_source", CourseSource],
    SourceTypeEnum.GLOSSARIES: ["glossary_source", GlossarySource],
    SourceTypeEnum.PODCASTS: ["podcast_source", PodcastSource],
    SourceTypeEnum.WEBINARS: ["webinar_source", WebinarSource],
}
