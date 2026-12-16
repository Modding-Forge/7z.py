"""
Copyright (c) Modding Forge
"""

import io
from collections import deque
from typing import Any, Optional, override

from .pipe_buffer import PipeBuffer


class EntryPipe(io.RawIOBase):
    """
    Passes the content of an entry from the extracting thread to the reading thread.
    """

    __buffer: PipeBuffer
    __chunks: deque[memoryview]
    __is_complete: bool
    __is_discarded: bool
    __error: Optional[BaseException]
    __is_error_raised: bool

    def __init__(self, buffer: PipeBuffer) -> None:
        """
        Args:
            buffer (PipeBuffer): State that is shared by all pipes of the extraction.
        """

        super().__init__()
        self.__buffer = buffer
        self.__chunks = deque()
        self.__is_complete = False
        self.__is_discarded = False
        self.__error = None
        self.__is_error_raised = False

    @override
    def readable(self) -> bool:
        return True

    @override
    def write(self, data: Any) -> int:
        """
        Adds content. Waits while too much of it is unread.

        Args:
            data (Any): Content to add.

        Returns:
            int: Size of the content.

        Raises:
            InterruptedError: If the extraction was stopped by the reading thread.
        """

        buffer: PipeBuffer = self.__buffer
        with buffer.condition:
            buffer.condition.wait_for(
                lambda: (
                    buffer.size < PipeBuffer.MAX_SIZE
                    or self.__is_discarded
                    or buffer.is_stopped
                )
            )
            if buffer.is_stopped:
                raise InterruptedError("The extraction was stopped.")
            if not self.__is_discarded:
                self.__chunks.append(memoryview(data))
                buffer.size += len(data)
                buffer.condition.notify_all()
        return len(data)

    def finish(self, error: Optional[BaseException]) -> None:
        """
        Marks the content as complete. Does nothing if this already happened.

        Args:
            error (Optional[BaseException]):
                Error to raise after the content was read, if it is not valid.
        """

        with self.__buffer.condition:
            if not self.__is_complete:
                self.__is_complete = True
                self.__error = error
                self.__buffer.condition.notify_all()

    def __take_chunk(self, max_size: Optional[int] = None) -> memoryview:
        """
        Takes the next part of the content. Waits until it is available.

        Args:
            max_size (Optional[int], optional): Maximum size. Defaults to None.

        Returns:
            memoryview: Part of the content. Empty at the end.

        Raises:
            ValueError: If the archive was closed.
            BaseException: The error that made the content invalid.
        """

        buffer: PipeBuffer = self.__buffer
        with buffer.condition:
            buffer.condition.wait_for(
                lambda: self.__chunks or self.__is_complete or buffer.is_stopped
            )
            if self.__chunks:
                chunk: memoryview = self.__chunks.popleft()
                if max_size is not None and len(chunk) > max_size:
                    self.__chunks.appendleft(chunk[max_size:])
                    chunk = chunk[:max_size]
                buffer.size -= len(chunk)
                buffer.condition.notify_all()
                return chunk

            if self.__error is not None:
                self.__is_error_raised = True
                raise self.__error
            if not self.__is_complete:
                raise ValueError("The archive was closed.")
            return memoryview(b"")

    @override
    def readinto(self, buffer: Any) -> int:
        chunk: memoryview = self.__take_chunk(len(buffer))
        buffer[: len(chunk)] = chunk
        return len(chunk)

    @override
    def readall(self) -> bytes:
        chunks: list[memoryview] = []
        while chunk := self.__take_chunk():
            chunks.append(chunk)
        return b"".join(chunks)

    @override
    def close(self) -> None:
        """
        Discards the unread and all following content.
        """

        with self.__buffer.condition:
            if not self.__is_discarded:
                self.__is_discarded = True
                self.__buffer.size -= sum(map(len, self.__chunks))
                self.__chunks.clear()
                self.__buffer.condition.notify_all()
        super().close()

    @property
    def is_error_raised(self) -> bool:
        """Whether the reading thread was informed about the invalid content."""

        return self.__is_error_raised
