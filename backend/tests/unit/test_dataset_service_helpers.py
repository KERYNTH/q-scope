import pytest

from app.services.dataset_service import sanitize_display_file_name

WINDOWS_TRAVERSAL = "..\\..\\windows\\system32\\x.csv"
WINDOWS_ABSOLUTE = "C:\\Users\\me\\file.csv"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (None, None),
        ("", None),
        ("   ", None),
        ("data.csv", "data.csv"),
        ("../../etc/passwd.csv", "passwd.csv"),
        (WINDOWS_TRAVERSAL, "x.csv"),
        (WINDOWS_ABSOLUTE, "file.csv"),
        ("dir/sub/report.csv", "report.csv"),
        ("tab\there\x00.csv", "tabhere.csv"),
        ("line\nbreak\r.csv", "linebreak.csv"),
        ("trailing/", None),
        ("é accent.csv", "é accent.csv"),
        ("x" * 300, "x" * 255),
    ],
)
def test_display_file_name_is_cleaned(raw: str | None, expected: str | None) -> None:
    assert sanitize_display_file_name(raw) == expected
