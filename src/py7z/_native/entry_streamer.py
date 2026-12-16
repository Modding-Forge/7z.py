"""
Copyright (c) Modding Forge
"""

import io
import sys
from collections import deque
from collections.abc import Callable, Generator
from threading import Thread
from typing import BinaryIO, ClassVar, Optional, override

from ..entry import ArchiveEntry
from .entry_pipe import EntryPipe
from .extraction_target import ExtractionTarget
from .pipe_buffer import PipeBuffer


class EntryStreamer(ExtractionTarget):
    """
    Provides the extracted entries as readable streams.

    7-Zip pushes the content of all entries in one go, while the caller wants to pull it.
    Therefore, the extraction runs in a separate thread that pauses while enough unread
    content is buffered.
    """

    __MAX_PENDING_ENTRIES: ClassVar[int] = 256
    __READ_SIZE: ClassVar[int] = 64 * 1024

    __buffer: PipeBuffer
    __pending: deque[tuple[ArchiveEntry, EntryPipe]]
    __current_pipe: Optional[EntryPipe]
    __failed_pipe: Optional[EntryPipe]
    __error: Optional[BaseException]
    __is_done: bool
    __thread: Thread

    def __init__(self, extract: Callable[[ExtractionTarget], None]) -> None:
        """
        Args:
            extract (Callable[[ExtractionTarget], None]):
                Function that extracts the entries to the passed target.
        """

        self.__buffer = PipeBuffer()
        self.__pending = deque()
        self.__current_pipe = None
        self.__failed_pipe = None
        self.__error = None
        self.__is_done = False
        # A forgotten iterator must not prevent the interpreter from exiting.
        self.__thread = Thread(
            target=self.__run, args=(extract,), name="py7z-streamer", daemon=True
        )

    def __run(self, extract: Callable[[ExtractionTarget], None]) -> None:
        """
        Extracts the entries in the separate thread.

        Args:
            extract (Callable[[ExtractionTarget], None]): Function to run.
        """

        error: Optional[BaseException] = None
        try:
            extract(self)
        except BaseException as ex:
            error = ex

        with self.__buffer.condition:
            if self.__current_pipe is not None:
                self.__failed_pipe = self.__failed_pipe or self.__current_pipe
                self.__current_pipe.finish(error)
            self.__error = error
            self.__is_done = True
            self.__buffer.condition.notify_all()

    @override
    def open(self, entry: ArchiveEntry) -> Optional[BinaryIO]:
        if entry.is_directory:
            return None

        pipe = EntryPipe(self.__buffer)
        with self.__buffer.condition:
            self.__buffer.condition.wait_for(
                lambda: (
                    len(self.__pending) < EntryStreamer.__MAX_PENDING_ENTRIES
                    or self.__buffer.is_stopped
                )
            )
            if self.__buffer.is_stopped:
                raise InterruptedError("The extraction was stopped.")
            self.__current_pipe = pipe
            self.__pending.append((entry, pipe))
            self.__buffer.condition.notify_all()
        return pipe  # type: ignore[return-value]  # Only its write method is used.

    @override
    def finish(self, entry: ArchiveEntry, error: Optional[Exception]) -> None:
        if self.__current_pipe is not None:
            if error is not None:
                self.__failed_pipe = self.__failed_pipe or self.__current_pipe
            self.__current_pipe.finish(error)
            self.__current_pipe = None

    @override
    def close(self) -> None:
        pass

    def stream(self) -> Generator[tuple[ArchiveEntry, BinaryIO], None, None]:
        """
        Starts the extraction and iterates over the entries.

        Yields:
            tuple[ArchiveEntry, BinaryIO]:
                An entry and its content. The stream is closed when the iteration
                continues.

        Raises:
            ValueError: If the archive was closed during the iteration.
            BaseException: The first error of the extraction, unless reading the content
                of the entry already raised it.
        """

        self.__thread.start()
        try:
            while True:
                with self.__buffer.condition:
                    self.__buffer.condition.wait_for(
                        lambda: (
                            self.__pending or self.__is_done or self.__buffer.is_stopped
                        )
                    )
                    if self.__buffer.is_stopped:
                        raise ValueError("The archive was closed.")
                    if not self.__pending:
                        break
                    entry, pipe = self.__pending.popleft()
                    self.__buffer.condition.notify_all()
                with io.BufferedReader(pipe, EntryStreamer.__READ_SIZE) as stream:
                    yield entry, stream
        finally:
            self.stop()

        is_error_raised: bool = (
            self.__failed_pipe is not None and self.__failed_pipe.is_error_raised
        )
        if self.__error is not None and not is_error_raised:
            raise self.__error

    def stop(self) -> None:
        """
        Stops the extraction and waits for the end of the thread.
        """

        with self.__buffer.condition:
            self.__buffer.is_stopped = not self.__is_done
            self.__buffer.condition.notify_all()
        # Threads cannot be joined anymore while the interpreter shuts down.
        if self.__thread.is_alive() and not sys.is_finalizing():
            self.__thread.join()
