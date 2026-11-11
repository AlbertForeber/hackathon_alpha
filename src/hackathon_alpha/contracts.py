from dataclasses import dataclass
from typing import Any, Literal

import numpy as np

"""source_type:source_id"""
MaterialId = str

MatrialType = Literal["articles", "documents"]

ReasonCode = Literal["task_match", "format_match"]


@dataclass(frozen=True)
class Material:
    """Нормализованное представление материала для модели"""

    material_id: MaterialId
    source_type: str
    source_id: str

    title: str
    description: str
    target_audience_text: str
    target_text: str

    topics: list[dict[str, Any]]
    tags: list[dict[str, Any]]
    industry_labels: list[dict[str, Any]]
    audience_labels: list[dict[str, Any]]
    duration_minutes: int

    url: str
    authors: list[dict[str, Any]]
    outline: list[dict[str, Any]]
    related_materials: list[dict[str, Any]]

    content_text: str
    quality_flags: list[dict[str, Any]]

    embedding_text: str
    embedding_vector: np.ndarray
    embedding_model: str
    preparation_version: str
    text_hash: str
