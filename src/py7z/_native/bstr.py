"""
Copyright (c) Modding Forge

Manages BSTR values, which 7-Zip uses for text and binary data. They consist of a length
prefix, the content and a terminator. The pointer refers to the content.
"""

import ctypes
import sys
from functools import cache
from typing import Any

TEXT_ENCODING: str = "utf-16-le" if sys.platform == "win32" else "utf-32-le"
"""Encoding of text, which depends on the size of the native `wchar_t`."""

_PREFIX_SIZE: int = 4
"""Size of the length prefix."""


@cache
def _get_system_library() -> Any:
    """
    Loads the system library that allocates BSTR values.

    Returns:
        Any: `oleaut32.dll` on Windows, otherwise the C library. 7-Zip uses `malloc` and
            `free` there.
    """

    if sys.platform == "win32":
        library: Any = ctypes.WinDLL("oleaut32.dll")
        library.SysAllocStringByteLen.argtypes = [ctypes.c_char_p, ctypes.c_uint32]
        library.SysAllocStringByteLen.restype = ctypes.c_void_p
        library.SysFreeString.argtypes = [ctypes.c_void_p]
        library.SysFreeString.restype = None
    else:
        library = ctypes.CDLL(None)
        library.malloc.argtypes = [ctypes.c_size_t]
        library.malloc.restype = ctypes.c_void_p
        library.free.argtypes = [ctypes.c_void_p]
        library.free.restype = None
    return library


def allocate_bstr(text: str) -> int:
    """
    Allocates a BSTR. 7-Zip frees the strings that are passed to it.

    Args:
        text (str): Content of the string.

    Returns:
        int: Address of the content.

    Raises:
        MemoryError: If the string could not be allocated.
    """

    content: bytes = text.encode(TEXT_ENCODING, errors="replace")
    address: int
    if sys.platform == "win32":
        address = _get_system_library().SysAllocStringByteLen(content, len(content)) or 0
    else:
        terminator = bytes(ctypes.sizeof(ctypes.c_wchar))
        data: bytes = (
            len(content).to_bytes(_PREFIX_SIZE, sys.byteorder) + content + terminator
        )
        start: int = _get_system_library().malloc(len(data)) or 0
        if start:
            ctypes.memmove(start, data, len(data))
        address = start + _PREFIX_SIZE if start else 0

    if not address:
        raise MemoryError("Failed to allocate a BSTR.")
    return address


def read_bstr(address: int) -> bytes:
    """
    Reads a BSTR.

    Args:
        address (int): Address of the content.

    Returns:
        bytes: Raw content. Text can be decoded with `TEXT_ENCODING`.
    """

    size: int = ctypes.c_uint32.from_address(address - _PREFIX_SIZE).value
    return ctypes.string_at(address, size)


def free_bstr(address: int) -> None:
    """
    Frees a BSTR.

    Args:
        address (int): Address of the content.
    """

    if sys.platform == "win32":
        _get_system_library().SysFreeString(address)
    else:
        _get_system_library().free(address - _PREFIX_SIZE)
