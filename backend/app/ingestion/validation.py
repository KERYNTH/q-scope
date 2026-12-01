"""Validate a table of raw strings and split it into accepted transactions and rejected rows.

How the work is divided ("one rule set, each rule implemented once"):
- Polars checks what is cheap to express over whole columns: blank rows, missing values,
  currency format, source == destination, repeated transaction ids.
- Plain Python parses amounts and timestamps exactly (see `parsing`).

Rows are never altered to make them pass: a row that breaks any rule is rejected, with one issue
per broken rule, and the rest of the file is still imported.
"""

from collections.abc import Callable, Iterator
from datetime import datetime
from decimal import Decimal

import polars as pl

from app.ingestion.column_mapping import REQUIRED_FIELDS, ColumnMapping, find_missing_columns
from app.ingestion.parsing import FieldParseError, parse_amount, parse_timestamp
from app.ingestion.processing_options import ProcessingOptions
from app.ingestion.reading import MalformedFileError
from app.ingestion.records import ImportValidationIssue, TransactionRecord
from app.ingestion.rules import (
    DUPLICATE_TRANSACTION_ID,
    FIELD_ORDER,
    INVALID_CURRENCY,
    MAXIMUM_OFFENDING_VALUE_LENGTH,
    MESSAGES,
    MISSING_VALUE,
    SELF_TRANSFER,
)

ROW_NUMBER_COLUMN = "__row_number__"
_CURRENCY_PATTERN = r"^[A-Za-z]{3}$"

# row number, field order, error code, field name, message, offending value
_IssueTuple = tuple[int, int, str, str, str, str | None]


class ValidationOutcome:
    """The result of validating a file. Accepted rows are produced lazily, in batches."""

    def __init__(
        self,
        *,
        total_row_count: int,
        rejected_row_count: int,
        issue_count: int,
        issues: list[ImportValidationIssue],
        accepted_frame: pl.DataFrame,
        accepted_amounts: list[Decimal],
        accepted_timestamps: list[datetime],
        mapping: ColumnMapping,
        extra_column_names: list[str],
    ) -> None:
        self.total_row_count = total_row_count
        self.rejected_row_count = rejected_row_count
        self.issue_count = issue_count
        self.issues = issues
        self._accepted_frame = accepted_frame
        self._accepted_amounts = accepted_amounts
        self._accepted_timestamps = accepted_timestamps
        self._mapping = mapping
        self._extra_column_names = extra_column_names

    @property
    def accepted_row_count(self) -> int:
        return self._accepted_frame.height

    @property
    def issues_truncated(self) -> bool:
        return self.issue_count > len(self.issues)

    def iter_accepted_batches(self, batch_size: int) -> Iterator[list[TransactionRecord]]:
        """Yield the accepted transactions, `batch_size` at a time, in file order."""
        mapping = self._mapping
        for offset in range(0, self.accepted_row_count, batch_size):
            chunk = self._accepted_frame.slice(offset, batch_size)
            batch: list[TransactionRecord] = []
            for index, row in enumerate(chunk.iter_rows(named=True)):
                position = offset + index
                type_text = row[mapping.transaction_type] if mapping.transaction_type else None
                batch.append(
                    TransactionRecord(
                        row_number=row[ROW_NUMBER_COLUMN],
                        source_transaction_id=row[mapping.transaction_id],
                        source_account=row[mapping.source_account],
                        destination_account=row[mapping.destination_account],
                        amount=self._accepted_amounts[position],
                        currency=row[mapping.currency].strip().upper(),
                        occurred_at=self._accepted_timestamps[position],
                        original_timestamp_text=row[mapping.timestamp],
                        transaction_type=type_text if type_text and type_text.strip() else None,
                        extra_attributes=(
                            {name: row[name] for name in self._extra_column_names} or None
                        ),
                    )
                )
            yield batch


