"""
Copyright (c) Modding Forge
"""

import io
import os
import sys
from collections.abc import Mapping
from contextlib import suppress
from pathlib import Path
from typing import BinaryIO, Optional, override

from ..entry import ArchiveEntry
from .extraction_target import ExtractionTarget
from .paths import get_extended_path


class FileTarget(ExtractionTarget):
    """
    Extracts entries to the file system.
    """

    __destinations: Mapping[int, Path]
    __overwrite: bool
    __open_files: dict[int, tuple[Path, io.FileIO]]
    __created_directories: set[Path]

    def __init__(self, destinations: Mapping[int, Path], overwrite: bool) -> None:
        """
        Args:
            destinations (Mapping[int, Path]): Paths to extract to by entry index.
            overwrite (bool): Whether to replace existing files instead of skipping them.
        """

        self.__destinations = destinations
        self.__overwrite = overwrite
        self.__open_files = {}
        self.__created_directories = set()

    @override
    def open(self, entry: ArchiveEntry) -> Optional[BinaryIO]:
        path: Path = get_extended_path(self.__destinations[entry.index])
        if entry.is_directory:
            self.__create_directory(path)
            return None

        self.__create_directory(path.parent)
        try:
            file = io.FileIO(path, "xb")
        except FileExistsError:
            if not self.__overwrite:
                return None
            # Writing into the existing file would also change its other hard links, which
            # mod managers use to deploy files.
            path.unlink()
            file = io.FileIO(path, "xb")

        self.__open_files[entry.index] = (path, file)
        return file

    def __create_directory(self, path: Path) -> None:
        """
        Creates a directory unless this already happened.

        Args:
            path (Path): Path of the directory.
        """

        if path not in self.__created_directories:
            path.mkdir(parents=True, exist_ok=True)
            self.__created_directories.add(path)

    @override
    def finish(self, entry: ArchiveEntry, error: Optional[Exception]) -> None:
        """
        Closes the file of an entry. It is deleted if its content is not valid.

        Args:
            entry (ArchiveEntry): Entry that was extracted or skipped.
            error (Optional[Exception]): The error if the content is not valid.
        """

        if entry.index not in self.__open_files:
            return

        path, file = self.__open_files.pop(entry.index)
        file.close()
        if error is not None:
            path.unlink()
            return

        if sys.platform != "win32" and entry.is_executable:
            # Everyone who can read the file may execute it. Other permissions are not
            # applied because the archive must not bypass the umask of the user.
            mode: int = path.stat().st_mode
            path.chmod(mode | (mode & 0o444) >> 2)

        timestamp: Optional[float] = entry.modified_timestamp
        if timestamp is not None:
            # Archives may contain timestamps that the file system does not support. The
            # content is complete, so this must not fail the extraction.
            with suppress(OSError, OverflowError, ValueError):
                os.utime(path, (timestamp, timestamp))

    @override
    def close(self) -> None:
        """
        Deletes the files that were not written completely.
        """

        for path, file in self.__open_files.values():
            file.close()
            path.unlink(missing_ok=True)
        self.__open_files.clear()
