"""
Copyright (c) Modding Forge
"""

import time
from typing import Optional

from ..progress import ProgressInfo
from ..types import ProgressCallback


class ProgressTracker:
    """
    Calculates the progress of an operation and reports it to the caller.
    """

    __callback: Optional[ProgressCallback]
    __info: ProgressInfo
    __start_time: float

    def __init__(
        self,
        callback: Optional[ProgressCallback],
        total_files: int,
        is_compressing: bool,
    ) -> None:
        """
        Args:
            callback (Optional[ProgressCallback]): Function that receives the progress.
            total_files (int): Number of entries to process.
            is_compressing (bool): Whether an archive is created.
        """

        self.__callback = callback
        self.__info = ProgressInfo(total_files=total_files, is_compressing=is_compressing)
        self.__start_time = time.perf_counter()

    def set_total_bytes(self, total: int) -> None:
        """
        Sets the number of bytes to process.

        Args:
            total (int): Number of bytes.
        """

        self.__info.total_bytes = total

    def set_completed_bytes(self, completed: int) -> None:
        """
        Sets the number of processed bytes and reports the progress.

        Args:
            completed (int): Number of bytes.
        """

        self.__info.completed_bytes = completed
        self.__report()

    def set_current_file(self, path: str) -> None:
        """
        Sets the entry that is processed.

        Args:
            path (str): Archive-relative path of the entry.
        """

        self.__info.current_file = path

    def complete_file(self) -> None:
        """
        Counts an entry as processed and reports the progress.
        """

        self.__info.completed_files += 1
        self.__report()

    def __report(self) -> None:
        """
        Updates the derived values and calls the callback.
        """

        if self.__callback is None:
            return

        info: ProgressInfo = self.__info
        info.elapsed_seconds = time.perf_counter() - self.__start_time
        if info.elapsed_seconds > 0:
            info.speed_bytes_per_sec = info.completed_bytes / info.elapsed_seconds

        info.remaining_seconds = None
        if info.total_bytes > 0:
            info.percent = min(100.0, info.completed_bytes / info.total_bytes * 100)
            if info.speed_bytes_per_sec > 0:
                remaining_bytes: int = max(0, info.total_bytes - info.completed_bytes)
                info.remaining_seconds = remaining_bytes / info.speed_bytes_per_sec
        elif info.total_files > 0:
            info.percent = min(100.0, info.completed_files / info.total_files * 100)

        self.__callback(info)
