"""How the columns of an uploaded file map to the fields of a transaction.

Pure domain code: no framework imports.
"""

from collections.abc import Sequence
from dataclasses import dataclass

REQUIRED_FIELDS = (
    "transaction_id",
    "source_account",
    "destination_account",
    "amount",
    "currency",
    "timestamp",
)
OPTIONAL_FIELDS = ("transaction_type",)
CANONICAL_FIELDS = REQUIRED_FIELDS + OPTIONAL_FIELDS


@dataclass(frozen=True)
class MappingProblem:
    field_name: str
    message: str


class InvalidColumnMappingError(Exception):
    """The mapping is unusable; `problems` lists every reason so the caller can fix them at once."""

    def __init__(self, problems: Sequence[MappingProblem]) -> None:
        super().__init__("; ".join(f"{p.field_name}: {p.message}" for p in problems))
        self.problems = list(problems)


@dataclass(frozen=True)
class ColumnMapping:
    """Canonical field name -> column name in the file (exact, case-sensitive match)."""

    transaction_id: str
    source_account: str
    destination_account: str
    amount: str
    currency: str
    timestamp: str
    transaction_type: str | None = None

    def to_dict(self) -> dict[str, str]:
        """JSON-friendly form for storage (optional fields are omitted when unset)."""
        values = {name: getattr(self, name) for name in CANONICAL_FIELDS}
        return {name: value for name, value in values.items() if value is not None}


def identity_column_mapping() -> ColumnMapping:
    """The default: the file already uses the canonical column names."""
    return ColumnMapping(**{name: name for name in REQUIRED_FIELDS})


def parse_column_mapping(raw: object) -> ColumnMapping:
    """Validate a decoded JSON value and build a ColumnMapping, or raise with all problems."""
    if not isinstance(raw, dict):
        raise InvalidColumnMappingError(
            [MappingProblem("column_mapping", "must be a JSON object of field name to column name")]
        )

    problems: list[MappingProblem] = []
    for key in raw:
        if key not in CANONICAL_FIELDS:
            problems.append(MappingProblem(str(key), "is not a known field"))

    values: dict[str, str] = {}
    for field_name in CANONICAL_FIELDS:
        if field_name not in raw:
            if field_name in REQUIRED_FIELDS:
                problems.append(MappingProblem(field_name, "is required"))
            continue
        value = raw[field_name]
        if not isinstance(value, str) or not value.strip():
            problems.append(MappingProblem(field_name, "must be a non-empty column name"))
            continue
        values[field_name] = value

    seen_columns: dict[str, str] = {}
    for field_name, column_name in values.items():
        if column_name in seen_columns:
            problems.append(
                MappingProblem(
                    field_name,
                    f"column '{column_name}' is already mapped to '{seen_columns[column_name]}'",
                )
            )
        else:
            seen_columns[column_name] = field_name

    if problems:
        raise InvalidColumnMappingError(problems)
    return ColumnMapping(**values)


def find_missing_columns(mapping: ColumnMapping, header: Sequence[str]) -> list[MappingProblem]:
    """Problems for every mapped column that does not exist in the file's header row."""
    available = set(header)
    return [
        MappingProblem(field_name, f"column '{column_name}' is not in the file header")
        for field_name, column_name in mapping.to_dict().items()
        if column_name not in available
    ]
