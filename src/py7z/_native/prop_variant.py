"""
Copyright (c) Modding Forge
"""

from __future__ import annotations

import ctypes
import datetime
import sys
from enum import IntEnum
from typing import Any, ClassVar, Optional

from .bstr import TEXT_ENCODING, allocate_bstr, free_bstr, read_bstr

PropertyValue = bool | int | str | datetime.datetime
"""Python types of the property values that are exchanged with 7-Zip."""

_EPOCH: datetime.datetime = datetime.datetime(1601, 1, 1, tzinfo=datetime.UTC)
"""Start of the time that a FILETIME counts in steps of 100 nanoseconds."""


class VariantType(IntEnum):
    """
    Types of PROPVARIANT values that are used by 7-Zip.
    """

    EMPTY = 0
    INT16 = 2
    INT32 = 3
    BSTR = 8
    BOOL = 11
    UINT8 = 17
    UINT16 = 18
    UINT32 = 19
    INT64 = 20
    UINT64 = 21
    FILETIME = 64


class PropVariant(ctypes.Structure):
    """
    Native PROPVARIANT structure for exchanging property values with 7-Zip.
    """

    class _Data(ctypes.Union):
        """
        Value of a PROPVARIANT.
        """

        _fields_: ClassVar[Any] = [
            ("int16", ctypes.c_int16),
            ("int32", ctypes.c_int32),
            ("int64", ctypes.c_int64),
            ("uint8", ctypes.c_uint8),
            ("uint16", ctypes.c_uint16),
            ("uint32", ctypes.c_uint32),
            ("uint64", ctypes.c_uint64),
            ("pointer", ctypes.c_void_p),
            # The largest member on Windows consists of two pointers. Without it, the
            # structure is too small and arrays of them get the wrong stride.
            ("largest_member", ctypes.c_void_p * (2 if sys.platform == "win32" else 1)),
        ]

    _fields_: ClassVar[Any] = [
        ("variant_type", ctypes.c_uint16),
        ("reserved", ctypes.c_uint16 * 3),
        ("data", _Data),
    ]

    variant_type: int
    """The type of the stored value."""

    data: Any
    """The union that contains the stored value."""

    def get_value(self) -> Optional[PropertyValue]:
        """
        Converts the value to a Python object.

        Returns:
            Optional[PropertyValue]: The value or `None` if it is empty or unsupported.
        """

        match self.variant_type:
            case VariantType.BOOL:
                return self.data.int16 != 0
            case VariantType.BSTR:
                return self.get_bytes().decode(TEXT_ENCODING, errors="replace")
            case VariantType.UINT32:
                return self.data.uint32
            case VariantType.UINT64:
                return self.data.uint64
            case VariantType.FILETIME:
                return self.__get_datetime()
            case VariantType.UINT8:
                return self.data.uint8
            case VariantType.UINT16:
                return self.data.uint16
            case VariantType.INT16:
                return self.data.int16
            case VariantType.INT32:
                return self.data.int32
            case VariantType.INT64:
                return self.data.int64
            case _:
                return None

    def get_bytes(self) -> bytes:
        """
        Reads binary data, which 7-Zip stores as BSTR.

        Returns:
            bytes: The binary data or an empty value for other types.
        """

        if self.variant_type != VariantType.BSTR or not self.data.pointer:
            return b""
        return read_bstr(self.data.pointer)

    def __get_datetime(self) -> Optional[datetime.datetime]:
        """
        Converts a FILETIME.

        Returns:
            Optional[datetime.datetime]:
                The timestamp or `None` if it is not set or out of range.
        """

        ticks: int = self.data.uint64
        if not ticks:
            return None
        try:
            return _EPOCH + datetime.timedelta(microseconds=ticks // 10)
        except OverflowError:
            return None

    def set_value(self, value: PropertyValue) -> None:
        """
        Stores a value.

        Args:
            value (PropertyValue):
                Value to store. Integers must fit into 32 bits. Naive timestamps are
                interpreted as local time.
        """

        self.clear()
        if isinstance(value, bool):
            self.data.int16 = -1 if value else 0
            self.variant_type = VariantType.BOOL
        elif isinstance(value, int):
            self.data.uint32 = value
            self.variant_type = VariantType.UINT32
        elif isinstance(value, str):
            self.data.pointer = allocate_bstr(value)
            self.variant_type = VariantType.BSTR
        else:
            elapsed: datetime.timedelta = value.astimezone(datetime.UTC) - _EPOCH
            ticks: int = elapsed // datetime.timedelta(microseconds=1) * 10
            self.data.uint64 = max(0, ticks)
            self.variant_type = VariantType.FILETIME

    def set_uint64(self, value: int) -> None:
        """
        Stores an integer with 64 bits, which 7-Zip requires for file sizes.

        Args:
            value (int): Value to store.
        """

        self.clear()
        self.data.uint64 = value
        self.variant_type = VariantType.UINT64

    def clear(self) -> None:
        """
        Frees the value and resets the variant to an empty one.
        """

        if self.variant_type == VariantType.BSTR and self.data.pointer:
            free_bstr(self.data.pointer)
        self.variant_type = VariantType.EMPTY
        self.data.uint64 = 0
