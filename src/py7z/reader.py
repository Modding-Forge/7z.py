"""
Copyright (c) Modding Forge
"""

from __future__ import annotations

import io
from collections.abc import Callable, Generator, Iterable, Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path
from tempfile import SpooledTemporaryFile
from threading import Lock, get_ident
from typing import Any, BinaryIO, ClassVar, Optional, Self, cast

from ._native.entry_streamer import EntryStreamer
from ._native.extract_callback import ExtractCallback
from ._native.extraction_target import ExtractionTarget
from ._native.file_target import FileTarget
from ._native.format_detection import detect_formats
from ._native.guid import IID_IN_ARCHIVE
from ._native.hresult import S_FALSE, check_hresult, succeeded
from ._native.in_archive import InArchive
from ._native.in_stream import InStream
from ._native.library import Library
from ._native.open_callback import OpenCallback
from ._native.paths import get_extended_path, normalize_entry_path, resolve_destination
from ._native.progress_tracker import ProgressTracker
from ._native.stream_target import StreamTarget
from .archive_format import ArchiveFormat
from .entry import ArchiveEntry
from .exceptions import (
    ArchiveFormatError,
    ArchiveOpenError,
    EntryNotFoundError,
    PasswordRequiredError,
    WrongPasswordError,
)
from .property_id import PropertyId
from .types import EntrySelector, ProgressCallback, StreamFactory


