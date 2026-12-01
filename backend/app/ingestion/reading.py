"""Read an uploaded CSV file into a table of strings.

Polars does the parsing (fast, correct quoting). Every column is read as text so that nothing,
least of all money, is converted by the reader; exact parsing happens in `parsing`.
"""

from typing import BinaryIO

import polars as pl


class MalformedFileError(Exception):
    """The file is not usable CSV as a whole. The message is safe to show to users."""


class RowLimitExceededError(MalformedFileError):
    """The file has more data rows than the configured maximum."""


def read_raw_table(stream: BinaryIO, *, maximum_rows: int) -> pl.DataFrame:
    """Read the file with every column as a string.

    Behaviour worth knowing:
    - A row with MORE fields than the header makes the file malformed (data would be lost).
    - A row with fewer fields gets empty values for the rest, which validation then rejects.
    - Text that is not valid UTF-8 anywhere in the file makes the file malformed.
    - Blank lines come back as all-empty rows; validation ignores them.
    """
    try:
        table = pl.read_csv(
            stream,
            has_header=True,
            infer_schema=False,
            encoding="utf8",
            quote_char='"',
            truncate_ragged_lines=False,
            ignore_errors=False,
        )
    except pl.exceptions.NoDataError:
        raise MalformedFileError("the file is empty") from None
    except pl.exceptions.ComputeError as error:
        raise MalformedFileError(_explain_parse_error(str(error))) from None

    if table.height > maximum_rows:
        raise RowLimitExceededError(
            f"the file has {table.height} data rows; the maximum is {maximum_rows}"
        )
    return table


def _explain_parse_error(technical_message: str) -> str:
    lowered = technical_message.lower()
    if "utf-8" in lowered or "utf8" in lowered:
        return "the file contains text that is not valid UTF-8"
    if "more fields" in lowered:
        return "a row has more columns than the header"
    return "the file could not be read as CSV"