def validate_transactions(
    raw_table: pl.DataFrame,
    mapping: ColumnMapping,
    options: ProcessingOptions,
    *,
    maximum_issues: int,
) -> ValidationOutcome:
    """Apply every rule. `maximum_issues` bounds how many issues are kept (all are counted)."""
    missing = find_missing_columns(mapping, raw_table.columns)
    if missing:
        names = ", ".join(problem.message for problem in missing)
        raise MalformedFileError(f"the file does not match the column mapping: {names}")

    mapped = mapping.to_dict()  # canonical field -> column name in the file
    mapped_columns = set(mapped.values())
    extra_column_names = [name for name in raw_table.columns if name not in mapped_columns]

    frame = _drop_blank_rows(raw_table.with_row_index(ROW_NUMBER_COLUMN, offset=1))
    canonical = frame.select(
        pl.col(ROW_NUMBER_COLUMN),
        *[pl.col(column).alias(field) for field, column in mapped.items()],
    )
    row_numbers: list[int] = canonical[ROW_NUMBER_COLUMN].to_list()
    issues: list[_IssueTuple] = []

    missing_by_field = _check_missing_values(canonical, row_numbers, issues)
    amounts = _parse_column(
        canonical["amount"].to_list(),
        row_numbers,
        missing_by_field["amount"],
        "amount",
        issues,
        parse_amount,
    )
    timestamps = _parse_column(
        canonical["timestamp"].to_list(),
        row_numbers,
        missing_by_field["timestamp"],
        "timestamp",
        issues,
        lambda text: parse_timestamp(text, options.naive_timestamp_policy),
    )
    _check_currency(canonical, row_numbers, missing_by_field["currency"], issues)
    _check_self_transfers(canonical, row_numbers, missing_by_field, issues)

    rows_with_issues = {issue[0] for issue in issues}
    _check_duplicate_ids(canonical, row_numbers, rows_with_issues, issues)
    rejected_rows = {issue[0] for issue in issues}

    keep_mask = [row_number not in rejected_rows for row_number in row_numbers]
    accepted_frame = frame.filter(pl.Series(keep_mask, dtype=pl.Boolean))
    accepted_amounts = [
        a for a, keep in zip(amounts, keep_mask, strict=True) if keep and a is not None
    ]
    accepted_timestamps = [
        t for t, keep in zip(timestamps, keep_mask, strict=True) if keep and t is not None
    ]

    issues.sort(key=lambda issue: (issue[0], issue[1]))
    kept_issues = [
        ImportValidationIssue(
            row_number=row_number,
            field_name=field_name,
            error_code=error_code,
            message=message,
            offending_value=offending_value,
        )
        for row_number, _, error_code, field_name, message, offending_value in issues[
            :maximum_issues
        ]
    ]
    return ValidationOutcome(
        total_row_count=canonical.height,
        rejected_row_count=len(rejected_rows),
        issue_count=len(issues),
        issues=kept_issues,
        accepted_frame=accepted_frame,
        accepted_amounts=accepted_amounts,
        accepted_timestamps=accepted_timestamps,
        mapping=mapping,
        extra_column_names=extra_column_names,
    )


# ---- individual rules ---------------------------------------------------------------------------


def _is_blank(column: pl.Expr) -> pl.Expr:
    return column.is_null() | column.str.strip_chars().str.len_chars().eq(0).fill_null(True)


def _drop_blank_rows(frame: pl.DataFrame) -> pl.DataFrame:
    """Remove lines that are completely empty. Row numbers are assigned before this, so the
    numbers of the remaining rows still match their position in the file."""
    data_columns = [column for column in frame.columns if column != ROW_NUMBER_COLUMN]
    if not data_columns:
        return frame
    all_blank = pl.all_horizontal([_is_blank(pl.col(column)) for column in data_columns])
    return frame.filter(~all_blank)


def _issue(
    row_number: int, field_name: str, error_code: str, message: str, value: str | None
) -> _IssueTuple:
    shown = value[:MAXIMUM_OFFENDING_VALUE_LENGTH] if value else None
    return (row_number, FIELD_ORDER.index(field_name), error_code, field_name, message, shown)


