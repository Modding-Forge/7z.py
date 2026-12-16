"""
Copyright (c) Modding Forge
"""

from uuid import UUID

from pydantic import BaseModel


class ArchiveFormat(BaseModel, frozen=True):
    """
    Describes an archive format that is supported by 7-Zip.
    """

    name: str
    """The name of the format, e.g. `7z`, `zip` or `Rar5`."""

    extensions: tuple[str, ...]
    """The lower-case file extensions including the leading dot."""

    is_writable: bool
    """Whether archives of this format can be created."""

    class_id: UUID
    """The ID of the class that processes the format."""

    signatures: tuple[bytes, ...]
    """The byte sequences that identify the format. Empty for some formats."""

    signature_offset: int
    """The position of the signature in the file."""

    def matches_extension(self, file_name: str) -> bool:
        """
        Checks whether a file has an extension of this format.

        Args:
            file_name (str): Name of the file.

        Returns:
            bool: Whether the extension belongs to this format.
        """

        return file_name.lower().endswith(self.extensions)
