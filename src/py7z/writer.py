"""
Copyright (c) Modding Forge
"""

import datetime
import io
from pathlib import Path
from types import TracebackType
from typing import Optional, Self
from uuid import uuid4

from ._native.guid import IID_OUT_ARCHIVE
from ._native.hresult import check_hresult
from ._native.library import Library
from ._native.out_archive import OutArchive
from ._native.paths import get_extended_path
from ._native.progress_tracker import ProgressTracker
from ._native.prop_variant import PropertyValue
from ._native.seekable_out_stream import SeekableOutStream
from ._native.update_callback import UpdateCallback
from .archive_format import ArchiveFormat
from .entry_input import ArchiveEntryInput
from .exceptions import ArchiveFormatError
from .types import ProgressCallback


class ArchiveWriter:
    """
    Creates archives.

    The archive is written by `write()` or when a `with` block is left without an
    exception. Instances must not be used by several threads at the same time.

    Example:
        ```python
        with ArchiveWriter(Path("archive.7z")) as writer:
            writer.add_directory(Path("src"))
            writer.add_bytes(b"content", "notes/readme.txt")
        ```
    """

    __path: Path
    __password: Optional[str]
    __encrypt_file_names: bool
    __compression_level: int
    __compression_method: Optional[str]
    __solid: bool
    __library: Library
    __format: ArchiveFormat
    __entries: list[ArchiveEntryInput]
    __is_written: bool

    def __init__(
        self,
        output_path: Path,
        archive_format: Optional[str] = None,
        password: Optional[str] = None,
        compression_level: int = 5,
        solid: bool = True,
        dll_path: Optional[Path] = None,
        encrypt_file_names: bool = False,
        compression_method: Optional[str] = None,
    ) -> None:
        """
        Args:
            output_path (Path): Path of the archive to create.
            archive_format (Optional[str], optional):
                Name of the format, see `get_supported_formats()`. Defaults to None, which
                derives it from the extension and uses 7z for unknown ones.
            password (Optional[str], optional):
                Password to encrypt the content with AES-256. Only supported by 7z and
                zip. Defaults to None.
            compression_level (int, optional):
                Level from 0 (no compression) to 9 (best compression). Defaults to 5.
            solid (bool, optional):
                Whether to compress files together, which is only supported by 7z. This
                improves the compression, but makes it slower to extract single files.
                Defaults to True.
            dll_path (Optional[Path], optional):
                Path to a 7-Zip library. Defaults to None, which uses the bundled one.
            encrypt_file_names (bool, optional):
                Whether to encrypt the list of entries too, which is only supported by 7z.
                Defaults to False.
            compression_method (Optional[str], optional):
                Name of the method, e.g. `LZMA2`, `PPMd` or `Deflate`. Defaults to None,
                which uses the default of the format.

        Raises:
            ArchiveFormatError: If archives of the format cannot be created.
            DllLoadError: If the 7-Zip library cannot be loaded.
            ValueError: If the format does not support the encryption settings or if file
                names should be encrypted without a password.
        """

        self.__path = output_path
        self.__password = password
        self.__encrypt_file_names = encrypt_file_names
        self.__compression_level = max(0, min(9, compression_level))
        self.__compression_method = compression_method
        self.__solid = solid
        self.__library = Library.load(dll_path)
        self.__format = self.__get_format(archive_format)
        self.__entries = []
        self.__is_written = False

        if password is not None and self.__format.name not in ("7z", "zip"):
            raise ValueError(
                f"{self.__format.name} archives do not support passwords. Use 7z or zip."
            )
        if encrypt_file_names and (password is None or self.__format.name != "7z"):
            raise ValueError(
                "Encrypted file names require a password and are only supported by 7z."
            )

    def __get_format(self, name: Optional[str]) -> ArchiveFormat:
        """
        Determines the format of the archive.

        Args:
            name (Optional[str]): Name of the format or `None` to use the extension.

        Returns:
            ArchiveFormat: The format.

        Raises:
            ArchiveFormatError: If archives of the format cannot be created.
        """

        formats: list[ArchiveFormat]
        if name is not None:
            formats = [self.__library.get_format(name)]
        else:
            formats = [
                archive_format
                for archive_format in self.__library.formats
                if archive_format.matches_extension(self.__path.name)
            ] or [self.__library.get_format("7z")]

        for archive_format in formats:
            if archive_format.is_writable:
                return archive_format
        raise ArchiveFormatError(f"{formats[0].name} archives cannot be created.")

    def __enter__(self) -> Self:
        """
        Returns:
            Self: This instance.
        """

        return self

    def __exit__(
        self,
        exc_type: Optional[type[BaseException]],
        exc_value: Optional[BaseException],
        traceback: Optional[TracebackType],
    ) -> None:
        """
        Writes the archive unless this already happened or an exception was raised.

        Args:
            exc_type (Optional[type[BaseException]]): Type of the exception, if any.
            exc_value (Optional[BaseException]): The exception, if any.
            traceback (Optional[TracebackType]): Traceback of the exception, if any.
        """

        if exc_type is None and not self.__is_written:
            self.write()

    def add_entry(self, entry: ArchiveEntryInput) -> None:
        """
        Adds an entry.

        Args:
            entry (ArchiveEntryInput): Entry to add.
        """

        self.__entries.append(entry)

    def add_file(self, path: Path, archive_path: Optional[str] = None) -> None:
        """
        Adds a file.

        Args:
            path (Path): Path to the file. It is read when the archive is written.
            archive_path (Optional[str], optional):
                Path inside of the archive. Defaults to None, which uses the file name.

        Raises:
            OSError: If the file does not exist or cannot be accessed.
        """

        entry: ArchiveEntryInput = ArchiveEntryInput.from_path(path)
        if archive_path is not None:
            entry.archive_path = archive_path
        self.add_entry(entry)

    def add_bytes(
        self,
        content: bytes,
        archive_path: str,
        modified_at: Optional[datetime.datetime] = None,
    ) -> None:
        """
        Adds a file with content from memory.

        Args:
            content (bytes): Content of the file.
            archive_path (str): Path inside of the archive.
            modified_at (Optional[datetime.datetime], optional):
                Modification time. Defaults to None.
        """

        self.add_entry(ArchiveEntryInput.from_bytes(content, archive_path, modified_at))

    def add_directory(
        self, directory: Path, base: Optional[Path] = None, recursive: bool = True
    ) -> None:
        """
        Adds the content of a directory including empty subdirectories.

        Args:
            directory (Path): Path to the directory.
            base (Optional[Path], optional):
                Directory that the paths in the archive are relative to. Use `directory`
                to omit its name. Defaults to None, which uses its parent.
            recursive (bool, optional):
                Whether to add the content of subdirectories. Defaults to True.

        Raises:
            NotADirectoryError: If the directory does not exist.
            OSError: If a file cannot be accessed.
        """

        if not directory.is_dir():
            raise NotADirectoryError(f"'{directory}' is not a directory.")

        effective_base: Path = directory.parent if base is None else base
        for path in sorted(directory.rglob("*") if recursive else directory.iterdir()):
            self.add_entry(ArchiveEntryInput.from_path(path, effective_base))

    def write(self, progress_cb: Optional[ProgressCallback] = None) -> None:
        """
        Writes the archive.

        Missing parent directories are created. An existing archive is only replaced after
        the new one was written successfully.

        Args:
            progress_cb (Optional[ProgressCallback], optional):
                Function that receives the progress. Defaults to None.

        Raises:
            HResultError: If the entries or settings are not supported by the format.
            OSError: If a file cannot be read or the archive cannot be written.
            TypeError: If `progress_cb` is not callable.
        """

        # The README showed to pass the entries here until version 1.0.4, which silently
        # created an empty archive.
        if progress_cb is not None and not callable(progress_cb):
            raise TypeError(
                "'progress_cb' must be callable. Use 'add_entry' for entries."
            )

        path: Path = get_extended_path(self.__path)
        path.parent.mkdir(parents=True, exist_ok=True)
        temp_path: Path = get_extended_path(
            path.with_name(f"{path.name}.{uuid4().hex}.tmp")
        )
        try:
            with io.FileIO(temp_path, "xb+") as file:
                self.__write_to(file, progress_cb)
            temp_path.replace(path)
        finally:
            temp_path.unlink(missing_ok=True)
        self.__is_written = True

    def __write_to(
        self, file: io.FileIO, progress_cb: Optional[ProgressCallback]
    ) -> None:
        """
        Writes the archive to a file.

        Args:
            file (io.FileIO): Empty file to write to.
            progress_cb (Optional[ProgressCallback]): Function that receives the progress.

        Raises:
            HResultError: If the entries or settings are not supported by the format.
            OSError: If a file cannot be read or the archive cannot be written.
        """

        archive = OutArchive(
            self.__library.create_archive(self.__format, IID_OUT_ARCHIVE)
        )
        try:
            archive.set_properties(self.__get_properties())
            stream = SeekableOutStream(file)
            progress = ProgressTracker(progress_cb, len(self.__entries), True)
            callback = UpdateCallback(self.__entries, self.__password, progress)
            try:
                hresult: int = archive.update(stream, len(self.__entries), callback)
            finally:
                callback.close_streams()

            # These errors are more precise than the HRESULT they caused.
            stream.raise_if_error()
            callback.raise_if_error()
            check_hresult(hresult, f"Creation of '{self.__path}'")
        finally:
            archive.close()

    def __get_properties(self) -> dict[str, PropertyValue]:
        """
        Returns the settings that are supported by the format.

        Returns:
            dict[str, PropertyValue]: Settings as accepted by the `-m` switch of 7-Zip.
        """

        properties: dict[str, PropertyValue] = {"x": self.__compression_level}
        if self.__format.name == "7z":
            properties["s"] = self.__solid
            properties["he"] = self.__encrypt_file_names
            if self.__compression_method is not None:
                properties["0"] = self.__compression_method
        elif self.__compression_method is not None:
            properties["m"] = self.__compression_method
        if self.__format.name == "zip" and self.__password is not None:
            # The default of 7-Zip is the insecure ZipCrypto method.
            properties["em"] = "AES256"
        return properties