def _check_missing_values(
    canonical: pl.DataFrame, row_numbers: list[int], issues: list[_IssueTuple]
) -> dict[str, list[bool]]:
    """Missing or whitespace-only required values. Returns, per field, which rows are missing."""
    missing_by_field: dict[str, list[bool]] = {}
    for field in REQUIRED_FIELDS:
        flags: list[bool] = canonical.select(_is_blank(pl.col(field)).alias("flag"))[
            "flag"
        ].to_list()
        missing_by_field[field] = flags
        issues.extend(
            _issue(row_number, field, MISSING_VALUE, MESSAGES[MISSING_VALUE], None)
            for row_number, is_missing in zip(row_numbers, flags, strict=True)
            if is_missing
        )
    return missing_by_field


def _parse_column[Parsed](
    values: list[str | None],
    row_numbers: list[int],
    missing_flags: list[bool],
    field: str,
    issues: list[_IssueTuple],
    parse: Callable[[str], Parsed],
) -> list[Parsed | None]:
    """Parse every non-missing value; failures become issues and leave None in that position."""
    parsed: list[Parsed | None] = [None] * len(values)
    for position, (row_number, text, is_missing) in enumerate(
        zip(row_numbers, values, missing_flags, strict=True)
    ):
        if is_missing or text is None:
            continue
        try:
            parsed[position] = parse(text)
        except FieldParseError as error:
            issues.append(_issue(row_number, field, error.error_code, error.message, text))
    return parsed


def _check_currency(
    canonical: pl.DataFrame,
    row_numbers: list[int],
    missing_flags: list[bool],
    issues: list[_IssueTuple],
) -> None:
    valid_flags: list[bool | None] = canonical.select(
        pl.col("currency").str.strip_chars().str.contains(_CURRENCY_PATTERN).alias("flag")
    )["flag"].to_list()
    values: list[str | None] = canonical["currency"].to_list()
    for row_number, valid, is_missing, value in zip(
        row_numbers, valid_flags, missing_flags, values, strict=True
    ):
        if not is_missing and not valid:
            issues.append(
                _issue(row_number, "currency", INVALID_CURRENCY, MESSAGES[INVALID_CURRENCY], value)
            )


def _check_self_transfers(
    canonical: pl.DataFrame,
    row_numbers: list[int],
    missing_by_field: dict[str, list[bool]],
    issues: list[_IssueTuple],
) -> None:
    same_flags: list[bool | None] = canonical.select(
        pl.col("source_account").eq(pl.col("destination_account")).alias("flag")
    )["flag"].to_list()
    accounts: list[str | None] = canonical["destination_account"].to_list()
    for position, row_number in enumerate(row_numbers):
        either_missing = (
            missing_by_field["source_account"][position]
            or missing_by_field["destination_account"][position]
        )
        if same_flags[position] and not either_missing:
            issues.append(
                _issue(
                    row_number,
                    "destination_account",
                    SELF_TRANSFER,
                    MESSAGES[SELF_TRANSFER],
                    accounts[position],
                )
            )


def _check_duplicate_ids(
    canonical: pl.DataFrame,
    row_numbers: list[int],
    rows_with_issues: set[int],
    issues: list[_IssueTuple],
) -> None:
    """Flag repeats of a transaction id, counting only rows that passed every other rule.

    The first valid row with an id wins. A row rejected for another reason does not "use up"
    its id, so a later valid row with the same id is still imported.
    """
    still_valid = pl.Series([row not in rows_with_issues for row in row_numbers], dtype=pl.Boolean)
    candidates = canonical.filter(still_valid).with_columns(
        pl.int_range(pl.len()).over("transaction_id").alias("occurrence")
    )
    for row_number, transaction_id in (
        candidates.filter(pl.col("occurrence") > 0)
        .select(ROW_NUMBER_COLUMN, "transaction_id")
        .iter_rows()
    ):
        issues.append(
            _issue(
                row_number,
                "transaction_id",
                DUPLICATE_TRANSACTION_ID,
                MESSAGES[DUPLICATE_TRANSACTION_ID],
                transaction_id,
            )
        )
