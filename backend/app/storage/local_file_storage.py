"""Stores uploaded files on the local disk under generated names.

Safety properties:
- File names are generated here (random UUID); user-supplied names are never used in paths.
- Every key is checked against a strict pattern before it is turned into a path, so a key such
  as "../../etc/passwd" can never escape the storage directory.
- A file is written to a temporary name and renamed into place only when complete, so readers
  never see half-written content.
- The size limit is enforced while streaming; an oversized upload leaves nothing behind.
"""

import hashlib
import os
import re
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO, Protocol

CHUNK_SIZE_BYTES = 1024 * 1024
_STORAGE_KEY_PATTERN = re.compile(r"^[0-9a-f]{32}\.csv$")


class FileTooLargeError(Exception):
    """The stream exceeded the allowed size."""


class InvalidStorageKeyError(ValueError):
    """The key is not one this storage could have generated."""


@dataclass(frozen=True)
class StoredFile:
    storage_key: str
    sha256_hex: str
    size_bytes: int


class FileStorage(Protocol):
    """What the application needs from file storage (a cloud implementation can replace it)."""

    def save(self, stream: BinaryIO, *, maximum_bytes: int) -> StoredFile: ...

    def read_prefix(self, storage_key: str, size_bytes: int) -> bytes: ...

    def open_for_reading(self, storage_key: str) -> BinaryIO: ...

    def delete(self, storage_key: str) -> None: ...


class LocalFileStorage:
    def __init__(self, root: Path) -> None:
        self._incoming_directory = root / "incoming"
        self._files_directory = root / "files"
        self._incoming_directory.mkdir(parents=True, exist_ok=True)
        self._files_directory.mkdir(parents=True, exist_ok=True)

    def save(self, stream: BinaryIO, *, maximum_bytes: int) -> StoredFile:
        storage_key = f"{uuid.uuid4().hex}.csv"
        partial_path = self._incoming_directory / f"{storage_key}.part"
        digest = hashlib.sha256()
        total_bytes = 0
        try:
            with partial_path.open("wb") as partial_file:
                while chunk := stream.read(CHUNK_SIZE_BYTES):
                    total_bytes += len(chunk)
                    if total_bytes > maximum_bytes:
                        raise FileTooLargeError(f"file exceeds {maximum_bytes} bytes")
                    digest.update(chunk)
                    partial_file.write(chunk)
                partial_file.flush()
                os.fsync(partial_file.fileno())
            os.replace(partial_path, self._path_for(storage_key))
        except BaseException:
            partial_path.unlink(missing_ok=True)
            raise
        return StoredFile(storage_key, digest.hexdigest(), total_bytes)

    def read_prefix(self, storage_key: str, size_bytes: int) -> bytes:
        with self._path_for(storage_key).open("rb") as stored_file:
            return stored_file.read(size_bytes)

    def open_for_reading(self, storage_key: str) -> BinaryIO:
        return self._path_for(storage_key).open("rb")

    def delete(self, storage_key: str) -> None:
        """Remove the file. Deleting a file that is already gone is not an error."""
        self._path_for(storage_key).unlink(missing_ok=True)

    def _path_for(self, storage_key: str) -> Path:
        if not _STORAGE_KEY_PATTERN.fullmatch(storage_key):
            raise InvalidStorageKeyError("invalid storage key")
        return self._files_directory / storage_key
