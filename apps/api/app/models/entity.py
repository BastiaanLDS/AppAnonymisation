import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Integer,
    Float,
    String,
    Enum,
    Text,
    Index,
    func,
)
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.domain.enums import EntitySource, EntityStatus, AnonymizationStrategy


class Entity(Base):
    __tablename__ = "entities"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    document_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("documents.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    job_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("processing_jobs.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    entity_type: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
    )

    page_number: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    char_start: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    char_end: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    surface_text: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )

    normalized_value: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    confidence: Mapped[float] = mapped_column(
        Float,
        nullable=False,
    )

    source: Mapped[EntitySource] = mapped_column(
        Enum(
            EntitySource,
            name="entity_source",
            native_enum=False,
            values_callable=lambda enum: [item.value for item in enum],
        ),
        nullable=False,
    )

    recognizer: Mapped[str | None] = mapped_column(
        String(150),
        nullable=True,
    )

    bboxes: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
    )

    status: Mapped[EntityStatus] = mapped_column(
        Enum(
            EntityStatus,
            name="entity_status",
            native_enum=False,
            values_callable=lambda enum: [item.value for item in enum],
        ),
        default=EntityStatus.SUGGESTED,
        nullable=False,
        index=True,
    )

    strategy: Mapped[AnonymizationStrategy | None] = mapped_column(
        Enum(
            AnonymizationStrategy,
            name="anonymization_strategy",
            native_enum=False,
            values_callable=lambda enum: [item.value for item in enum],
        ),
        nullable=True,
    )

    replacement: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )

    reviewed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    document: Mapped["Document"] = relationship(
        back_populates="entities",
    )

    job: Mapped["ProcessingJob | None"] = relationship(
        back_populates="entities",
    )

    reviewer: Mapped["User | None"] = relationship(
        foreign_keys=[reviewed_by],
    )

    reviews: Mapped[list["EntityReview"]] = relationship(
        back_populates="entity",
        cascade="all, delete-orphan",
    )

    __table_args__ = (
        Index(
            "ix_entities_document_status",
            "document_id",
            "status",
        ),
        Index(
            "ix_entities_document_type",
            "document_id",
            "entity_type",
        ),
        Index(
            "ix_entities_document_page_start",
            "document_id",
            "page_number",
            "char_start",
        ),
    )
