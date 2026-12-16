"""
Copyright (c) Modding Forge
"""

import ctypes
import io
from collections.abc import Sequence
from typing import Any, ClassVar, Optional
from weakref import WeakSet

from ..entry_input import ArchiveEntryInput
from ..property_id import PropertyId
from .bstr import allocate_bstr
from .com_interface import ComInterface
from .com_object import ComObject
from .com_types import (
    INT32_POINTER,
    POINTER,
    POINTER_POINTER,
    UINT32_POINTER,
    UINT64_POINTER,
    create_method_type,
)
from .guid import (
    IID_ARCHIVE_UPDATE_CALLBACK,
    IID_CRYPTO_GET_TEXT_PASSWORD_2,
    IID_PROGRESS,
)
from .hresult import S_OK
from .in_stream import InStream
from .paths import get_extended_path
from .progress_tracker import ProgressTracker
from .prop_variant import PropVariant


class UpdateCallback(ComObject):
    """
    Provides the entries while an archive is created.
    """

    _INTERFACES: ClassVar[tuple[ComInterface, ...]] = (
        ComInterface(
            interface_ids=(IID_ARCHIVE_UPDATE_CALLBACK, IID_PROGRESS),
            methods=(
                ("_set_total", create_method_type(ctypes.c_uint64)),
                ("_set_completed", create_method_type(UINT64_POINTER)),
                (
                    "_get_update_info",
                    create_method_type(
                        ctypes.c_uint32, INT32_POINTER, INT32_POINTER, UINT32_POINTER
                    ),
                ),
                (
                    "_get_property",
                    create_method_type(ctypes.c_uint32, ctypes.c_uint32, POINTER),
                ),
                ("_get_stream", create_method_type(ctypes.c_uint32, POINTER_POINTER)),
                ("_set_operation_result", create_method_type(ctypes.c_int32)),
            ),
        ),
        ComInterface(
            interface_ids=(IID_CRYPTO_GET_TEXT_PASSWORD_2,),
            methods=(
                ("_get_password", create_method_type(INT32_POINTER, POINTER_POINTER)),
            ),
        ),
    )

    __NEW_ENTRY_INDEX: ClassVar[int] = 0xFFFFFFFF

    __entries: Sequence[ArchiveEntryInput]
    __password: Optional[str]
    __progress: ProgressTracker
    __streams: WeakSet[InStream]

    def __init__(
        self,
        entries: Sequence[ArchiveEntryInput],
        password: Optional[str],
        progress: ProgressTracker,
    ) -> None:
        """
        Args:
            entries (Sequence[ArchiveEntryInput]): Entries to add to the archive.
            password (Optional[str]): Password to encrypt the archive with.
            progress (ProgressTracker): Tracker that is informed about the progress.
        """

        super().__init__()
        self.__entries = entries
        self.__password = password
        self.__progress = progress
        self.__streams = WeakSet()

    def _set_total(self, total: int) -> int:
        """
        Implements `IProgress::SetTotal`.

        Args:
            total (int): Number of bytes to process.

        Returns:
            int: `S_OK`.
        """

        self.__progress.set_total_bytes(total)
        return S_OK

    def _set_completed(self, completed: Any) -> int:
        """
        Implements `IProgress::SetCompleted`.

        Args:
            completed (Any): Pointer to the number of processed bytes.

        Returns:
            int: `S_OK`.
        """

        if completed:
            self.__progress.set_completed_bytes(completed[0])
        return S_OK

    def _get_update_info(
        self, index: int, has_new_data: Any, has_new_properties: Any, archive_index: Any
    ) -> int:
        """
        Implements `IArchiveUpdateCallback::GetUpdateItemInfo`.

        Args:
            index (int): Index of the entry.
            has_new_data (Any): Receives whether the content is new.
            has_new_properties (Any): Receives whether the properties are new.
            archive_index (Any): Receives the index in an existing archive.

        Returns:
            int: `S_OK`.
        """

        if has_new_data:
            has_new_data[0] = 1
        if has_new_properties:
            has_new_properties[0] = 1
        if archive_index:
            archive_index[0] = UpdateCallback.__NEW_ENTRY_INDEX
        return S_OK

    def _get_property(self, index: int, property_id: int, result: int) -> int:
        """
        Implements `IArchiveUpdateCallback::GetProperty`.

        Args:
            index (int): Index of the entry.
            property_id (int): ID of the property.
            result (int): Address of the PROPVARIANT that receives the value.

        Returns:
            int: `S_OK`.
        """

        entry: ArchiveEntryInput = self.__entries[index]
        variant: PropVariant = PropVariant.from_address(result)
        match property_id:
            case PropertyId.PATH:
                variant.set_value(entry.archive_path)
            case PropertyId.IS_DIRECTORY:
                variant.set_value(entry.is_directory)
            case PropertyId.SIZE:
                variant.set_uint64(entry.size)
            case PropertyId.ATTRIBUTES:
                variant.set_value(entry.attributes)
            case PropertyId.POSIX_MODE if entry.posix_mode is not None:
                variant.set_value(entry.posix_mode)
            case PropertyId.MODIFIED_AT if entry.modified_at is not None:
                variant.set_value(entry.modified_at)
            case _:
                variant.clear()
        return S_OK

    def _get_stream(self, index: int, result: Any) -> int:
        """
        Implements `IArchiveUpdateCallback::GetStream`.

        Args:
            index (int): Index of the entry.
            result (Any): Receives the stream to read from.

        Returns:
            int: `S_OK`.

        Raises:
            OSError: If the source file cannot be opened. 7-Zip would silently leave out
                files without a stream.
            ValueError: If a file has neither a source path nor content.
        """

        result[0] = None
        entry: ArchiveEntryInput = self.__entries[index]
        self.__progress.set_current_file(entry.archive_path)
        if entry.is_directory:
            return S_OK

        file: io.FileIO | io.BytesIO
        if entry.content is not None:
            file = io.BytesIO(entry.content)
        elif entry.source_path is not None:
            file = io.FileIO(get_extended_path(entry.source_path))
        else:
            raise ValueError(f"Entry '{entry.archive_path}' has no content.")

        stream = InStream(file)
        self.__streams.add(stream)
        result[0] = stream.hand_over(self)
        return S_OK

    def _set_operation_result(self, result: int) -> int:
        """
        Implements `IArchiveUpdateCallback::SetOperationResult`.

        Args:
            result (int): Result for an entry.

        Returns:
            int: `S_OK`.
        """

        self.__progress.complete_file()
        return S_OK

    def _get_password(self, is_defined: Any, result: Any) -> int:
        """
        Implements `ICryptoGetTextPassword2::CryptoGetTextPassword2`.

        Args:
            is_defined (Any): Receives whether the archive is encrypted.
            result (Any): Receives the password.

        Returns:
            int: `S_OK`.
        """

        is_defined[0] = self.__password is not None
        result[0] = None if self.__password is None else allocate_bstr(self.__password)
        return S_OK

    def close_streams(self) -> None:
        """
        Closes the source files that 7-Zip did not release because of an error.
        """

        for stream in list(self.__streams):
            stream.close()
