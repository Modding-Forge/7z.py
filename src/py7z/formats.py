"""
Copyright (c) Modding Forge
"""

from pathlib import Path
from typing import Optional

from ._native.library import Library
from .archive_format import ArchiveFormat


def get_supported_formats(dll_path: Optional[Path] = None) -> tuple[ArchiveFormat, ...]:
    """
    Returns the archive formats that can be read. Some of them can be written as well.

    Args:
        dll_path (Optional[Path], optional):
            Path to a 7-Zip library. Defaults to None, which uses the bundled one.

    Returns:
        tuple[ArchiveFormat, ...]: The supported formats.

    Raises:
        DllLoadError: If the 7-Zip library cannot be loaded.
    """

    return Library.load(dll_path).formats
