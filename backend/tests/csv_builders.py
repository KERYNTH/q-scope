"""Builders for small CSV files used in upload tests."""

import csv
import io

CANONICAL_HEADER = [
    "transaction_id",
    "source_account",
    "destination_account",
    "amount",
    "currency",
    "timestamp",
]


def build_csv(
    rows: list[list[str]] | None = None, header: list[str] | None = None, *, bom: bool = False
) -> bytes:
    """A well-formed CSV. By default: the canonical header and three transaction rows."""
    header = header or CANONICAL_HEADER
    rows = (
        rows
        if rows is not None
        else [
            ["T1", "A", "B", "10.50", "USD", "2020-01-01T10:00:00Z"],
            ["T2", "B", "C", "5.00", "USD", "2020-01-02T10:00:00Z"],
            ["T3", "A", "B", "7.25", "EUR", "2020-01-03T10:00:00Z"],
        ]
    )
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(header)
    writer.writerows(rows)
    encoded = buffer.getvalue().encode("utf-8")
    return (b"\xef\xbb\xbf" + encoded) if bom else encoded
