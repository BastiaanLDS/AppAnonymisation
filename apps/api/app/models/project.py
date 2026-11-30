import uuid
from datetime import datetime

from sqlalchemy import (
    DateTime,
    ForeignKey,
    String,
    Text,
    Enum,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.domain.enums import ProjectStatus


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True,
        default=uuid.uuid4,
    )

    name: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )

    description: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    profile_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("anonymization_profiles.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    status: Mapped[ProjectStatus] = mapped_column(
        Enum(
            ProjectStatus,
            name="project_status",
            native_enum=False,
            values_callable=lambda enum: [item.value for item in enum],
        ),
        default=ProjectStatus.ACTIVE,
        nullable=False,
    )

    created_by: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    deleted_at: Mapped[datetime | None] = mapped_column(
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

    profile: Mapped["AnonymizationProfile"] = relationship(
        back_populates="projects",
    )

    creator: Mapped["User"] = relationship(
        back_populates="created_projects",
        foreign_keys=[created_by],
    )

    allow_deny_terms: Mapped[list["AllowDenyTerm"]] = relationship(
        back_populates="project",
        cascade="all, delete-orphan",
    )

    batches: Mapped[list["Batch"]] = relationship(
        back_populates="project",
    )

    documents: Mapped[list["Document"]] = relationship(
        back_populates="project",
    )   

    pseudonym_entries: Mapped[list["PseudonymEntry"]] = relationship(
        back_populates="project",
        cascade="all, delete-orphan",
    )