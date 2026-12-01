"""All SQL for datasets."""

import uuid

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Dataset

MAXIMUM_VERSION_ASSIGNMENT_ATTEMPTS = 3


class DatasetRepository:
    def __init__(self, database_session: Session) -> None:
        self._database_session = database_session

    def create_next_version(self, *, owner_user_id: uuid.UUID, name: str) -> Dataset:
        """Create the dataset as the next version for this owner and name (1, 2, 3, ...).

        Two requests creating the same name at once can pick the same number; the unique
        constraint rejects one of them and it simply retries with the next number.
        """
        for _ in range(MAXIMUM_VERSION_ASSIGNMENT_ATTEMPTS):
            version_number = self._highest_version_number(owner_user_id, name) + 1
            try:
                with self._database_session.begin_nested():
                    dataset = Dataset(
                        owner_user_id=owner_user_id, name=name, version_number=version_number
                    )
                    self._database_session.add(dataset)
                    self._database_session.flush()
                return dataset
            except IntegrityError:
                continue
        raise RuntimeError("could not assign a dataset version number")

    def find_by_id(self, dataset_id: uuid.UUID) -> Dataset | None:
        return self._database_session.get(Dataset, dataset_id)

    def find_by_id_for_update(self, dataset_id: uuid.UUID) -> Dataset | None:
        """Load and lock the row so concurrent uploads/deletes of one dataset are serialised."""
        statement = (
            select(Dataset)
            .where(Dataset.dataset_id == dataset_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        return self._database_session.scalar(statement)

    def list_page(self, *, page_number: int, page_size: int) -> list[Dataset]:
        statement = (
            select(Dataset)
            .order_by(Dataset.created_at.desc(), Dataset.dataset_id)
            .offset((page_number - 1) * page_size)
            .limit(page_size)
        )
        return list(self._database_session.scalars(statement))

    def count_all(self) -> int:
        return self._database_session.scalar(select(func.count()).select_from(Dataset)) or 0

    def delete(self, dataset: Dataset) -> None:
        self._database_session.delete(dataset)
        self._database_session.flush()

    def _highest_version_number(self, owner_user_id: uuid.UUID, name: str) -> int:
        statement = select(func.max(Dataset.version_number)).where(
            Dataset.owner_user_id == owner_user_id, Dataset.name == name
        )
        return self._database_session.scalar(statement) or 0
