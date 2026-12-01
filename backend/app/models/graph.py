"""Graphs: versioned records of how a dataset was turned into a temporal multigraph."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, ForeignKey, Integer, UniqueConstraint, Uuid
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, created_at_column, primary_key_column


class Graph(Base):
    __tablename__ = "graphs"
    __table_args__ = (
        UniqueConstraint(
            "dataset_id", "version_number", name="uq_graphs_dataset_id_version_number"
        ),
        CheckConstraint("version_number >= 1", name="version_number_positive"),
        CheckConstraint("node_count >= 0", name="node_count_non_negative"),
        CheckConstraint("edge_count >= 0", name="edge_count_non_negative"),
    )

    graph_id: Mapped[uuid.UUID] = primary_key_column()
    dataset_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("datasets.dataset_id", ondelete="CASCADE", name="fk_graphs_dataset_id_datasets"),
        nullable=False,
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    construction_config: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    node_count: Mapped[int] = mapped_column(Integer, nullable=False)
    edge_count: Mapped[int] = mapped_column(Integer, nullable=False)
    built_by_job_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid,
        ForeignKey(
            "processing_jobs.job_id",
            ondelete="SET NULL",
            name="fk_graphs_built_by_job_id_processing_jobs",
        ),
    )
    created_at: Mapped[datetime] = created_at_column()