class ArchiveReader:
    """
    Reads and extracts archives.

    An instance can be used by several threads. Operations that access the archive run one
    after another, so use one instance per thread to extract in parallel.

    Example:
        ```python
        with ArchiveReader(Path("archive.7z")) as reader:
            for entry in reader.entries():
                print(entry.path, entry.size)
            reader.extract_all(Path("output"))
        ```
    """

    __EXECUTABLE_SUFFIXES: ClassVar[tuple[str, ...]] = (".exe", ".dll")
    __TAR_SUFFIXES: ClassVar[tuple[str, ...]] = (
        ".taz",
        ".tbz",
        ".tbz2",
        ".tgz",
        ".tpz",
        ".txz",
        ".tzst",
    )
    __MAX_START_POSITION: ClassVar[int] = 8 * 1024 * 1024
    __MAX_MEMORY_SIZE: ClassVar[int] = 16 * 1024 * 1024
    __NOT_AN_ARCHIVE_FLAG: ClassVar[int] = 1

    __path: Path
    __password: Optional[str]
    __lock: Lock
    __operating_thread: Optional[int]
    __streamer: Optional[EntryStreamer]
    __archive: Optional[InArchive]
    __stream: Optional[InStream]
    __format: ArchiveFormat
    __count: int
    __entries: Optional[tuple[ArchiveEntry, ...]]
    __entries_by_path: Optional[dict[str, ArchiveEntry]]

    def __init__(
        self,
        path: Path,
        password: Optional[str] = None,
        dll_path: Optional[Path] = None,
        archive_format: Optional[str] = None,
    ) -> None:
        """
        Args:
            path (Path): Path to the archive.
            password (Optional[str], optional): Password. Defaults to None.
            dll_path (Optional[Path], optional):
                Path to a 7-Zip library. Defaults to None, which uses the bundled one.
            archive_format (Optional[str], optional):
                Name of the format, see `get_supported_formats()`. Defaults to None, which
                detects the format from the content and the extension.

        Raises:
            ArchiveFormatError: If the file is not an archive of a supported format.
            ArchiveOpenError: If the archive is corrupt.
            DllLoadError: If the 7-Zip library cannot be loaded.
            OSError: If the file cannot be read.
            PasswordRequiredError: If the list of entries is encrypted.
            WrongPasswordError: If the list of entries cannot be decrypted.
        """

        self.__path = path
        self.__password = password
        self.__lock = Lock()
        self.__operating_thread = None
        self.__streamer = None
        self.__archive = None
        self.__stream = None
        self.__entries = None
        self.__entries_by_path = None
        try:
            self.__open(Library.load(dll_path), archive_format)
        except BaseException:
            self.__close_archive()
            raise

    def __open(self, library: Library, format_name: Optional[str]) -> None:
        """
        Opens the archive with the first matching format.

        Args:
            library (Library): Library to use.
            format_name (Optional[str]): Name of the format or `None` to detect it.

        Raises:
            ArchiveFormatError: If the file is not an archive of a supported format.
            ArchiveOpenError: If the archive is corrupt.
            OSError: If the file cannot be read.
            PasswordRequiredError: If the list of entries is encrypted.
            WrongPasswordError: If the list of entries cannot be decrypted.
        """

        formats: list[ArchiveFormat] = (
            detect_formats(get_extended_path(self.__path), library.formats)
            if format_name is None
            else [library.get_format(format_name)]
        )
        error: Optional[ArchiveOpenError] = None
        for archive_format in formats:
            try:
                self.__archive = self.__open_format(library, archive_format)
            except ArchiveOpenError as ex:
                # Corrupt archives are more relevant than formats that do not match.
                if error is None or isinstance(error, ArchiveFormatError):
                    error = ex
                continue
            self.__format = archive_format
            self.__count = self.__archive.get_count()
            return

        raise error or ArchiveFormatError(
            f"'{self.__path}' is not an archive of a supported format."
        )

    def __open_format(self, library: Library, archive_format: ArchiveFormat) -> InArchive:
        """
        Opens the archive with a specific format.

        Args:
            library (Library): Library to use.
            archive_format (ArchiveFormat): Format to use.

        Returns:
            InArchive: The opened archive.

        Raises:
            ArchiveFormatError: If the file is not an archive of this format.
            ArchiveOpenError: If the archive is corrupt.
            OSError: If the file cannot be read.
            PasswordRequiredError: If the list of entries is encrypted.
            WrongPasswordError: If the list of entries cannot be decrypted.
        """

        # The archive follows the program in self-extracting archives.
        max_start_position: Optional[int] = ArchiveReader.__MAX_START_POSITION
        if self.__path.suffix.lower() in ArchiveReader.__EXECUTABLE_SUFFIXES:
            max_start_position = None

        callback = OpenCallback(self.__password)
        stream = InStream(io.FileIO(get_extended_path(self.__path)))
        archive = InArchive(library.create_archive(archive_format, IID_IN_ARCHIVE))
        is_opened: bool = False
        try:
            hresult: int = archive.open(stream, callback, max_start_position)
            stream.raise_if_error()
            callback.raise_if_error()
            # S_FALSE is a success code, but means that the archive was not opened.
            is_opened = succeeded(hresult) and hresult != S_FALSE
            if not is_opened:
                raise self.__create_open_error(archive, callback, archive_format)
        finally:
            if not is_opened:
                archive.close()
                stream.close()

        self.__stream = stream
        return archive

    def __create_open_error(
        self, archive: InArchive, callback: OpenCallback, archive_format: ArchiveFormat
    ) -> Exception:
        """
        Determines why the archive could not be opened.

        Args:
            archive (InArchive): Archive that could not be opened.
            callback (OpenCallback): Callback that was used to open the archive.
            archive_format (ArchiveFormat): Format that was used to open the archive.

        Returns:
            Exception: The exception to raise.
        """

        if callback.is_password_requested:
            if self.__password is None:
                return PasswordRequiredError(
                    f"The entries of '{self.__path}' are encrypted, but no password is "
                    "set."
                )
            return WrongPasswordError(f"Wrong password for '{self.__path}'.")

        flags: object = archive.get_archive_property(PropertyId.ERROR_FLAGS)
        if isinstance(flags, int) and flags & ~ArchiveReader.__NOT_AN_ARCHIVE_FLAG:
            return ArchiveOpenError(
                f"The {archive_format.name} archive '{self.__path}' is corrupt."
            )
        return ArchiveFormatError(
            f"'{self.__path}' is not a valid {archive_format.name} archive."
        )

    def __enter__(self) -> Self:
        """
        Returns:
            Self: This instance.
        """

        return self

    def __exit__(self, *_: object) -> None:
        """
        Closes the archive.

        Args:
            *_ (object): Information about an exception, which is not used.
        """

        self.close()

    def close(self) -> None:
        """
        Closes the archive. Does nothing if it is already closed.

        Waits for operations in other threads, but stops the iteration of
        `iter_streams()`.

        Raises:
            RuntimeError: If the current thread is processing the archive, e.g. in a
                progress callback.
        """

        streamer: Optional[EntryStreamer] = self.__streamer
        if streamer is not None:
            # The suspended iterator holds the lock, but does not use the archive anymore.
            streamer.stop()
            self.__close_archive()
            return

        self.__check_thread()
        with self.__lock:
            self.__close_archive()

    def __close_archive(self) -> None:
        """
        Closes the archive without waiting for other operations.
        """

        archive: Optional[InArchive] = self.__archive
        self.__archive = None
        if archive is not None:
            archive.close()
        stream: Optional[InStream] = self.__stream
        self.__stream = None
        if stream is not None:
            stream.close()

    def __check_thread(self) -> None:
        """
        Checks that the current thread does not wait for itself.

        Raises:
            RuntimeError: If the current thread is already processing the archive.
        """

        if self.__operating_thread == get_ident():
            raise RuntimeError(
                "The archive is already being processed by this thread. Finish or close "
                "the running operation first."
            )

    @contextmanager
    def __use_archive(self) -> Generator[InArchive, None, None]:
        """
        Reserves the archive for an operation.

        Yields:
            InArchive: The archive.

        Raises:
            RuntimeError: If the current thread is already processing the archive.
            ValueError: If the archive is closed.
        """

        self.__check_thread()
        with self.__lock:
            if self.__archive is None:
                raise ValueError("The archive is closed.")
            self.__operating_thread = get_ident()
            try:
                yield self.__archive
            finally:
                self.__operating_thread = None

    def count(self) -> int:
        """
        Returns the number of entries.

        Returns:
            int: Number of entries including directories.
        """

        return self.__count

    def entries(self) -> Iterator[ArchiveEntry]:
        """
        Iterates over the entries. They are only read from the archive once.

        Returns:
            Iterator[ArchiveEntry]: Files and directories in the order of the archive.

        Raises:
            HResultError: If the entries cannot be read.
            ValueError: If the archive is closed.
        """

        return iter(self.__get_entries())

    def __get_entries(self) -> tuple[ArchiveEntry, ...]:
        """
        Returns the entries and reads them if necessary.

        Returns:
            tuple[ArchiveEntry, ...]: All entries.

        Raises:
            HResultError: If the entries cannot be read.
            ValueError: If the archive is closed.
        """

        if self.__entries is None:
            with self.__use_archive() as archive:
                self.__entries = tuple(
                    self.__read_entry(archive, index) for index in range(self.__count)
                )
        return self.__entries

    def __read_entry(self, archive: InArchive, index: int) -> ArchiveEntry:
        """
        Reads an entry.

        Args:
            archive (InArchive): Archive to read from.
            index (int): Index of the entry.

        Returns:
            ArchiveEntry: The entry.

        Raises:
            HResultError: If the entry cannot be read.
        """

        # The types of the values are validated by the model.
        def get(property_id: PropertyId) -> Any:
            return archive.get_property(index, property_id)

        path: str = get(PropertyId.PATH) or ""
        is_directory = bool(get(PropertyId.IS_DIRECTORY))
        if not path and not is_directory:
            # Formats that contain a single file do not always store its name.
            path = self.__path.stem
            if self.__path.suffix.lower() in ArchiveReader.__TAR_SUFFIXES:
                path += ".tar"

        return ArchiveEntry(
            index=index,
            path=path,
            is_directory=is_directory,
            size=get(PropertyId.SIZE) or 0,
            packed_size=get(PropertyId.PACKED_SIZE) or 0,
            crc=get(PropertyId.CRC),
            attributes=get(PropertyId.ATTRIBUTES) or 0,
            created_at=get(PropertyId.CREATED_AT),
            accessed_at=get(PropertyId.ACCESSED_AT),
            modified_at=get(PropertyId.MODIFIED_AT),
            method=get(PropertyId.METHOD),
            encrypted=bool(get(PropertyId.ENCRYPTED)),
            is_anti=bool(get(PropertyId.IS_ANTI)),
            native_posix_mode=get(PropertyId.POSIX_MODE),
            symlink_target=get(PropertyId.SYMLINK) or None,
        )

    def get_entry(self, entry: EntrySelector) -> ArchiveEntry:
        """
        Returns an entry.

        Args:
            entry (EntrySelector):
                Index or path of the entry. The last entry is returned if several ones
                have the same path, because it replaces the others when extracted.

        Returns:
            ArchiveEntry: The entry.

        Raises:
            EntryNotFoundError: If there is no such entry.
            ValueError: If the archive is closed.
        """

        entries: tuple[ArchiveEntry, ...] = self.__get_entries()
        result: Optional[ArchiveEntry] = None
        if isinstance(entry, ArchiveEntry):
            if entry.index < len(entries):
                candidate: ArchiveEntry = entries[entry.index]
                if candidate is entry or candidate == entry:
                    result = candidate
        elif isinstance(entry, int):
            if 0 <= entry < len(entries):
                result = entries[entry]
        else:
            result = self.find(str(entry))

        if result is None:
            raise EntryNotFoundError(f"Entry '{entry}' not found in '{self.__path}'.")
        return result

    def find(self, path: str) -> Optional[ArchiveEntry]:
        """
        Finds an entry by its path.

        Args:
            path (str):
                Path inside of the archive. The case and the kind of separators do not
                matter.

        Returns:
            Optional[ArchiveEntry]: The entry or `None` if there is no such path.

        Raises:
            ValueError: If the archive is closed.
        """

        if self.__entries_by_path is None:
            self.__entries_by_path = {
                normalize_entry_path(entry.path): entry for entry in self.__get_entries()
            }
        return self.__entries_by_path.get(normalize_entry_path(path))

    def extract_all(
        self,
        output_dir: Path,
        progress_cb: Optional[ProgressCallback] = None,
        overwrite: bool = True,
    ) -> None:
        """
        Extracts all entries.

        Symbolic links are not created. They are extracted as regular files.

        Args:
            output_dir (Path): Directory to extract to. It is created if necessary.
            progress_cb (Optional[ProgressCallback], optional):
                Function that receives the progress. Defaults to None.
            overwrite (bool, optional):
                Whether to replace existing files instead of skipping them. Defaults to
                True.

        Raises:
            ExtractionError: If an entry is corrupt. The other ones are still extracted.
            OSError: If a file cannot be written.
            PasswordRequiredError: If an entry is encrypted.
            UnsafePathError: If an entry would be extracted outside of the output
                directory. Nothing is extracted in this case.
            ValueError: If the archive is closed.
            WrongPasswordError: If an entry cannot be decrypted.
        """

        self.extract_files(
            self.__get_entries(), output_dir, progress_cb=progress_cb, overwrite=overwrite
        )

    def extract_files(
        self,
        entries: Iterable[EntrySelector],
        output_dir: Path,
        full_paths: bool = True,
        overwrite: bool = True,
        progress_cb: Optional[ProgressCallback] = None,
    ) -> None:
        """
        Extracts some entries in a single pass.

        This is a lot faster than extracting them one by one, because files are usually
        compressed together.

        Args:
            entries (Iterable[EntrySelector]):
                Entries to extract. Directories are created without their content.
            output_dir (Path): Directory to extract to. It is created if necessary.
            full_paths (bool, optional):
                Whether to keep the directories of the archive. Otherwise, all files are
                extracted directly to the output directory. Defaults to True.
            overwrite (bool, optional):
                Whether to replace existing files instead of skipping them. Defaults to
                True.
            progress_cb (Optional[ProgressCallback], optional):
                Function that receives the progress. Defaults to None.

        Raises:
            EntryNotFoundError: If there is no such entry.
            ExtractionError: If an entry is corrupt. The other ones are still extracted.
            OSError: If a file cannot be written.
            PasswordRequiredError: If an entry is encrypted.
            UnsafePathError: If an entry would be extracted outside of the output
                directory. Nothing is extracted in this case.
            ValueError: If the archive is closed or if several files have the same name
                and `full_paths` is disabled.
            WrongPasswordError: If an entry cannot be decrypted.
        """

        destinations: dict[int, Path] = {}
        names: set[str] = set()
        for entry in map(self.get_entry, entries):
            path: Path = resolve_destination(output_dir, entry.path)
            if not full_paths:
                if entry.is_directory or entry.index in destinations:
                    continue
                path = output_dir / path.name
                if path.name.casefold() in names:
                    raise ValueError(
                        f"Several files are named '{path.name}'. They cannot be "
                        "extracted to the same directory."
                    )
                names.add(path.name.casefold())
            destinations[entry.index] = path

        get_extended_path(output_dir).mkdir(parents=True, exist_ok=True)
        self.__extract(destinations, FileTarget(destinations, overwrite), progress_cb)

    def extract_to(
        self,
        destinations: Mapping[EntrySelector, Path],
        overwrite: bool = True,
        progress_cb: Optional[ProgressCallback] = None,
    ) -> None:
        """
        Extracts entries to individual paths in a single pass.

        Args:
            destinations (Mapping[EntrySelector, Path]):
                Paths to extract to by entry. They are used as they are.
            overwrite (bool, optional):
                Whether to replace existing files instead of skipping them. Defaults to
                True.
            progress_cb (Optional[ProgressCallback], optional):
                Function that receives the progress. Defaults to None.

        Raises:
            EntryNotFoundError: If there is no such entry.
            ExtractionError: If an entry is corrupt. The other ones are still extracted.
            OSError: If a file cannot be written.
            PasswordRequiredError: If an entry is encrypted.
            ValueError: If the archive is closed.
            WrongPasswordError: If an entry cannot be decrypted.
        """

        paths: dict[int, Path] = {
            self.get_entry(entry).index: path for entry, path in destinations.items()
        }
        self.__extract(paths, FileTarget(paths, overwrite), progress_cb)

    def extract_to_streams(
        self,
        stream_factory: StreamFactory,
        entries: Optional[Iterable[EntrySelector]] = None,
        progress_cb: Optional[ProgressCallback] = None,
    ) -> None:
        """
        Writes the content of entries to any files in a single pass.

        Args:
            stream_factory (StreamFactory):
                Returns the writable file for an entry or `None` to skip it. It is not
                called for directories. The files are not closed.
            entries (Optional[Iterable[EntrySelector]], optional):
                Entries to extract. Defaults to None, which extracts all.
            progress_cb (Optional[ProgressCallback], optional):
                Function that receives the progress. Defaults to None.

        Raises:
            EntryNotFoundError: If there is no such entry.
            ExtractionError: If an entry is corrupt. The other ones are still extracted.
            PasswordRequiredError: If an entry is encrypted.
            ValueError: If the archive is closed.
            WrongPasswordError: If an entry cannot be decrypted.
        """

        self.__extract(
            self.__get_indices(entries), StreamTarget(stream_factory), progress_cb
        )

    def extract_entry(
        self,
        entry: EntrySelector,
        output_dir: Optional[Path] = None,
        progress_cb: Optional[ProgressCallback] = None,
    ) -> bytes:
        """
        Extracts a single entry to the memory.

        Use `open()` for large files and `extract_files()` or `iter_streams()` for several
        ones.

        Args:
            entry (EntrySelector): Entry to extract.
            output_dir (Optional[Path], optional):
                Directory to extract the entry to as well. Defaults to None.
            progress_cb (Optional[ProgressCallback], optional):
                Function that receives the progress. Defaults to None.

        Returns:
            bytes: Content of the entry. Empty for directories.

        Raises:
            EntryNotFoundError: If there is no such entry.
            ExtractionError: If the entry is corrupt.
            OSError: If the file cannot be written.
            PasswordRequiredError: If the entry is encrypted.
            UnsafePathError: If the entry would be extracted outside of the directory.
            ValueError: If the archive is closed.
            WrongPasswordError: If the entry cannot be decrypted.
        """

        selected_entry: ArchiveEntry = self.get_entry(entry)
        if output_dir is not None:
            path: Path = resolve_destination(output_dir, selected_entry.path)
            self.extract_to({selected_entry: path}, progress_cb=progress_cb)
            if selected_entry.is_directory:
                return b""
            return get_extended_path(path).read_bytes()

        buffer = io.BytesIO()
        self.extract_to_streams(lambda _: buffer, [selected_entry], progress_cb)
        return buffer.getvalue()

    def open(self, entry: EntrySelector) -> BinaryIO:
        """
        Opens an entry for reading.

        The entry is extracted before this method returns. Large ones are stored in a
        temporary file instead of the memory. The returned file is independent of this
        instance and supports seeking.

        Args:
            entry (EntrySelector): Entry to open.

        Returns:
            BinaryIO: Readable file with the content, which must be closed by the caller.

        Raises:
            EntryNotFoundError: If there is no such entry.
            ExtractionError: If the entry is corrupt.
            IsADirectoryError: If the entry is a directory.
            PasswordRequiredError: If the entry is encrypted.
            ValueError: If the archive is closed.
            WrongPasswordError: If the entry cannot be decrypted.
        """

        selected_entry: ArchiveEntry = self.get_entry(entry)
        if selected_entry.is_directory:
            raise IsADirectoryError(f"Entry '{selected_entry.path}' is a directory.")

        file = cast(
            BinaryIO,
            SpooledTemporaryFile(  # noqa: SIM115 - The file is returned to the caller.
                max_size=ArchiveReader.__MAX_MEMORY_SIZE
            ),
        )
        try:
            self.extract_to_streams(lambda _: file, [selected_entry])
            file.seek(0)
        except BaseException:
            file.close()
            raise
        return file

    def iter_streams(
        self, entries: Optional[Iterable[EntrySelector]] = None
    ) -> Generator[tuple[ArchiveEntry, BinaryIO], None, None]:
        """
        Iterates over the content of files in a single pass.

        Only a small part of the content is kept in memory. No other operation can use the
        archive until the iteration ends.

        Args:
            entries (Optional[Iterable[EntrySelector]], optional):
                Entries to read. Defaults to None, which reads all.

        Yields:
            tuple[ArchiveEntry, BinaryIO]:
                A file and its content. The stream does not support seeking and is closed
                when the iteration continues. It does not have to be read completely.

        Raises:
            EntryNotFoundError: If there is no such entry.
            ExtractionError: If an entry is corrupt. Reading its stream raises this as
                well.
            PasswordRequiredError: If an entry is encrypted.
            ValueError: If the archive is closed.
            WrongPasswordError: If an entry cannot be decrypted.
        """

        indices: list[int] = self.__get_indices(entries)
        with self.__use_archive() as archive:
            streamer = EntryStreamer(self.__create_extraction(archive, indices))
            self.__streamer = streamer
            try:
                yield from streamer.stream()
            finally:
                self.__streamer = None

    def test(self, progress_cb: Optional[ProgressCallback] = None) -> None:
        """
        Checks the content of all entries without extracting them.

        Args:
            progress_cb (Optional[ProgressCallback], optional):
                Function that receives the progress. Defaults to None.

        Raises:
            ExtractionError: If an entry is corrupt.
            PasswordRequiredError: If an entry is encrypted.
            ValueError: If the archive is closed.
            WrongPasswordError: If an entry cannot be decrypted.
        """

        self.__extract(
            self.__get_indices(None),
            StreamTarget(lambda _: None),
            progress_cb,
            is_test=True,
        )

    def __get_indices(self, entries: Optional[Iterable[EntrySelector]]) -> list[int]:
        """
        Resolves entries to their indices.

        Args:
            entries (Optional[Iterable[EntrySelector]]): Entries or `None` for all.

        Returns:
            list[int]: Indices of the entries.

        Raises:
            EntryNotFoundError: If there is no such entry.
            ValueError: If the archive is closed.
        """

        if entries is None:
            return [entry.index for entry in self.__get_entries()]
        return [self.get_entry(entry).index for entry in entries]

    def __extract(
        self,
        indices: Iterable[int],
        target: ExtractionTarget,
        progress_cb: Optional[ProgressCallback],
        is_test: bool = False,
    ) -> None:
        """
        Extracts entries in a single pass.

        Args:
            indices (Iterable[int]): Indices of the entries.
            target (ExtractionTarget): Target that receives the content.
            progress_cb (Optional[ProgressCallback]):
                Function that receives the progress.
            is_test (bool, optional):
                Whether to only check the content. Defaults to False.

        Raises:
            ExtractionError: If an entry is corrupt.
            HResultError: If the operation fails for another reason.
            PasswordRequiredError: If an entry is encrypted.
            ValueError: If the archive is closed.
            WrongPasswordError: If an entry cannot be decrypted.
        """

        with self.__use_archive() as archive:
            self.__create_extraction(archive, indices, progress_cb, is_test)(target)

    def __create_extraction(
        self,
        archive: InArchive,
        indices: Iterable[int],
        progress_cb: Optional[ProgressCallback] = None,
        is_test: bool = False,
    ) -> Callable[[ExtractionTarget], None]:
        """
        Prepares the extraction of entries, which must already be read.

        Args:
            archive (InArchive): Archive to extract from.
            indices (Iterable[int]): Indices of the entries.
            progress_cb (Optional[ProgressCallback], optional):
                Function that receives the progress. Defaults to None.
            is_test (bool, optional):
                Whether to only check the content. Defaults to False.

        Returns:
            Callable[[ExtractionTarget], None]:
                Function that extracts the entries to a target.
        """

        entries: tuple[ArchiveEntry, ...] = self.__entries or ()
        stream: Optional[InStream] = self.__stream
        # 7-Zip requires unique and ascending indices.
        sorted_indices: list[int] = sorted(set(indices))

        def extract(target: ExtractionTarget) -> None:
            if not sorted_indices or stream is None:
                return

            progress = ProgressTracker(progress_cb, len(sorted_indices), False)
            callback = ExtractCallback(entries, target, self.__password, progress)
            are_all_selected: bool = len(sorted_indices) == self.__count
            try:
                hresult: int = archive.extract(
                    None if are_all_selected else sorted_indices, is_test, callback
                )
            finally:
                target.close()

            # These errors are more precise than the HRESULT they caused.
            stream.raise_if_error()
            callback.raise_if_error()
            check_hresult(hresult, f"Extraction of '{self.__path}'")

        return extract

    def get_archive_property(self, property_id: int) -> object:
        """
        Returns a property of the archive.

        Args:
            property_id (int): ID of the property, see `PropertyId`.

        Returns:
            object: The value or `None` if it is not available.

        Raises:
            HResultError: If the property cannot be read.
            ValueError: If the archive is closed.
        """

        with self.__use_archive() as archive:
            return archive.get_archive_property(property_id)

    @property
    def archive_format(self) -> ArchiveFormat:
        """The format of the archive."""

        return self.__format
