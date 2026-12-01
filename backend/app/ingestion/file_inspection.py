"""Decide from a small sample whether an uploaded file is acceptable comma-separated text.

The decision is made from the content, never from the file name or declared content type.
Nothing here evaluates the content; it is only decoded and split into fields.
Pure domain code: no framework imports.
"""

import codecs
import csv
import io
import re
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Protocol

SAMPLE_SIZE_BYTES = 64 * 1024
MAXIMUM_SAMPLED_DATA_ROWS = 50

# Control characters other than TAB, LF and CR: a strong sign of binary data.
_BINARY_CONTROL_BYTES = re.compile(rb"[\x00-\x08\x0b\x0c\x0e-\x1f]")


class _CsvRows(Protocol):
    """The part of csv.reader's interface used here (its concrete type is private)."""

    line_num: int

    def __iter__(self) -> Iterator[list[str]]: ...

    def __next__(self) -> list[str]: ...


class UnsupportedFileContentError(Exception):
    """The file is not acceptable CSV. The message is safe to show to the uploader."""


@dataclass(frozen=True)
class CsvInspection:
    header: tuple[str, ...]
    sampled_data_row_count: int


def inspect_csv_sample(sample: bytes, *, is_whole_file: bool) -> CsvInspection:
    """Validate the first bytes of a file. `is_whole_file` is False when the sample is a prefix."""
    if not sample:
        raise UnsupportedFileContentError("the file is empty")
    if _BINARY_CONTROL_BYTES.search(sample):
        raise UnsupportedFileContentError("the file contains binary data, not text")

    text = _decode_utf8(sample, is_whole_file=is_whole_file)
    if not is_whole_file:
        last_newline = text.rfind("\n")
        if last_newline == -1:
            raise UnsupportedFileContentError("the header row is too long or missing")
        text = text[: last_newline + 1]  # drop the possibly cut-off final row

    reader = csv.reader(io.StringIO(text, newline=""), delimiter=",", strict=True)
    try:
        header = _read_header(reader)
        sampled_rows = _check_rows_match_header(reader, len(header))
    except csv.Error as error:
        raise UnsupportedFileContentError(f"the file is not well-formed CSV ({error})") from None
    return CsvInspection(header=tuple(header), sampled_data_row_count=sampled_rows)


def _decode_utf8(sample: bytes, *, is_whole_file: bool) -> str:
    decoder = codecs.getincrementaldecoder("utf-8-sig")(errors="strict")
    try:
        # With a prefix, a multi-byte character cut at the end is not an error.
        return decoder.decode(sample, final=is_whole_file)
    except UnicodeDecodeError:
        raise UnsupportedFileContentError("the file is not valid UTF-8 text") from None


def _read_header(reader: _CsvRows) -> list[str]:
    try:
        header = next(reader)
    except StopIteration:
        raise UnsupportedFileContentError("the file has no header row") from None
    if not header or all(not name.strip() for name in header):
        raise UnsupportedFileContentError("the first line must be a header row")
    if len(header) < 2:  # a one-column header almost always means the wrong delimiter
        raise UnsupportedFileContentError(
            "the header has a single column; the file must be comma-separated"
        )
    if any(not name.strip() for name in header):
        raise UnsupportedFileContentError("the header contains an empty column name")
    duplicates = sorted({name for name in header if header.count(name) > 1})
    if duplicates:
        raise UnsupportedFileContentError(
            f"the header repeats column name(s): {', '.join(duplicates)}"
        )
    return header


def _check_rows_match_header(reader: _CsvRows, column_count: int) -> int:
    checked_rows = 0
    for row in reader:
        if not row:  # blank line
            continue
        if len(row) != column_count:
            raise UnsupportedFileContentError(
                f"line {reader.line_num} has {len(row)} columns but the header has {column_count}"
            )
        checked_rows += 1
        if checked_rows >= MAXIMUM_SAMPLED_DATA_ROWS:
            break
    return checked_rows
