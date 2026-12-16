"""
Copyright (c) Modding Forge
"""

import ctypes
from collections.abc import Sequence
from typing import Any, ClassVar, Optional

from .com_pointer import ComPointer
from .com_types import POINTER, UINT64_POINTER, create_method_type
from .extract_callback import ExtractCallback
from .hresult import check_hresult
from .in_stream import InStream
from .open_callback import OpenCallback
from .prop_variant import PropertyValue, PropVariant


class InArchive:
    """
    Wraps the `IInArchive` interface that reads archives.
    """

    __OPEN_METHOD: ClassVar[Any] = create_method_type(POINTER, UINT64_POINTER, POINTER)
    __CLOSE_METHOD: ClassVar[Any] = create_method_type()
    __GET_COUNT_METHOD: ClassVar[Any] = create_method_type(POINTER)
    __GET_PROPERTY_METHOD: ClassVar[Any] = create_method_type(
        ctypes.c_uint32, ctypes.c_uint32, POINTER
    )
    __EXTRACT_METHOD: ClassVar[Any] = create_method_type(
        POINTER, ctypes.c_uint32, ctypes.c_int32, POINTER
    )
    __GET_ARCHIVE_PROPERTY_METHOD: ClassVar[Any] = create_method_type(
        ctypes.c_uint32, POINTER
    )

    __ALL_ENTRIES: ClassVar[int] = 0xFFFFFFFF

    __pointer: ComPointer
    __get_property: Any

    def __init__(self, pointer: ComPointer) -> None:
        """
        Args:
            pointer (ComPointer): Pointer to the interface.
        """

        self.__pointer = pointer
        # This method is called many times for every entry.
        self.__get_property = pointer.get_method(6, InArchive.__GET_PROPERTY_METHOD)

    def open(
        self,
        stream: InStream,
        callback: OpenCallback,
        max_start_position: Optional[int],
    ) -> int:
        """
        Opens an archive.

        Args:
            stream (InStream): Stream of the archive file.
            callback (OpenCallback): Callback that provides the password.
            max_start_position (Optional[int]):
                Last position at which the archive may start or `None` for no limit.

        Returns:
            int: HRESULT. `S_FALSE` means that the file is not a valid archive.
        """

        limit: Any = None
        if max_start_position is not None:
            limit = ctypes.byref(ctypes.c_uint64(max_start_position))
        return self.__pointer.get_method(3, InArchive.__OPEN_METHOD)(
            self.__pointer.address, stream.address, limit, callback.address
        )

    def close(self) -> None:
        """
        Closes the archive and releases the interface.
        """

        self.__pointer.get_method(4, InArchive.__CLOSE_METHOD)(self.__pointer.address)
        self.__pointer.release()

    def get_count(self) -> int:
        """
        Returns the number of entries.

        Returns:
            int: Number of entries including directories.

        Raises:
            HResultError: If the operation fails.
        """

        count = ctypes.c_uint32()
        hresult: int = self.__pointer.get_method(5, InArchive.__GET_COUNT_METHOD)(
            self.__pointer.address, ctypes.addressof(count)
        )
        check_hresult(hresult, "IInArchive::GetNumberOfItems")
        return count.value

    def get_property(self, index: int, property_id: int) -> Optional[PropertyValue]:
        """
        Returns a property of an entry.

        Args:
            index (int): Index of the entry, which is not validated by 7-Zip.
            property_id (int): ID of the property.

        Returns:
            Optional[PropertyValue]: The value or `None` if it is not available.

        Raises:
            HResultError: If the operation fails.
        """

        variant = PropVariant()
        hresult: int = self.__get_property(
            self.__pointer.address, index, property_id, ctypes.addressof(variant)
        )
        check_hresult(hresult, "IInArchive::GetProperty")
        try:
            return variant.get_value()
        finally:
            variant.clear()

    def get_archive_property(self, property_id: int) -> Optional[PropertyValue]:
        """
        Returns a property of the archive.

        Args:
            property_id (int): ID of the property.

        Returns:
            Optional[PropertyValue]: The value or `None` if it is not available.

        Raises:
            HResultError: If the operation fails.
        """

        variant = PropVariant()
        hresult: int = self.__pointer.get_method(
            8, InArchive.__GET_ARCHIVE_PROPERTY_METHOD
        )(self.__pointer.address, property_id, ctypes.addressof(variant))
        check_hresult(hresult, "IInArchive::GetArchiveProperty")
        try:
            return variant.get_value()
        finally:
            variant.clear()

    def extract(
        self, indices: Optional[Sequence[int]], is_test: bool, callback: ExtractCallback
    ) -> int:
        """
        Extracts entries in a single pass.

        Args:
            indices (Optional[Sequence[int]]):
                Ascending indices of the entries or `None` for all.
            is_test (bool): Whether to only check the content.
            callback (ExtractCallback): Callback that receives the content.

        Returns:
            int: HRESULT. The callback may have recorded a more precise error.
        """

        native_indices: Any = None
        count: int = InArchive.__ALL_ENTRIES
        if indices is not None:
            count = len(indices)
            native_indices = (ctypes.c_uint32 * count)(*indices)
        return self.__pointer.get_method(7, InArchive.__EXTRACT_METHOD)(
            self.__pointer.address, native_indices, count, int(is_test), callback.address
        )
