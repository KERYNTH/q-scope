import io
from decimal import Decimal

import pytest

from app.ingestion.column_mapping import ColumnMapping, identity_column_mapping
from app.ingestion.processing_options import ProcessingOptions
from app.ingestion.reading import MalformedFileError, RowLimitExceededError, read_raw_table
from app.ingestion.records import TransactionRecord
from app.ingestion.validation import ValidationOutcome, validate_transactions

HEADER = "transaction_id,source_account,destination_account,amount,currency,timestamp"


def run(
    csv_text: str | bytes,
    mapping: ColumnMapping | None = None,
    *,
    maximum_issues: int = 1000,
    maximum_rows: int = 1_000_000,
) -> ValidationOutcome:
    data = csv_text if isinstance(csv_text, bytes) else csv_text.encode("utf-8")
    table = read_raw_table(io.BytesIO(data), maximum_rows=maximum_rows)
    return validate_transactions(
        table,
        mapping or identity_column_mapping(),
        ProcessingOptions(),
        maximum_issues=maximum_issues,
    )


def accepted(outcome: ValidationOutcome) -> list[TransactionRecord]:
    return [record for batch in outcome.iter_accepted_batches(3) for record in batch]


def issue_summary(outcome: ValidationOutcome) -> list[tuple[int, str, str]]:
    return [(i.row_number, i.field_name, i.error_code) for i in outcome.issues]


def row(*fields: str) -> str:
    return ",".join(fields) + "\n"


# ---- the basic contract ---------------------------------------------------------------------


def test_valid_rows_are_accepted_with_exact_values() -> None:
    outcome = run(HEADER + "\n" + row("T1", "A", "B", "10.50", "usd", "2020-03-01T10:15:00+05:30"))
    (record,) = accepted(outcome)
    assert record.source_transaction_id == "T1"
    assert (record.source_account, record.destination_account) == ("A", "B")
    assert record.amount == Decimal("10.5000")
    assert record.currency == "USD"  # normalised to upper case
    assert record.occurred_at.isoformat() == "2020-03-01T04:45:00+00:00"
    assert record.original_timestamp_text == "2020-03-01T10:15:00+05:30"
    assert (outcome.total_row_count, outcome.rejected_row_count, outcome.issue_count) == (1, 0, 0)


def test_every_row_is_either_accepted_or_rejected_never_lost_or_both() -> None:
    body = (
        row("T1", "A", "B", "1", "USD", "2020-01-01")
        + row("T2", "A", "B", "oops", "USD", "2020-01-01")
        + row("T3", "A", "A", "1", "USD", "2020-01-01")
        + row("T4", "B", "C", "1", "USD", "2020-01-01")
    )
    outcome = run(HEADER + "\n" + body)
    rejected_rows = {issue.row_number for issue in outcome.issues}
    accepted_rows = {record.row_number for record in accepted(outcome)}
    assert outcome.accepted_row_count + outcome.rejected_row_count == outcome.total_row_count == 4
    assert accepted_rows == {1, 4} and rejected_rows == {2, 3}
    assert accepted_rows.isdisjoint(rejected_rows)


def test_one_issue_per_broken_rule_in_a_stable_order() -> None:
    outcome = run(HEADER + "\n" + row("T1", "A", "B", "abc", "XX1", "never"))
    assert issue_summary(outcome) == [
        (1, "amount", "INVALID_DECIMAL"),
        (1, "currency", "INVALID_CURRENCY"),
        (1, "timestamp", "INVALID_TIMESTAMP"),
    ]
    assert outcome.rejected_row_count == 1 and outcome.issue_count == 3


def test_offending_value_is_the_original_text_and_is_truncated() -> None:
    outcome = run(HEADER + "\n" + row("T1", "A", "B", "x" * 500, "USD", "2020-01-01"))
    (issue,) = outcome.issues
    assert issue.offending_value == "x" * 200


# ---- blank lines and row numbering -------------------------------------------------------------


def test_blank_lines_are_ignored_but_still_count_in_row_numbers() -> None:
    body = (
        row("T1", "A", "B", "1", "USD", "2020-01-01")
        + "\n\n"
        + row("T2", "A", "B", "bad", "USD", "2020-01-01")
    )
    outcome = run(HEADER + "\n" + body)
    assert outcome.total_row_count == 2
    assert issue_summary(outcome) == [
        (4, "amount", "INVALID_DECIMAL")
    ]  # file lines: 1, blank, blank, 4


def test_a_file_with_only_blank_lines_has_no_rows() -> None:
    outcome = run(HEADER + "\n\n\n")
    assert (outcome.total_row_count, outcome.accepted_row_count, outcome.issue_count) == (0, 0, 0)


def test_header_only_file_has_no_rows() -> None:
    assert run(HEADER + "\n").total_row_count == 0


