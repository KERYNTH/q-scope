"""Property-based tests: whatever the input, the guarantees of the import must hold."""

import csv
import io
from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from app.ingestion.column_mapping import identity_column_mapping
from app.ingestion.parsing import FieldParseError, parse_amount, parse_timestamp
from app.ingestion.processing_options import ProcessingOptions
from app.ingestion.reading import read_raw_table
from app.ingestion.validation import validate_transactions

HEADER = [
    "transaction_id",
    "source_account",
    "destination_account",
    "amount",
    "currency",
    "timestamp",
]

SLOW_OK = settings(max_examples=150, deadline=None, suppress_health_check=[HealthCheck.too_slow])


# ---- exact amounts ---------------------------------------------------------------------------

valid_amounts = st.decimals(
    min_value=Decimal(0), max_value=Decimal("9999999999999999.9999"), places=4, allow_nan=False
)


@settings(max_examples=500, deadline=None)
@given(valid_amounts)
def test_every_representable_amount_round_trips_exactly(amount: Decimal) -> None:
    assert parse_amount(format(amount, "f")) == amount


@settings(max_examples=300, deadline=None)
@given(valid_amounts, st.integers(min_value=1, max_value=9))
def test_a_nonzero_fifth_decimal_is_always_rejected_never_rounded(
    amount: Decimal, digit: int
) -> None:
    text = format(amount, "f") + str(digit)  # appends a 5th decimal place
    with pytest.raises(FieldParseError):
        parse_amount(text)


@settings(max_examples=300, deadline=None)
@given(valid_amounts)
def test_trailing_zeros_beyond_four_places_change_nothing(amount: Decimal) -> None:
    assert parse_amount(format(amount, "f") + "000") == amount


@settings(max_examples=300, deadline=None)
@given(st.text(max_size=30))
def test_amount_parsing_never_crashes_and_only_returns_exact_non_negative_values(text: str) -> None:
    try:
        value = parse_amount(text)
    except FieldParseError:
        return
    assert value >= 0
    assert value == value.quantize(Decimal("0.0001"))


# ---- timestamps ------------------------------------------------------------------------------

aware_datetimes = st.datetimes(
    min_value=datetime(1901, 1, 1), max_value=datetime(2199, 12, 31), timezones=st.timezones()
)


@settings(max_examples=300, deadline=None)
@given(aware_datetimes)
def test_any_timezone_aware_timestamp_maps_to_the_same_utc_instant(moment: datetime) -> None:
    parsed = parse_timestamp(moment.isoformat(), "assume_utc")
    # Compare instants in UTC: Python refuses == across zones for times that do not exist
    # locally (a daylight-saving gap), although the ISO text's explicit offset is unambiguous.
    assert parsed == moment.astimezone(UTC)
    assert parsed.utcoffset() == timedelta(0)


@settings(max_examples=200, deadline=None)
@given(st.datetimes(min_value=datetime(1901, 1, 1), max_value=datetime(2199, 12, 31)))
def test_naive_timestamps_are_read_as_utc(moment: datetime) -> None:
    assert parse_timestamp(moment.isoformat(), "assume_utc") == moment.replace(tzinfo=UTC)


@settings(max_examples=300, deadline=None)
@given(st.text(max_size=40))
def test_timestamp_parsing_never_crashes(text: str) -> None:
    try:
        parsed = parse_timestamp(text, "assume_utc")
    except FieldParseError:
        return
    assert parsed.tzinfo is not None and parsed.utcoffset() == timedelta(0)


def test_offset_helper_is_valid() -> None:
    assert datetime(2020, 1, 1, tzinfo=timezone(timedelta(hours=5))).utcoffset() == timedelta(
        hours=5
    )


# ---- the whole validator ---------------------------------------------------------------------

ids = st.sampled_from(["T1", "T2", "T3", "T4", "t1", "", " "])
accounts = st.sampled_from(["A", "B", "C", "a", "", " "])
amounts = st.one_of(
    valid_amounts.map(lambda value: format(value, "f")),
    st.sampled_from(["abc", "-1", "1.23456", "", "1e3", " 7 ", "0", "٣"]),
)
currencies = st.sampled_from(["USD", "eur", "US", "", "USDD", " gbp "])
timestamps = st.sampled_from(
    ["2020-01-01", "2020-01-01T00:00:00Z", "2020-01-01 10:00:00+02:00", "bad", "", "1583056800"]
)
rows = st.lists(st.tuples(ids, accounts, accounts, amounts, currencies, timestamps), max_size=40)


def to_csv_bytes(table_rows: list[tuple[str, ...]]) -> bytes:
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(HEADER)
    writer.writerows(table_rows)
    return buffer.getvalue().encode("utf-8")


def validate(table_rows: list[tuple[str, ...]]):  # type: ignore[no-untyped-def]
    table = read_raw_table(io.BytesIO(to_csv_bytes(table_rows)), maximum_rows=10_000)
    return validate_transactions(
        table, identity_column_mapping(), ProcessingOptions(), maximum_issues=100_000
    )


@SLOW_OK
@given(rows)
def test_rows_are_partitioned_into_accepted_and_rejected(table_rows: list[tuple[str, ...]]) -> None:
    outcome = validate(table_rows)
    accepted_numbers = [r.row_number for batch in outcome.iter_accepted_batches(7) for r in batch]
    rejected_numbers = {issue.row_number for issue in outcome.issues}

    non_blank_rows = {
        number
        for number, fields in enumerate(table_rows, start=1)
        if any(field.strip() for field in fields)
    }
    assert outcome.total_row_count == len(non_blank_rows)
    assert outcome.accepted_row_count + outcome.rejected_row_count == outcome.total_row_count
    assert set(accepted_numbers) | rejected_numbers == non_blank_rows
    assert set(accepted_numbers).isdisjoint(rejected_numbers)
    assert len(accepted_numbers) == len(set(accepted_numbers))
    assert accepted_numbers == sorted(accepted_numbers)  # file order


@SLOW_OK
@given(rows)
def test_every_accepted_record_satisfies_every_rule(table_rows: list[tuple[str, ...]]) -> None:
    outcome = validate(table_rows)
    seen_ids: set[str] = set()
    for batch in outcome.iter_accepted_batches(5):
        for record in batch:
            source_fields = table_rows[record.row_number - 1]
            assert record.source_transaction_id.strip()
            assert record.source_account.strip() and record.destination_account.strip()
            assert record.source_account != record.destination_account
            assert record.amount >= 0
            assert record.amount == Decimal(source_fields[3].strip()).quantize(Decimal("0.0001"))
            assert (
                len(record.currency) == 3
                and record.currency.isalpha()
                and record.currency.isupper()
            )
            assert record.occurred_at.utcoffset() == timedelta(0)
            assert record.source_transaction_id not in seen_ids
            seen_ids.add(record.source_transaction_id)


@SLOW_OK
@given(rows)
def test_validation_is_deterministic_and_issues_are_ordered(
    table_rows: list[tuple[str, ...]],
) -> None:
    first, second = validate(table_rows), validate(table_rows)
    assert first.issues == second.issues
    keys = [(issue.row_number, HEADER.index(issue.field_name)) for issue in first.issues]
    assert keys == sorted(keys)
    assert first.issue_count == len(first.issues)
