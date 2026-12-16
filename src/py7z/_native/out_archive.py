"""
Copyright (c) Modding Forge
"""

import ctypes
from collections.abc import Mapping
from typing import Any, ClassVar

from ..exceptions import HResultError
from .com_pointer import ComPointer
from .com_types import POINTER, create_method_type
from .guid import IID_SET_PROPERTIES
from .hresult import E_NOINTERFACE, check_hresult
from .prop_variant import PropertyValue, PropVariant
from .seekable_out_stream import SeekableOutStream
from .update_callback import UpdateCallback


class OutArchive:
    """
    Wraps the `IOutArchive` interface that creates archives.
    """

    __UPDATE_METHOD: ClassVar[Any] = create_method_type(POINTER, ctypes.c_uint32, POINTER)
    __SET_PROPERTIES_METHOD: ClassVar[Any] = create_method_type(
        POINTER, POINTER, ctypes.c_uint32
    )

    __pointer: ComPointer

    def __init__(self, pointer: ComPointer) -> None:
        """
        Args:
            pointer (ComPointer): Pointer to the interface.
        """

        self.__pointer = pointer

    def set_properties(self, properties: Mapping[str, PropertyValue]) -> None:
        """
        Configures the compression. Does nothing if the format has no settings.

        Args:
            properties (Mapping[str, PropertyValue]):
                Settings as accepted by the `-m` switch of 7-Zip.

        Raises:
            HResultError: If the format does not accept the settings.
        """

        try:
            pointer: ComPointer = self.__pointer.query_interface(IID_SET_PROPERTIES)
        except HResultError as ex:
            if ex.hresult == E_NOINTERFACE:
                return
            raise

        count: int = len(properties)
        names: Any = (ctypes.c_wchar_p * count)(*properties)
        values: Any = (PropVariant * count)()
        try:
            for variant, value in zip(values, properties.values(), strict=True):
                variant.set_value(value)
            hresult: int = pointer.get_method(3, OutArchive.__SET_PROPERTIES_METHOD)(
                pointer.address, names, values, count
            )
        finally:
            for variant in values:
                variant.clear()
            pointer.release()
        check_hresult(hresult, f"ISetProperties::SetProperties({dict(properties)})")

    def update(
        self, stream: SeekableOutStream, count: int, callback: UpdateCallback
    ) -> int:
        """
        Writes an archive.

        Args:
            stream (SeekableOutStream): Stream of the archive file.
            count (int): Number of entries.
            callback (UpdateCallback): Callback that provides the entries.

        Returns:
            int: HRESULT. The stream or callback may have recorded a more precise error.
        """

        return self.__pointer.get_method(3, OutArchive.__UPDATE_METHOD)(
            self.__pointer.address, stream.address, count, callback.address
        )

    def close(self) -> None:
        """
        Releases the interface.
        """

        self.__pointer.release()