# ---- missing values --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("bad_row", "field"),
    [
        (row("", "A", "B", "1", "USD", "2020-01-01"), "transaction_id"),
        (row("T1", "", "B", "1", "USD", "2020-01-01"), "source_account"),
        (row("T1", "A", "", "1", "USD", "2020-01-01"), "destination_account"),
        (row("T1", "A", "B", "", "USD", "2020-01-01"), "amount"),
        (row("T1", "A", "B", "1", "", "2020-01-01"), "currency"),
        (row("T1", "A", "B", "1", "USD", ""), "timestamp"),
        (row("   ", "A", "B", "1", "USD", "2020-01-01"), "transaction_id"),
    ],
)
def test_each_missing_or_blank_required_value_is_reported_on_its_field(
    bad_row: str, field: str
) -> None:
    outcome = run(HEADER + "\n" + bad_row)
    assert issue_summary(outcome) == [(1, field, "MISSING_VALUE")]


def test_row_with_too_few_fields_is_rejected_for_the_missing_ones() -> None:
    outcome = run(HEADER + "\nT1,A,B,10\n")
    assert issue_summary(outcome) == [
        (1, "currency", "MISSING_VALUE"),
        (1, "timestamp", "MISSING_VALUE"),
    ]


# ---- self transfers, duplicates --------------------------------------------------------------


def test_self_transfer_is_rejected_on_the_destination_field() -> None:
    outcome = run(HEADER + "\n" + row("T1", "A", "A", "1", "USD", "2020-01-01"))
    assert issue_summary(outcome) == [(1, "destination_account", "SELF_TRANSFER")]


def test_account_ids_are_compared_exactly_so_case_and_spaces_matter() -> None:
    body = row("T1", "A", "a", "1", "USD", "2020-01-01") + row(
        "T2", "A", "A ", "1", "USD", "2020-01-01"
    )
    assert run(HEADER + "\n" + body).accepted_row_count == 2


def test_first_valid_occurrence_of_a_transaction_id_wins() -> None:
    body = (
        row("T1", "A", "B", "1", "USD", "2020-01-01")
        + row("T1", "C", "D", "2", "USD", "2020-01-02")
        + row("T1", "E", "F", "3", "USD", "2020-01-03")
    )
    outcome = run(HEADER + "\n" + body)
    assert [r.source_account for r in accepted(outcome)] == ["A"]
    assert issue_summary(outcome) == [
        (2, "transaction_id", "DUPLICATE_TRANSACTION_ID"),
        (3, "transaction_id", "DUPLICATE_TRANSACTION_ID"),
    ]


def test_a_rejected_row_does_not_use_up_its_transaction_id() -> None:
    body = row("T1", "A", "B", "broken", "USD", "2020-01-01") + row(
        "T1", "A", "B", "5", "USD", "2020-01-02"
    )
    outcome = run(HEADER + "\n" + body)
    assert [r.row_number for r in accepted(outcome)] == [2]
    assert issue_summary(outcome) == [(1, "amount", "INVALID_DECIMAL")]


def test_transaction_ids_are_case_sensitive_and_unaltered() -> None:
    body = row("t1", "A", "B", "1", "USD", "2020-01-01") + row(
        "T1", "A", "B", "1", "USD", "2020-01-01"
    )
    assert run(HEADER + "\n" + body).accepted_row_count == 2


# ---- columns, mapping, extras ----------------------------------------------------------------


def test_extra_columns_are_kept_as_extra_attributes() -> None:
    outcome = run(
        HEADER + ",memo,is_fraud\n" + row("T1", "A", "B", "1", "USD", "2020-01-01", "hello", "1")
    )
    (record,) = accepted(outcome)
    assert record.extra_attributes == {"memo": "hello", "is_fraud": "1"}
    assert record.transaction_type is None


def test_empty_extra_values_are_kept_as_null() -> None:
    outcome = run(HEADER + ",memo\n" + row("T1", "A", "B", "1", "USD", "2020-01-01", ""))
    (record,) = accepted(outcome)
    assert record.extra_attributes == {"memo": None}


def test_no_extra_columns_means_no_extra_attributes() -> None:
    (record,) = accepted(run(HEADER + "\n" + row("T1", "A", "B", "1", "USD", "2020-01-01")))
    assert record.extra_attributes is None


def test_custom_column_mapping_and_optional_transaction_type() -> None:
    mapping = ColumnMapping(
        transaction_id="id",
        source_account="from",
        destination_account="to",
        amount="amt",
        currency="ccy",
        timestamp="when",
        transaction_type="kind",
    )
    csv_text = "id,from,to,amt,ccy,when,kind,branch\n" + row(
        "P1", "X", "Y", "2", "eur", "2021-05-01", "wire", "north"
    )
    (record,) = accepted(run(csv_text, mapping))
    assert record.transaction_type == "wire"
    assert record.extra_attributes == {"branch": "north"}  # mapped columns are not "extra"


