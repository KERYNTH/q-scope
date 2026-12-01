"""All SQL for graph records (how a dataset was turned into a temporal multigraph)."""

import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Graph


class GraphRepository:
    def __init__(self, database_session: Session) -> None:
        self._database_session = database_session

    def find_by_id(self, graph_id: uuid.UUID) -> Graph | None:
        return self._database_session.get(Graph, graph_id)

    def list_page(
        self, *, dataset_id: uuid.UUID | None, page_number: int, page_size: int
    ) -> tuple[list[Graph], int]:
        """Newest first (graph id breaks ties), with the total number of matching graphs."""
        filters = [] if dataset_id is None else [Graph.dataset_id == dataset_id]
        total = self._database_session.scalar(
            select(func.count()).select_from(Graph).where(*filters)
        )
        statement = (
            select(Graph)
            .where(*filters)
            .order_by(Graph.created_at.desc(), Graph.graph_id)
            .offset((page_number - 1) * page_size)
            .limit(page_size)
        )
        return list(self._database_session.scalars(statement)), total or 0

    def find_latest_for_dataset(self, dataset_id: uuid.UUID) -> Graph | None:
        statement = (
            select(Graph)
            .where(Graph.dataset_id == dataset_id)
            .order_by(Graph.version_number.desc())
            .limit(1)
        )
        return self._database_session.scalar(statement)

    def create_next_version(
        self,
        *,
        dataset_id: uuid.UUID,
        construction_config: dict[str, Any],
        node_count: int,
        edge_count: int,
        built_by_job_id: uuid.UUID,
    ) -> Graph:
        highest = self._database_session.scalar(
            select(func.max(Graph.version_number)).where(Graph.dataset_id == dataset_id)
        )
        graph = Graph(
            dataset_id=dataset_id,
            version_number=(highest or 0) + 1,
            construction_config=construction_config,
            node_count=node_count,
            edge_count=edge_count,
            built_by_job_id=built_by_job_id,
        )
        self._database_session.add(graph)
        self._database_session.flush()
        return graph
