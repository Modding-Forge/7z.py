"""
Copyright (c) Modding Forge
"""

from __future__ import annotations

import datetime
import os
import stat
import sys
from pathlib import Path
from typing import Optional

from pydantic import BaseModel, Field

_STORED_ATTRIBUTES: int = (
    stat.FILE_ATTRIBUTE_READONLY
    | stat.FILE_ATTRIBUTE_HIDDEN
    | stat.FILE_ATTRIBUTE_SYSTEM
    | stat.FILE_ATTRIBUTE_DIRECTORY
    | stat.FILE_ATTRIBUTE_ARCHIVE
)
"""Attributes that describe a file itself instead of its storage, e.g. in a cloud."""

_POSIX_ATTRIBUTE: int = 0x8000
"""Tells that the upper 16 bits of the attributes contain a POSIX mode."""


class ArchiveEntryInput(BaseModel):
    """
    Describes a file or directory to add to an archive.
    """

    source_path: Optional[Path] = None
    """The path to the source file. Not used if `content` is set."""

    archive_path: str
    """The path inside of the archive with `/` as separator."""

    is_directory: bool = False
    """Whether the entry is a directory."""

    size: int = 0
    """The uncompressed size in bytes."""

    attributes: int = stat.FILE_ATTRIBUTE_ARCHIVE
    """The Windows file attributes. The upper 16 bits may contain a POSIX mode."""

    modified_at: Optional[datetime.datetime] = None
    """The modification time. Naive values are interpreted as local time."""

    content: Optional[bytes] = Field(default=None, repr=False)
    """The content if it does not come from a file."""

    @classmethod
    def from_path(cls, source: Path, base: Optional[Path] = None) -> ArchiveEntryInput:
        """
        Creates an entry for an existing file or directory.

        Args:
            source (Path): Path to the file or directory.
            base (Optional[Path], optional):
                Directory that the path in the archive is relative to. Defaults to None,
                which only uses the name of the file.

        Returns:
            ArchiveEntryInput: The entry.

        Raises:
            OSError: If the file does not exist or cannot be accessed.
        """

        archive_path: str = source.name
        if base is not None and source.is_relative_to(base):
            archive_path = source.relative_to(base).as_posix()

        status: os.stat_result = source.stat()
        is_directory: bool = stat.S_ISDIR(status.st_mode)
        attributes: int
        if sys.platform == "win32":
            attributes = status.st_file_attributes & _STORED_ATTRIBUTES
        else:
            attributes = (
                stat.FILE_ATTRIBUTE_DIRECTORY
                if is_directory
                else stat.FILE_ATTRIBUTE_ARCHIVE
            )
            attributes |= _POSIX_ATTRIBUTE | status.st_mode << 16

        return cls(
            source_path=source,
            archive_path=archive_path,
            is_directory=is_directory,
            size=0 if is_directory else status.st_size,
            attributes=attributes,
            modified_at=datetime.datetime.fromtimestamp(status.st_mtime, datetime.UTC),
        )

    @classmethod
    def from_bytes(
        cls,
        content: bytes,
        archive_path: str,
        modified_at: Optional[datetime.datetime] = None,
    ) -> ArchiveEntryInput:
        """
        Creates an entry for content in memory.

        Args:
            content (bytes): Content of the file.
            archive_path (str): Path inside of the archive.
            modified_at (Optional[datetime.datetime], optional):
                Modification time. Defaults to None.

        Returns:
            ArchiveEntryInput: The entry.
        """

        return cls(
            archive_path=archive_path,
            size=len(content),
            content=content,
            modified_at=modified_at,
        )

    @property
    def posix_mode(self) -> Optional[int]:
        """The POSIX mode if the attributes contain one."""

        return self.attributes >> 16 if self.attributes & _POSIX_ATTRIBUTE else None