def test_blank_transaction_type_becomes_null() -> None:
    mapping = ColumnMapping("a", "b", "c", "d", "e", "f", transaction_type="g")
    (record,) = accepted(run("a,b,c,d,e,f,g\nT1,X,Y,1,USD,2020-01-01,  \n", mapping))
    assert record.transaction_type is None


def test_mapped_column_absent_from_the_file_fails_the_whole_file() -> None:
    mapping = ColumnMapping("id", "from", "to", "amt", "ccy", "when")
    with pytest.raises(MalformedFileError, match="column mapping"):
        run(HEADER + "\n", mapping)


def test_values_are_not_trimmed_in_ids_but_are_trimmed_for_parsing() -> None:
    outcome = run(HEADER + "\n" + row(" T1 ", " A ", " B ", " 5.5 ", " usd ", " 2020-01-01 "))
    (record,) = accepted(outcome)
    assert record.source_transaction_id == " T1 "
    assert record.source_account == " A "
    assert (record.amount, record.currency) == (Decimal("5.5"), "USD")
    assert record.original_timestamp_text == " 2020-01-01 "


# ---- quoting and encodings ---------------------------------------------------------------------


def test_quoted_fields_with_commas_quotes_and_newlines() -> None:
    csv_text = HEADER + ',memo\nT1,A,B,1,USD,2020-01-01,"a, ""b""\nc"\n'
    (record,) = accepted(run(csv_text))
    assert record.extra_attributes == {"memo": 'a, "b"\nc'}


def test_utf8_bom_and_non_ascii_text_are_handled() -> None:
    data = (
        b"\xef\xbb\xbf"
        + (HEADER + ",memo\n" + row("T1", "A", "B", "1", "USD", "2020-01-01", "é ü 日本")).encode()
    )
    (record,) = accepted(run(data))
    assert record.extra_attributes == {"memo": "é ü 日本"}


def test_windows_line_endings() -> None:
    outcome = run(
        HEADER + "\r\n" + row("T1", "A", "B", "1", "USD", "2020-01-01").replace("\n", "\r\n")
    )
    assert outcome.accepted_row_count == 1


# ---- whole-file failures -----------------------------------------------------------------------


def test_a_row_with_more_fields_than_the_header_makes_the_file_malformed() -> None:
    with pytest.raises(MalformedFileError, match="more columns"):
        run(HEADER + "\n" + row("T1", "A", "B", "1", "USD", "2020-01-01", "surplus"))


def test_invalid_utf8_anywhere_makes_the_file_malformed() -> None:
    data = (
        HEADER + "\n" + row("T1", "A", "B", "1", "USD", "2020-01-01")
    ).encode() + b"T2,\xff,B,1,USD,2020-01-01\n"
    with pytest.raises(MalformedFileError, match="UTF-8"):
        run(data)


def test_empty_input_is_malformed() -> None:
    with pytest.raises(MalformedFileError, match="empty"):
        run(b"")


def test_row_limit_is_enforced() -> None:
    body = row("T", "A", "B", "1", "USD", "2020-01-01") * 6
    assert run(HEADER + "\n" + body, maximum_rows=6).total_row_count == 6
    with pytest.raises(RowLimitExceededError, match="maximum is 5"):
        run(HEADER + "\n" + body, maximum_rows=5)


# ---- issue storage cap -------------------------------------------------------------------------


def test_issues_beyond_the_limit_are_counted_but_not_kept() -> None:
    body = "".join(row(f"T{i}", "A", "B", "bad", "USD", "2020-01-01") for i in range(10))
    outcome = run(HEADER + "\n" + body, maximum_issues=4)
    assert outcome.issue_count == 10 and len(outcome.issues) == 4
    assert outcome.issues_truncated is True
    assert outcome.rejected_row_count == 10  # counts stay exact
    assert [i.row_number for i in outcome.issues] == [1, 2, 3, 4]  # the first ones in order


def test_nothing_is_truncated_when_issues_fit() -> None:
    outcome = run(HEADER + "\n" + row("T1", "A", "B", "bad", "USD", "2020-01-01"), maximum_issues=1)
    assert outcome.issues_truncated is False


# ---- batching ----------------------------------------------------------------------------------


def test_accepted_rows_come_out_in_file_order_in_batches() -> None:
    body = "".join(row(f"T{i}", "A", "B", str(i), "USD", "2020-01-01") for i in range(1, 8))
    batches = list(run(HEADER + "\n" + body).iter_accepted_batches(3))
    assert [len(batch) for batch in batches] == [3, 3, 1]
    assert [r.source_transaction_id for batch in batches for r in batch] == [
        f"T{i}" for i in range(1, 8)
    ]


def test_validation_is_deterministic() -> None:
    body = row("T1", "A", "B", "x", "USD", "2020-01-01") + row(
        "T2", "A", "B", "1", "USD", "2020-01-01"
    )
    first, second = run(HEADER + "\n" + body), run(HEADER + "\n" + body)
    assert issue_summary(first) == issue_summary(second)
    assert accepted(first) == accepted(second)
