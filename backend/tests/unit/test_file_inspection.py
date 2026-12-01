import pytest

from app.ingestion.file_inspection import (
    SAMPLE_SIZE_BYTES,
    UnsupportedFileContentError,
    inspect_csv_sample,
)

GOOD = b"id,from,to\n1,a,b\n2,b,c\n"


def reject(sample: bytes, *, whole: bool = True) -> str:
    with pytest.raises(UnsupportedFileContentError) as raised:
        inspect_csv_sample(sample, is_whole_file=whole)
    return str(raised.value)


def test_good_file_returns_header_and_sampled_row_count() -> None:
    inspection = inspect_csv_sample(GOOD, is_whole_file=True)
    assert inspection.header == ("id", "from", "to")
    assert inspection.sampled_data_row_count == 2


def test_utf8_byte_order_mark_is_accepted_and_not_part_of_the_first_column() -> None:
    inspection = inspect_csv_sample(b"\xef\xbb\xbf" + GOOD, is_whole_file=True)
    assert inspection.header[0] == "id"


def test_crlf_line_endings_and_quoted_fields_are_accepted() -> None:
    sample = b'id,note,x\r\n1,"hello, world",3\r\n2,"line1\nline2",4\r\n'
    assert inspect_csv_sample(sample, is_whole_file=True).sampled_data_row_count == 2


def test_header_only_file_is_accepted() -> None:
    assert inspect_csv_sample(b"a,b,c\n", is_whole_file=True).sampled_data_row_count == 0


def test_blank_lines_between_rows_are_ignored() -> None:
    assert inspect_csv_sample(b"a,b\n1,2\n\n3,4\n", is_whole_file=True).sampled_data_row_count == 2


def test_empty_file_is_rejected() -> None:
    assert "empty" in reject(b"")


@pytest.mark.parametrize(
    "binary",
    [b"a,b\n1,\x00\n", b"\x89PNG\r\n\x1a\n\x00\x00", b"a,b\n1,\x07\n", b"PK\x03\x04\x14\x00"],
)
def test_binary_content_is_rejected(binary: bytes) -> None:
    assert "binary" in reject(binary)


def test_text_that_is_not_utf8_is_rejected() -> None:
    assert "UTF-8" in reject("id,name\n1,Café\n".encode("latin-1"))


def test_multibyte_character_cut_at_the_end_of_a_prefix_is_not_an_error() -> None:
    complete_rows = b"id,name\n1,ab\n"
    cut_character = "é".encode()[:1]  # first byte of a two-byte character
    inspect_csv_sample(complete_rows + b"2," + cut_character, is_whole_file=False)


def test_same_cut_in_a_whole_file_is_an_error() -> None:
    assert "UTF-8" in reject(b"id,name\n1,ab\n2," + "é".encode()[:1], whole=True)


def test_prefix_ignores_the_possibly_cut_off_last_row() -> None:
    inspection = inspect_csv_sample(b"a,b\n1,2\n3,", is_whole_file=False)  # last row incomplete
    assert inspection.sampled_data_row_count == 1


def test_prefix_without_any_newline_is_rejected() -> None:
    assert "header" in reject(b"a," * 10, whole=False)


@pytest.mark.parametrize("single_column", [b"a;b;c\n1;2;3\n", b"a\tb\tc\n1\t2\t3\n", b"name\nx\n"])
def test_single_column_header_means_wrong_delimiter(single_column: bytes) -> None:
    assert "comma-separated" in reject(single_column)


def test_blank_first_line_is_rejected() -> None:
    assert "header" in reject(b"\n\na,b\n1,2\n")


def test_empty_column_name_is_rejected() -> None:
    assert "empty column name" in reject(b"a,,c\n1,2,3\n")


def test_duplicate_column_names_are_rejected() -> None:
    assert "repeats" in reject(b"a,b,a\n1,2,3\n")


def test_row_with_too_few_or_too_many_columns_is_rejected() -> None:
    assert "line 3" in reject(b"a,b,c\n1,2,3\n4,5\n")
    assert "line 2" in reject(b"a,b,c\n1,2,3,4\n")


def test_unterminated_quote_is_reported_as_malformed() -> None:
    assert "well-formed" in reject(b'a,b\n1,"unterminated\n')


def test_html_is_not_csv() -> None:
    reject(b"<!DOCTYPE html><html><body>hi</body></html>")


def test_spreadsheet_formulas_are_just_text_and_are_accepted_unchanged() -> None:
    sample = b'a,b\n=HYPERLINK("http://x"),+1\n@SUM(1),-2\n'
    assert inspect_csv_sample(sample, is_whole_file=True).sampled_data_row_count == 2


def test_only_the_first_rows_are_examined() -> None:
    body = b"a,b\n" + b"1,2\n" * 1000 + b"bad\n"
    assert inspect_csv_sample(body, is_whole_file=True).sampled_data_row_count == 50


def test_sample_constant_is_reasonable() -> None:
    assert SAMPLE_SIZE_BYTES >= 4096
