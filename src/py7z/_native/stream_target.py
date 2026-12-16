"""
Copyright (c) Modding Forge
"""

from typing import BinaryIO, Optional, override

from ..entry import ArchiveEntry
from ..types import StreamFactory
from .extraction_target import ExtractionTarget


class StreamTarget(ExtractionTarget):
    """
    Extracts entries to files that are provided and closed by the caller.
    """

    __stream_factory: StreamFactory

    def __init__(self, stream_factory: StreamFactory) -> None:
        """
        Args:
            stream_factory (StreamFactory):
                Returns the writable file for an entry or `None` to skip it.
        """

        self.__stream_factory = stream_factory

    @override
    def open(self, entry: ArchiveEntry) -> Optional[BinaryIO]:
        return None if entry.is_directory else self.__stream_factory(entry)

    @override
    def finish(self, entry: ArchiveEntry, error: Optional[Exception]) -> None:
        pass

    @override
    def close(self) -> None:
        pass
