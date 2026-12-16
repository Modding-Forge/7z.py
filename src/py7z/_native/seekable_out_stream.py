"""
Copyright (c) Modding Forge
"""

import ctypes
from typing import Any, ClassVar

from .com_interface import ComInterface
from .com_types import POINTER, UINT32_POINTER, UINT64_POINTER, create_method_type
from .guid import IID_OUT_STREAM, IID_SEQUENTIAL_OUT_STREAM
from .hresult import S_OK
from .out_stream import OutStream


class SeekableOutStream(OutStream):
    """
    Lets 7-Zip write to any position of a Python file. Required for creating archives.
    """

    _INTERFACES: ClassVar[tuple[ComInterface, ...]] = (
        ComInterface(
            interface_ids=(IID_OUT_STREAM, IID_SEQUENTIAL_OUT_STREAM),
            methods=(
                ("_write", create_method_type(POINTER, ctypes.c_uint32, UINT32_POINTER)),
                (
                    "_seek",
                    create_method_type(ctypes.c_int64, ctypes.c_uint32, UINT64_POINTER),
                ),
                ("_set_size", create_method_type(ctypes.c_uint64)),
            ),
        ),
    )

    def _seek(self, offset: int, origin: int, new_position: Any) -> int:
        """
        Implements `IOutStream::Seek`.

        Args:
            offset (int): Offset relative to the origin.
            origin (int): Same values as `os.SEEK_SET`, `os.SEEK_CUR` and `os.SEEK_END`.
            new_position (Any): Receives the new position.

        Returns:
            int: `S_OK`.
        """

        position: int = self._file.seek(offset, origin)
        if new_position:
            new_position[0] = position
        return S_OK

    def _set_size(self, size: int) -> int:
        """
        Implements `IOutStream::SetSize`.

        Args:
            size (int): New size of the file.

        Returns:
            int: `S_OK`.
        """

        self._file.truncate(size)
        return S_OK
