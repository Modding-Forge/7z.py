"""
Copyright (c) Modding Forge
"""

from collections.abc import Callable
from pathlib import PurePath
from typing import BinaryIO, Optional

from .entry import ArchiveEntry
from .progress import ProgressInfo

ProgressCallback = Callable[[ProgressInfo], None]
"""
Receives the progress of an operation. The same object is passed every time, so it must be
copied to be stored. An exception aborts the operation and is passed to its caller.
"""

StreamFactory = Callable[[ArchiveEntry], Optional[BinaryIO]]
"""
Returns the writable file that receives the content of an entry or `None` to skip it. The
file is not closed.
"""

EntrySelector = ArchiveEntry | int | str | PurePath
"""
Refers to an entry by itself, its index or its path. Paths are compared without regard to
case and the kind of separators.
"""
