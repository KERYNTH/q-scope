from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal

import pytest

from app.ingestion.parsing import FieldParseError, parse_amount, parse_timestamp
from app.ingestion.rules import INVALID_DECIMAL, INVALID_TIMESTAMP, NEGATIVE_AMOUNT


def amount_error(text: str) -> str:
    with pytest.raises(FieldParseError) as raised:
        parse_amount(text)
    return raised.value.error_code


def timestamp_error(text: str) -> str:
    with pytest.raises(FieldParseError) as raised:
        parse_timestamp(text, "assume_utc")
    return raised.value.error_code


# ---- amounts ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("0", "0.0000"),
        ("0.0001", "0.0001"),
        ("10", "10.0000"),
        ("10.5", "10.5000"),
        ("10.50", "10.5000"),
        ("  12.25  ", "12.2500"),
        ("+7", "7.0000"),
        (".5", "0.5000"),
        ("007.10", "7.1000"),
        ("10.50000", "10.5000"),  # extra zeros lose nothing, so they are accepted
        ("0.1000000000", "0.1000"),
        ("1234567890123456", "1234567890123456.0000"),  # 16 integer digits: the maximum
        ("1234567890123456.9999", "1234567890123456.9999"),
        ("-0", "0.0000"),  # zero has no sign
        ("-0.00", "0.0000"),
    ],
)
def test_valid_amounts_are_parsed_exactly(text: str, expected: str) -> None:
    assert parse_amount(text) == Decimal(expected)
    assert str(parse_amount(text)) == expected


def test_amounts_are_exact_where_floats_are_not() -> None:
    assert float("0.1") + float("0.2") != float("0.3")  # the reason money never uses floats
    assert parse_amount("0.1") + parse_amount("0.2") == parse_amount("0.3")


@pytest.mark.parametrize(
    "text",
    [
        "",
        " ",
        "abc",
        "ten",
        "1,000.50",
        "1 000",
        "12.",
        "1.2.3",
        "--5",
        "+-5",
        "$10",
        "10$",
        "1e3",
        "1E3",
        "1e-3",
        "NaN",
        "nan",
        "Infinity",
        "-Infinity",
        "inf",
        "1_000",
        "١٢٣",  # Arabic-Indic digits: valid for Python's Decimal, rejected here on purpose
        "１２",  # full-width digits
        "0x10",
        "10 20",
        "10.5.0",
        "٫٥",
    ],
)
def test_text_that_is_not_a_plain_decimal_is_rejected(text: str) -> None:
    assert amount_error(text) == INVALID_DECIMAL


@pytest.mark.parametrize("text", ["-5", "-0.0001", "-1234.5", " -3 "])
def test_negative_amounts_are_reported_as_negative(text: str) -> None:
    assert amount_error(text) == NEGATIVE_AMOUNT


@pytest.mark.parametrize("text", ["0.00001", "1.23456", "0.12345", "10.00001", "5.00005"])
def test_extra_precision_is_rejected_never_rounded(text: str) -> None:
    assert amount_error(text) == INVALID_DECIMAL


@pytest.mark.parametrize("text", ["12345678901234567", "99999999999999999.5", "1" + "0" * 20])
def test_more_than_sixteen_integer_digits_is_rejected(text: str) -> None:
    assert amount_error(text) == INVALID_DECIMAL


def test_a_huge_input_is_rejected_without_crashing() -> None:
    assert amount_error("9" * 5000) == INVALID_DECIMAL
    assert amount_error("0." + "0" * 5000 + "1") == INVALID_DECIMAL


# ---- timestamps ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("2020-03-01T10:15:00Z", datetime(2020, 3, 1, 10, 15, tzinfo=UTC)),
        ("2020-03-01T10:15:00+00:00", datetime(2020, 3, 1, 10, 15, tzinfo=UTC)),
        ("2020-03-01T10:15:00+05:30", datetime(2020, 3, 1, 4, 45, tzinfo=UTC)),
        ("2020-03-01T10:15:00-08:00", datetime(2020, 3, 1, 18, 15, tzinfo=UTC)),
        ("2020-03-01T23:59:59+14:00", datetime(2020, 3, 1, 9, 59, 59, tzinfo=UTC)),
        ("2020-03-01T00:00:00-12:00", datetime(2020, 3, 1, 12, 0, tzinfo=UTC)),
        ("2020-03-01 10:15:00", datetime(2020, 3, 1, 10, 15, tzinfo=UTC)),  # naive -> UTC
        ("2020-03-01T10:15:00", datetime(2020, 3, 1, 10, 15, tzinfo=UTC)),  # naive -> UTC
        ("2020-03-01", datetime(2020, 3, 1, 0, 0, tzinfo=UTC)),  # date only -> UTC midnight
        ("2020-03-01T10:15:00.250Z", datetime(2020, 3, 1, 10, 15, 0, 250000, tzinfo=UTC)),
        ("20200301T101500Z", datetime(2020, 3, 1, 10, 15, tzinfo=UTC)),
        ("  2020-03-01T10:15:00Z  ", datetime(2020, 3, 1, 10, 15, tzinfo=UTC)),
        ("2020-02-29T12:00:00Z", datetime(2020, 2, 29, 12, 0, tzinfo=UTC)),  # leap day
        ("2020-12-31T23:30:00-01:00", datetime(2021, 1, 1, 0, 30, tzinfo=UTC)),  # crosses a year
        ("1900-01-01", datetime(1900, 1, 1, tzinfo=UTC)),
        ("2200-12-31T23:59:59Z", datetime(2200, 12, 31, 23, 59, 59, tzinfo=UTC)),
    ],
)
def test_valid_timestamps_become_utc(text: str, expected: datetime) -> None:
    parsed = parse_timestamp(text, "assume_utc")
    assert parsed == expected
    assert parsed.utcoffset() == timedelta(0)
    assert parsed.tzinfo is not None


def test_same_instant_in_different_zones_is_equal() -> None:
    first = parse_timestamp("2020-06-01T12:00:00Z", "assume_utc")
    second = parse_timestamp("2020-06-01T14:00:00+02:00", "assume_utc")
    third = parse_timestamp("2020-06-01T07:00:00-05:00", "assume_utc")
    assert first == second == third


@pytest.mark.parametrize(
    "text",
    [
        "",
        " ",
        "not a date",
        "03/04/2020",
        "3/4/20",
        "04-03-2020",
        "March 1 2020",
        "1583056800",
        "1583056800000",  # epoch seconds and milliseconds: units would be a guess
        "2020-13-01",
        "2020-00-10",
        "2020-02-30",
        "2021-02-29",  # impossible dates
        "2020-03-01T25:00:00Z",
        "2020-03-01T10:61:00Z",
        "2020-03-01T23:59:60Z",
        "2020-03-01T10:15:00+25:00",
        "2020-03-01T10:15:00 UTC",
        "2020-03-01T10:15:00 PST",
        "0001-01-01",
        "0000-12-31",
        "1899-12-31",
        "2201-01-01",
        "9999-12-31T23:59:59Z",
        "T10:15:00",
        "10:15:00",
    ],
)
def test_unparseable_or_implausible_timestamps_are_rejected(text: str) -> None:
    assert timestamp_error(text) == INVALID_TIMESTAMP


def test_an_offset_that_overflows_the_calendar_is_rejected_not_raised() -> None:
    far_edge = datetime(1, 1, 1, tzinfo=timezone(timedelta(hours=14))).isoformat()
    assert timestamp_error(far_edge) == INVALID_TIMESTAMP
