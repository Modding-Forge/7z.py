"""
Copyright (c) Modding Forge
"""

from abc import ABC, abstractmethod
from typing import BinaryIO, Optional

from ..entry import ArchiveEntry


class ExtractionTarget(ABC):
    """
    Receives the content of extracted entries.
    """

    @abstractmethod
    def open(self, entry: ArchiveEntry) -> Optional[BinaryIO]:
        """
        Opens the file that receives the content of an entry.

        Args:
            entry (ArchiveEntry): Entry that is about to be extracted.

        Returns:
            Optional[BinaryIO]: Writable file or `None` to skip the entry.
        """

    @abstractmethod
    def finish(self, entry: ArchiveEntry, error: Optional[Exception]) -> None:
        """
        Completes an entry after its content was written.

        Args:
            entry (ArchiveEntry): Entry that was extracted or skipped.
            error (Optional[Exception]): The error if the content is not valid.
        """

    @abstractmethod
    def close(self) -> None:
        """
        Frees the resources of entries that were not completed because of an error.
        """
