"""Exact parsing of amounts and timestamps.

Both functions reject what they cannot represent exactly instead of rounding, guessing a format
or guessing units. No floating point is ever used for money.
"""

import re
from datetime import UTC, datetime
from decimal import Context, Decimal, InvalidOperation

from app.ingestion.rules import INVALID_DECIMAL, INVALID_TIMESTAMP, NEGATIVE_AMOUNT

AMOUNT_DECIMAL_PLACES = 4
MAXIMUM_AMOUNT_INTEGER_DIGITS = 16
MINIMUM_PLAUSIBLE_YEAR = 1900
MAXIMUM_PLAUSIBLE_YEAR = 2200

# ASCII digits only: Python's Decimal would otherwise also accept other scripts' digits,
# underscores, exponents, "NaN" and "Infinity".
_AMOUNT_PATTERN = re.compile(r"^([+-]?)([0-9]+(?:\.[0-9]+)?|\.[0-9]+)$")
_QUANTUM = Decimal(1).scaleb(-AMOUNT_DECIMAL_PLACES)
_EXACT_CONTEXT = Context(prec=60)


class FieldParseError(Exception):
    """A value cannot be accepted. `error_code` is one of the codes in `rules`."""

    def __init__(self, error_code: str, message: str) -> None:
        super().__init__(message)
        self.error_code = error_code
        self.message = message


def parse_amount(text: str) -> Decimal:
    """Parse a non-negative decimal with at most 4 decimal places and 16 integer digits.

    Surrounding spaces are ignored. Trailing zeros beyond 4 places are fine because nothing is
    lost ("10.50000" is exactly 10.5); any other extra precision is rejected, never rounded.
    """
    match = _AMOUNT_PATTERN.match(text.strip())
    if match is None:
        raise FieldParseError(
            INVALID_DECIMAL,
            "amount must be a plain decimal number such as 12.50 (no thousands separators, "
            "exponent or currency symbol)",
        )
    sign, digits = match.groups()
    value = Decimal(digits)
    if sign == "-" and value != 0:
        raise FieldParseError(NEGATIVE_AMOUNT, "amount must not be negative")
    try:
        quantized = value.quantize(_QUANTUM, context=_EXACT_CONTEXT)
    except InvalidOperation:  # pragma: no cover - only for absurdly long inputs
        raise FieldParseError(INVALID_DECIMAL, "amount has too many digits") from None
    if quantized != value:
        raise FieldParseError(
            INVALID_DECIMAL,
            f"amount has more than {AMOUNT_DECIMAL_PLACES} decimal places and would lose precision",
        )
    if quantized.adjusted() >= MAXIMUM_AMOUNT_INTEGER_DIGITS:
        raise FieldParseError(
            INVALID_DECIMAL,
            f"amount has more than {MAXIMUM_AMOUNT_INTEGER_DIGITS} integer digits",
        )
    return quantized


def parse_timestamp(text: str, naive_timestamp_policy: str) -> datetime:
    """Parse an ISO-8601 timestamp into a timezone-aware UTC datetime.

    - With an offset or "Z" the instant is converted to UTC.
    - Without one (including a plain date) the policy decides; "assume_utc" reads it as UTC.
    - Other formats (day/month order ambiguity, epoch seconds or milliseconds) are rejected:
      guessing would silently produce wrong times.
    """
    try:
        parsed = datetime.fromisoformat(text.strip())
        if parsed.tzinfo is None:
            if naive_timestamp_policy != "assume_utc":  # pragma: no cover - single policy today
                raise FieldParseError(INVALID_TIMESTAMP, "timestamp must include a timezone")
            parsed = parsed.replace(tzinfo=UTC)
        parsed = parsed.astimezone(UTC)
    except FieldParseError:
        raise
    except (ValueError, OverflowError):
        raise FieldParseError(
            INVALID_TIMESTAMP,
            "timestamp must be ISO-8601, for example 2020-03-01T10:15:00Z or 2020-03-01",
        ) from None
    if not MINIMUM_PLAUSIBLE_YEAR <= parsed.year <= MAXIMUM_PLAUSIBLE_YEAR:
        raise FieldParseError(
            INVALID_TIMESTAMP,
            f"timestamp year must be between {MINIMUM_PLAUSIBLE_YEAR} and {MAXIMUM_PLAUSIBLE_YEAR}",
        )
    return parsed
