"""
Copyright (c) Modding Forge
"""

import ctypes
from collections.abc import Sequence
from typing import Any, BinaryIO, ClassVar, Optional, override

from ..entry import ArchiveEntry
from ..exceptions import ExtractionError, PasswordRequiredError, WrongPasswordError
from .bstr import allocate_bstr
from .com_interface import ComInterface
from .com_object import ComObject
from .com_types import POINTER_POINTER, UINT64_POINTER, create_method_type
from .extraction_target import ExtractionTarget
from .guid import (
    IID_ARCHIVE_EXTRACT_CALLBACK,
    IID_CRYPTO_GET_TEXT_PASSWORD,
    IID_PROGRESS,
)
from .hresult import S_OK
from .operation_result import OperationResult
from .out_stream import OutStream
from .progress_tracker import ProgressTracker


class ExtractCallback(ComObject):
    """
    Passes extracted entries to a target.
    """

    _INTERFACES: ClassVar[tuple[ComInterface, ...]] = (
        ComInterface(
            interface_ids=(IID_ARCHIVE_EXTRACT_CALLBACK, IID_PROGRESS),
            methods=(
                ("_set_total", create_method_type(ctypes.c_uint64)),
                ("_set_completed", create_method_type(UINT64_POINTER)),
                (
                    "_get_stream",
                    create_method_type(ctypes.c_uint32, POINTER_POINTER, ctypes.c_int32),
                ),
                ("_prepare_operation", create_method_type(ctypes.c_int32)),
                ("_set_operation_result", create_method_type(ctypes.c_int32)),
            ),
        ),
        ComInterface(
            interface_ids=(IID_CRYPTO_GET_TEXT_PASSWORD,),
            methods=(("_get_password", create_method_type(POINTER_POINTER)),),
        ),
    )

    __EXTRACT_MODE: ClassVar[int] = 0
    __SKIP_MODE: ClassVar[int] = 2

    __entries: Sequence[ArchiveEntry]
    __target: ExtractionTarget
    __password: Optional[str]
    __progress: ProgressTracker
    __current_entry: Optional[ArchiveEntry]
    __entry_error: Optional[Exception]

    def __init__(
        self,
        entries: Sequence[ArchiveEntry],
        target: ExtractionTarget,
        password: Optional[str],
        progress: ProgressTracker,
    ) -> None:
        """
        Args:
            entries (Sequence[ArchiveEntry]): All entries of the archive.
            target (ExtractionTarget): Target that receives the content.
            password (Optional[str]): Password of the archive, if known.
            progress (ProgressTracker): Tracker that is informed about the progress.
        """

        super().__init__()
        self.__entries = entries
        self.__target = target
        self.__password = password
        self.__progress = progress
        self.__current_entry = None
        self.__entry_error = None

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

    def _get_stream(self, index: int, result: Any, mode: int) -> int:
        """
        Implements `IArchiveExtractCallback::GetStream`.

        Args:
            index (int): Index of the entry.
            result (Any): Receives the stream to write to.
            mode (int): Whether the entry is extracted, tested or skipped.

        Returns:
            int: `S_OK`. `S_FALSE` would skip the rest of a solid block as well.
        """

        result[0] = None
        self.__current_entry = None
        if mode == ExtractCallback.__SKIP_MODE:
            return S_OK

        entry: ArchiveEntry = self.__entries[index]
        self.__current_entry = entry
        self.__progress.set_current_file(entry.path)
        if mode == ExtractCallback.__EXTRACT_MODE:
            file: Optional[BinaryIO] = self.__target.open(entry)
            if file is not None:
                result[0] = OutStream(file).hand_over(self)
        return S_OK

    def _prepare_operation(self, mode: int) -> int:
        """
        Implements `IArchiveExtractCallback::PrepareOperation`.

        Args:
            mode (int): Whether the entry is extracted, tested or skipped.

        Returns:
            int: `S_OK`.
        """

        return S_OK

    def _set_operation_result(self, result: int) -> int:
        """
        Implements `IArchiveExtractCallback::SetOperationResult`.

        Args:
            result (int): Result for the current entry.

        Returns:
            int: `S_OK`.
        """

        entry: Optional[ArchiveEntry] = self.__current_entry
        if entry is None:
            return S_OK

        error: Optional[Exception] = ExtractCallback.__create_error(entry, result)
        self.__entry_error = self.__entry_error or error
        self.__target.finish(entry, error)
        self.__progress.complete_file()
        return S_OK

    @staticmethod
    def __create_error(entry: ArchiveEntry, result: int) -> Optional[Exception]:
        """
        Creates the exception for the result of an entry.

        Args:
            entry (ArchiveEntry): The processed entry.
            result (int): Result code.

        Returns:
            Optional[Exception]: The exception or `None` if the content is valid.
        """

        if result in (OperationResult.SUCCESS, OperationResult.DATA_AFTER_END):
            return None

        # Most formats cannot tell a wrong password from corrupt data.
        is_ambiguous: bool = entry.encrypted and result in (
            OperationResult.DATA_ERROR,
            OperationResult.CRC_ERROR,
        )
        if is_ambiguous or result == OperationResult.WRONG_PASSWORD:
            return WrongPasswordError(
                f"Wrong password for '{entry.path}' or the encrypted data is corrupt."
            )

        return ExtractionError(
            result,
            f"Failed to extract '{entry.path}': "
            f"{OperationResult.get_description(result)}",
        )

    def _get_password(self, result: Any) -> int:
        """
        Implements `ICryptoGetTextPassword::CryptoGetTextPassword`.

        Args:
            result (Any): Receives the password.

        Returns:
            int: `S_OK`.

        Raises:
            PasswordRequiredError: If the password is unknown.
        """

        if self.__password is None:
            raise PasswordRequiredError("The entry is encrypted, but no password is set.")
        result[0] = allocate_bstr(self.__password)
        return S_OK

    @override
    def raise_if_error(self) -> None:
        """
        Raises the error that aborted the extraction or the first error of an entry.

        Raises:
            BaseException: The recorded error, if any.
        """

        super().raise_if_error()
        if self.__entry_error is not None:
            raise self.__entry_error
