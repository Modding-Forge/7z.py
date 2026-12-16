"""
Copyright (c) Modding Forge
"""

from typing import Any, ClassVar, Optional

from .bstr import allocate_bstr
from .com_interface import ComInterface
from .com_object import ComObject
from .com_types import POINTER_POINTER, UINT64_POINTER, create_method_type
from .guid import IID_ARCHIVE_OPEN_CALLBACK, IID_CRYPTO_GET_TEXT_PASSWORD
from .hresult import E_ABORT, S_OK


class OpenCallback(ComObject):
    """
    Provides the password while an archive is opened.
    """

    _INTERFACES: ClassVar[tuple[ComInterface, ...]] = (
        ComInterface(
            interface_ids=(IID_ARCHIVE_OPEN_CALLBACK,),
            methods=(
                ("_ignore_progress", create_method_type(UINT64_POINTER, UINT64_POINTER)),
                ("_ignore_progress", create_method_type(UINT64_POINTER, UINT64_POINTER)),
            ),
        ),
        ComInterface(
            interface_ids=(IID_CRYPTO_GET_TEXT_PASSWORD,),
            methods=(("_get_password", create_method_type(POINTER_POINTER)),),
        ),
    )

    __password: Optional[str]
    __is_password_requested: bool

    def __init__(self, password: Optional[str]) -> None:
        """
        Args:
            password (Optional[str]): Password of the archive, if known.
        """

        super().__init__()
        self.__password = password
        self.__is_password_requested = False

    def _ignore_progress(self, files: Any, size: Any) -> int:
        """
        Implements `IArchiveOpenCallback::SetTotal` and `SetCompleted`.

        Args:
            files (Any): Number of files.
            size (Any): Number of bytes.

        Returns:
            int: `S_OK`.
        """

        return S_OK

    def _get_password(self, result: Any) -> int:
        """
        Implements `ICryptoGetTextPassword::CryptoGetTextPassword`.

        Args:
            result (Any): Receives the password.

        Returns:
            int: `S_OK` or `E_ABORT` if the password is unknown.
        """

        self.__is_password_requested = True
        if self.__password is None:
            return E_ABORT
        result[0] = allocate_bstr(self.__password)
        return S_OK

    @property
    def is_password_requested(self) -> bool:
        """Whether a password was needed to read the list of entries."""

        return self.__is_password_requested
