"""
Copyright (c) Modding Forge
"""

import datetime
import stat
from pathlib import PurePosixPath
from typing import ClassVar, Optional

from pydantic import BaseModel


class ArchiveEntry(BaseModel, frozen=True):
    """
    Describes a file or directory in an archive.
    """

    _POSIX_ATTRIBUTE: ClassVar[int] = 0x8000
    """Tells that the upper 16 bits of the attributes contain a POSIX mode."""

    index: int
    """The zero-based index in the archive."""

    path: str
    """The path inside of the archive. It may use `/` or a backslash as separator."""

    is_directory: bool
    """Whether the entry is a directory."""

    size: int
    """The uncompressed size in bytes. 0 if it is unknown."""

    packed_size: int
    """The compressed size in bytes. 0 if it is unknown."""

    crc: Optional[int]
    """The CRC-32 checksum if it is stored in the archive."""

    attributes: int
    """The Windows file attributes. The upper 16 bits may contain a POSIX mode."""

    created_at: Optional[datetime.datetime]
    """The creation time in UTC if it is stored in the archive."""

    accessed_at: Optional[datetime.datetime]
    """The time of the last access in UTC if it is stored in the archive."""

    modified_at: Optional[datetime.datetime]
    """The modification time in UTC if it is stored in the archive."""

    method: Optional[str]
    """The compression method, e.g. `LZMA2:24`."""

    encrypted: bool
    """Whether the content is encrypted."""

    is_anti: bool
    """Whether the entry marks a file that is deleted by an update."""

    native_posix_mode: Optional[int] = None
    """The POSIX mode if the format stores it separately. Use `posix_mode` instead."""

    symlink_target: Optional[str] = None
    """The target if the entry is a symbolic link and the format stores it separately."""

    @property
    def name(self) -> str:
        """The name of the file or directory."""

        return PurePosixPath(self.path.replace("\\", "/")).name

    @property
    def suffix(self) -> str:
        """The lower-case file extension including the leading dot."""

        return PurePosixPath(self.path.replace("\\", "/")).suffix.lower()

    @property
    def modified_timestamp(self) -> Optional[float]:
        """The modification time as UNIX timestamp if it is stored in the archive."""

        return None if self.modified_at is None else self.modified_at.timestamp()

    @property
    def posix_mode(self) -> Optional[int]:
        """The POSIX mode if the file was added on Linux or macOS."""

        if self.native_posix_mode is not None:
            return self.native_posix_mode
        if self.attributes & ArchiveEntry._POSIX_ATTRIBUTE:
            return self.attributes >> 16
        return None

    @property
    def is_executable(self) -> bool:
        """Whether the owner may execute the file according to its POSIX mode."""

        return bool((self.posix_mode or 0) & stat.S_IXUSR)

    @property
    def is_symlink(self) -> bool:
        """Whether the entry is a symbolic link."""

        return self.symlink_target is not None or stat.S_ISLNK(self.posix_mode or 0)
