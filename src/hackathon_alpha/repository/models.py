from datetime import datetime
from typing import Any

from pgvector.sqlalchemy import VECTOR
from sqlalchemy import UUID, CheckConstraint, DateTime, ForeignKey, String, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from hackathon_alpha.const import APP_SCHEMA_NAME


class Base(DeclarativeBase):
    pass


class MaterialUpdateLog(Base):
    __tablename__ = "material_update_log"
    __table_args__ = {"schema": APP_SCHEMA_NAME}

    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.clock_timestamp(),
    )
    source_type: Mapped[str] = mapped_column(String(100))
    n_updated: Mapped[int]


class MaterialModel(Base):
    __tablename__ = "materials"
    __table_args__ = (
        UniqueConstraint("source_type", "source_id", name="uq_materials_source_type_source_id"),
        {"schema": APP_SCHEMA_NAME},
    )

    material_id: Mapped[str] = mapped_column(primary_key=True)
    source_type: Mapped[str]
    source_id: Mapped[str] = mapped_column(UUID)

    title: Mapped[str]
    description: Mapped[str | None]
    target_audience_text: Mapped[str | None]
    target_text: Mapped[str | None]

    topics: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    tags: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    industry_labels: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    audience_labels: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)

    duration_minutes: Mapped[int | None]
    url: Mapped[str | None]

    authors: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    outline: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    related_materials: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)

    quality_flags: Mapped[dict[str, Any]] = mapped_column(JSONB)

    embedding_text: Mapped[str | None]
    embedding: Mapped[list[float] | None] = mapped_column(
        VECTOR()
    )  # VECTOR(n) - т.е. без фиксированной размерности
    embedding_model: Mapped[str | None]
    preparation_version: Mapped[str | None]
    text_hash: Mapped[str | None]
    complexity_score: Mapped[float | None]


class MaterialFragmentModel(Base):
    __tablename__ = "material_fragments"
    __table_args__ = {"schema": APP_SCHEMA_NAME}

    material_id: Mapped[str] = mapped_column(
        ForeignKey(f"{APP_SCHEMA_NAME}.materials.material_id"), primary_key=True
    )

    fragment_order: Mapped[int] = mapped_column(
        CheckConstraint(
            "fragment_order >= 0",
        ),
        primary_key=True,
    )

    text: Mapped[str]
    embedding: Mapped[list[float] | None] = mapped_column(VECTOR())
    embedding_model: Mapped[str | None]

    preparation_version: Mapped[str | None]
    text_hash: Mapped[str | None]

    source_refs: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
