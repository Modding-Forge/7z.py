"""
Copyright (c) Modding Forge
"""

from threading import Condition
from typing import ClassVar


class PipeBuffer:
    """
    State that is shared by all entry pipes of an extraction.
    """

    MAX_SIZE: ClassVar[int] = 8 * 1024 * 1024
    """Number of unread bytes that pause the extraction."""

    condition: Condition
    """Protects the state of the pipes and signals its changes."""

    size: int
    """Number of unread bytes."""

    is_stopped: bool
    """Whether the extraction was stopped by the reading thread."""

    def __init__(self) -> None:
        self.condition = Condition()
        self.size = 0
        self.is_stopped = False
