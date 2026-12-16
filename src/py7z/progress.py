"""
Copyright (c) Modding Forge
"""

import datetime
from typing import Optional

from pydantic import BaseModel


class ProgressInfo(BaseModel, validate_assignment=True):
    """
    Describes the progress of an operation.

    The same object is updated and passed to the callback every time. Use `model_copy()`
    to store it.
    """

    total_bytes: int = 0
    """The number of bytes to process. 0 if it is unknown."""

    completed_bytes: int = 0
    """The number of processed bytes."""

    total_files: int = 0
    """The number of entries to process."""

    completed_files: int = 0
    """The number of processed entries."""

    current_file: Optional[str] = None
    """The path of the entry that is being processed."""

    elapsed_seconds: float = 0.0
    """The time since the start of the operation."""

    speed_bytes_per_sec: float = 0.0
    """The average number of bytes that are processed per second."""

    remaining_seconds: Optional[float] = None
    """The estimated time until the end of the operation if it is known."""

    percent: float = 0.0
    """The processed share from 0 to 100."""

    is_compressing: bool = False
    """Whether an archive is created instead of extracted."""

    @property
    def elapsed(self) -> datetime.timedelta:
        """The time since the start of the operation."""

        return datetime.timedelta(seconds=self.elapsed_seconds)

    @property
    def remaining(self) -> Optional[datetime.timedelta]:
        """The estimated time until the end of the operation if it is known."""

        if self.remaining_seconds is None:
            return None
        return datetime.timedelta(seconds=self.remaining_seconds)

    @property
    def elapsed_formatted(self) -> str:
        """The time since the start of the operation, e.g. `00:01:42`."""

        return ProgressInfo.__format_duration(self.elapsed_seconds)

    @property
    def eta_formatted(self) -> str:
        """The estimated remaining time, e.g. `00:01:34`, or `--:--:--` if unknown."""

        if self.remaining_seconds is None:
            return "--:--:--"
        return ProgressInfo.__format_duration(self.remaining_seconds)

    @property
    def speed_human(self) -> str:
        """The average speed with a suitable unit, e.g. `12.3 MB/s`."""

        speed: float = self.speed_bytes_per_sec
        if speed < 1024:
            return f"{speed:.0f} B/s"
        for unit in ("KB/s", "MB/s"):
            speed /= 1024
            if speed < 1024:
                return f"{speed:.1f} {unit}"
        return f"{speed / 1024:.1f} GB/s"

    @property
    def summary(self) -> str:
        """The progress in a single line for logs and consoles."""

        parts: list[str] = [
            f"{self.percent:5.1f}%",
            self.speed_human,
            f"elapsed {self.elapsed_formatted}",
        ]
        if self.remaining_seconds is not None:
            parts.append(f"rem {self.eta_formatted}")
        parts.append(f"[{self.completed_files}/{self.total_files} files]")
        if self.current_file:
            parts.append(f"'{self.current_file}'")
        return "  ".join(parts)

    @staticmethod
    def __format_duration(seconds: float) -> str:
        """
        Formats a duration as hours, minutes and seconds.

        Args:
            seconds (float): Duration in seconds.

        Returns:
            str: Formatted duration, e.g. `00:01:42`.
        """

        minutes, remaining_seconds = divmod(int(seconds), 60)
        hours, minutes = divmod(minutes, 60)
        return f"{hours:02d}:{minutes:02d}:{remaining_seconds:02d}"
