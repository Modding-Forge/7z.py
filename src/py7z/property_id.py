"""
Copyright (c) Modding Forge
"""

from enum import IntEnum


class PropertyId(IntEnum):
    """
    IDs of the properties of archives and their entries.

    Not every format provides all of them.
    """

    PATH = 3
    """Archive-relative path."""

    IS_DIRECTORY = 6
    """Whether an entry is a directory."""

    SIZE = 7
    """Uncompressed size in bytes."""

    PACKED_SIZE = 8
    """Compressed size in bytes."""

    ATTRIBUTES = 9
    """Windows file attributes."""

    CREATED_AT = 10
    """Creation time."""

    ACCESSED_AT = 11
    """Time of the last access."""

    MODIFIED_AT = 12
    """Time of the last modification."""

    SOLID = 13
    """Whether files are compressed together."""

    ENCRYPTED = 15
    """Whether the content is encrypted."""

    CRC = 19
    """CRC-32 checksum."""

    IS_ANTI = 21
    """Whether an entry marks a deleted file."""

    METHOD = 22
    """Compression method."""

    COMMENT = 28
    """Comment."""

    PHYSICAL_SIZE = 44
    """Size of the archive file in bytes."""

    POSIX_MODE = 53
    """Mode of files that were added on Linux or macOS."""

    SYMLINK = 54
    """Target of a symbolic link."""

    ERROR_FLAGS = 71
    """Problems that were found while opening an archive."""
