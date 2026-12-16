"""
Copyright (c) Modding Forge
"""

from __future__ import annotations

import ctypes
import sys
from typing import Any

from .com_types import POINTER_POINTER, QUERY_INTERFACE_METHOD, REFERENCE_METHOD
from .guid import Guid
from .hresult import check_hresult


class ComPointer:
    """
    Reference to a COM object of 7-Zip.

    Takes over the reference that the creating call already added for its caller. It is
    given back by `release()` or on destruction.
    """

    __address: int
    __is_released: bool

    def __init__(self, address: int) -> None:
        """
        Args:
            address (int): Address of the already referenced COM object.
        """

        self.__address = address
        self.__is_released = False

    def __del__(self) -> None:
        """
        Gives back the reference unless the interpreter shuts down.
        """

        # Releasing an object may call back into Python, which is not possible anymore
        # at that point.
        if not sys.is_finalizing():
            self.release()

    def release(self) -> None:
        """
        Gives back the reference. Does nothing if this already happened.
        """

        if not self.__is_released:
            self.__is_released = True
            self.get_method(2, REFERENCE_METHOD)(self.__address)

    def get_method(self, index: int, method_type: Any) -> Any:
        """
        Looks up a method in the vtable.

        Args:
            index (int): Index of the method in the vtable.
            method_type (Any): Function type of the method.

        Returns:
            Any: Function that expects `address` as its first argument.
        """

        vtable: int = ctypes.cast(self.__address, POINTER_POINTER)[0]
        return method_type(ctypes.cast(vtable, POINTER_POINTER)[index])

    def query_interface(self, interface_id: Guid) -> ComPointer:
        """
        Requests another interface of the object.

        Args:
            interface_id (Guid): ID of the interface.

        Returns:
            ComPointer: Reference to the interface.

        Raises:
            HResultError: If the object does not support the interface.
        """

        result = ctypes.c_void_p()
        hresult: int = self.get_method(0, QUERY_INTERFACE_METHOD)(
            self.__address, ctypes.addressof(interface_id), ctypes.addressof(result)
        )
        check_hresult(hresult, "IUnknown::QueryInterface")
        return ComPointer(result.value or 0)

    @property
    def address(self) -> int:
        """The address of the COM object."""

        return self.__address
