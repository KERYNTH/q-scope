import hashlib
import io
import re
from pathlib import Path

import pytest

from app.storage.local_file_storage import (
    CHUNK_SIZE_BYTES,
    FileTooLargeError,
    InvalidStorageKeyError,
    LocalFileStorage,
)

KEY_PATTERN = re.compile(r"^[0-9a-f]{32}\.csv$")


def files_under(root: Path) -> list[Path]:
    return sorted(path for path in root.rglob("*") if path.is_file())


def test_saved_file_has_generated_name_correct_hash_and_size(tmp_path: Path) -> None:
    storage = LocalFileStorage(tmp_path)
    content = b"a,b\n1,2\n" * 1000
    stored = storage.save(io.BytesIO(content), maximum_bytes=10**6)

    assert KEY_PATTERN.fullmatch(stored.storage_key)
    assert stored.size_bytes == len(content)
    assert stored.sha256_hex == hashlib.sha256(content).hexdigest()
    assert storage.read_prefix(stored.storage_key, 5) == content[:5]
    with storage.open_for_reading(stored.storage_key) as handle:
        assert handle.read() == content


def test_two_saves_never_share_a_key(tmp_path: Path) -> None:
    storage = LocalFileStorage(tmp_path)
    first = storage.save(io.BytesIO(b"same"), maximum_bytes=100)
    second = storage.save(io.BytesIO(b"same"), maximum_bytes=100)
    assert first.storage_key != second.storage_key
    assert first.sha256_hex == second.sha256_hex


def test_file_exactly_at_the_limit_is_accepted(tmp_path: Path) -> None:
    stored = LocalFileStorage(tmp_path).save(io.BytesIO(b"x" * 100), maximum_bytes=100)
    assert stored.size_bytes == 100


def test_file_over_the_limit_is_rejected_and_leaves_nothing_behind(tmp_path: Path) -> None:
    storage = LocalFileStorage(tmp_path)
    with pytest.raises(FileTooLargeError):
        storage.save(io.BytesIO(b"x" * 101), maximum_bytes=100)
    assert files_under(tmp_path) == []


def test_limit_is_enforced_while_streaming_not_after(tmp_path: Path) -> None:
    class EndlessStream(io.RawIOBase):
        reads = 0

        def readable(self) -> bool:
            return True

        def read(self, size: int = -1) -> bytes:
            EndlessStream.reads += 1
            return b"x" * CHUNK_SIZE_BYTES

    with pytest.raises(FileTooLargeError):
        LocalFileStorage(tmp_path).save(EndlessStream(), maximum_bytes=CHUNK_SIZE_BYTES * 2)  # type: ignore[arg-type]
    assert EndlessStream.reads <= 3  # stopped promptly instead of reading forever
    assert files_under(tmp_path) == []


def test_a_failing_stream_leaves_no_partial_file(tmp_path: Path) -> None:
    class BrokenStream(io.RawIOBase):
        def readable(self) -> bool:
            return True

        def read(self, size: int = -1) -> bytes:
            raise OSError("connection reset")

    with pytest.raises(OSError, match="connection reset"):
        LocalFileStorage(tmp_path).save(BrokenStream(), maximum_bytes=100)  # type: ignore[arg-type]
    assert files_under(tmp_path) == []


@pytest.mark.parametrize(
    "hostile_key",
    [
        "../secret.csv",
        "..\\secret.csv",
        "/etc/passwd",
        "C:\\Windows\\win.ini",
        "0" * 32,  # missing extension
        "0" * 31 + ".csv",
        "G" * 32 + ".csv",
        ("0" * 32 + ".csv") + "/../x",
        "",
        "a/b.csv",
    ],
)
def test_keys_that_could_escape_the_directory_are_refused(tmp_path: Path, hostile_key: str) -> None:
    storage = LocalFileStorage(tmp_path)
    for operation in (
        lambda: storage.read_prefix(hostile_key, 10),
        lambda: storage.open_for_reading(hostile_key),
        lambda: storage.delete(hostile_key),
    ):
        with pytest.raises(InvalidStorageKeyError):
            operation()


def test_delete_removes_the_file_and_is_idempotent(tmp_path: Path) -> None:
    storage = LocalFileStorage(tmp_path)
    stored = storage.save(io.BytesIO(b"a,b\n"), maximum_bytes=100)
    storage.delete(stored.storage_key)
    storage.delete(stored.storage_key)  # already gone: no error
    assert files_under(tmp_path) == []
