import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class EntityReview(Base):
    __tablename__ = "entity_reviews"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    entity_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("entities.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    actor_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    action: Mapped[str] = mapped_column(String(32), nullable=False)

    comment: Mapped[str | None] = mapped_column(Text, nullable=True)

    proposed_surface_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    proposed_entity_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    proposed_normalized_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    proposed_strategy: Mapped[str | None] = mapped_column(String(32), nullable=True)
    proposed_replacement: Mapped[str | None] = mapped_column(Text, nullable=True)

    applied_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
    )
    applied_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    rejected_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True,
    )
    rejected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    entity: Mapped["Entity"] = relationship(back_populates="reviews")
    actor: Mapped["User"] = relationship(foreign_keys=[actor_id])
    applier: Mapped["User | None"] = relationship(foreign_keys=[applied_by])
    rejecter: Mapped["User | None"] = relationship(foreign_keys=[rejected_by])

    __table_args__ = (
        CheckConstraint(
            "action IN ('approve', 'reject', 'propose_correction', 'comment')",
            name="ck_entity_reviews_action",
        ),
        CheckConstraint(
            "action != 'propose_correction' OR "
            "(proposed_surface_text IS NOT NULL OR "
            "proposed_entity_type IS NOT NULL OR "
            "proposed_normalized_value IS NOT NULL OR "
            "proposed_strategy IS NOT NULL OR "
            "proposed_replacement IS NOT NULL)",
            name="ck_entity_reviews_correction_payload",
        ),
        CheckConstraint(
            "(applied_by IS NULL AND applied_at IS NULL) OR "
            "(applied_by IS NOT NULL AND applied_at IS NOT NULL)",
            name="ck_entity_reviews_applied_pair",
        ),
        CheckConstraint(
            "(rejected_by IS NULL AND rejected_at IS NULL) OR "
            "(rejected_by IS NOT NULL AND rejected_at IS NOT NULL)",
            name="ck_entity_reviews_rejected_pair",
        ),
        CheckConstraint("NOT (applied_at IS NOT NULL AND rejected_at IS NOT NULL)", name="ck_entity_reviews_single_decision"),
        Index("ix_entity_reviews_entity_created", "entity_id", "created_at"),
    )
