"""
Copyright (c) Modding Forge
"""

import os
import sys
from pathlib import Path, PurePath

from ..exceptions import UnsafePathError

_MAX_PATH_LENGTH: int = 247
"""Longest path that all Windows APIs accept without the extended-length prefix."""


def _split_entry_path(path: str) -> list[str]:
    """
    Splits an archive-relative path into its relevant parts.

    Args:
        path (str): Path with `/` or a backslash as separator.

    Returns:
        list[str]: Names of the directories and the file.
    """

    return [part for part in path.replace("\\", "/").split("/") if part not in ("", ".")]


def normalize_entry_path(path: str | PurePath) -> str:
    """
    Normalizes an archive-relative path for comparisons.

    Args:
        path (str | PurePath): Path with `/` or a backslash as separator.

    Returns:
        str: Path that is equal for all spellings of the same entry.
    """

    return "/".join(_split_entry_path(str(path))).casefold()


def resolve_destination(output_dir: Path, entry_path: str) -> Path:
    """
    Resolves the path an entry is extracted to.

    7-Zip returns the paths as they are stored in the archive, so a crafted archive could
    otherwise write to any location ("Zip Slip").

    Args:
        output_dir (Path): Directory to extract to.
        entry_path (str): Archive-relative path of the entry.

    Returns:
        Path: Path inside of the output directory.

    Raises:
        UnsafePathError: If the path is absolute, refers to a parent directory or, on
            Windows, contains a drive or an alternate data stream.
    """

    parts: list[str] = _split_entry_path(entry_path)
    is_unsafe: bool = entry_path.startswith(("/", "\\"))
    for part in parts:
        # Windows ignores trailing dots and spaces, so ".. " is a parent directory too.
        if not part.rstrip(". ") or (sys.platform == "win32" and ":" in part):
            is_unsafe = True
    if is_unsafe:
        raise UnsafePathError(
            f"Entry '{entry_path}' would be extracted outside of '{output_dir}'."
        )

    return output_dir.joinpath(*parts)


def get_extended_path(path: Path) -> Path:
    """
    Makes a path usable that exceeds the length limit of Windows.

    Args:
        path (Path): Any path.

    Returns:
        Path: The same path, or one with the extended-length prefix if it is too long.
    """

    if sys.platform != "win32":
        return path

    absolute_path: str = os.path.abspath(path)
    if len(absolute_path) <= _MAX_PATH_LENGTH or absolute_path.startswith("\\\\?\\"):
        return path
    if absolute_path.startswith("\\\\"):
        return Path(f"\\\\?\\UNC{absolute_path[1:]}")
    return Path(f"\\\\?\\{absolute_path}")
