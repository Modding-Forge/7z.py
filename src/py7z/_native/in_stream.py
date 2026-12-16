"""
Copyright (c) Modding Forge
"""

import ctypes
import io
from typing import Any, ClassVar, override

from .com_interface import ComInterface
from .com_object import ComObject
from .com_types import POINTER, UINT32_POINTER, UINT64_POINTER, create_method_type
from .guid import IID_IN_STREAM, IID_SEQUENTIAL_IN_STREAM
from .hresult import S_OK, STG_E_INVALIDFUNCTION


class InStream(ComObject):
    """
    Lets 7-Zip read from a Python file.
    """

    _INTERFACES: ClassVar[tuple[ComInterface, ...]] = (
        ComInterface(
            interface_ids=(IID_IN_STREAM, IID_SEQUENTIAL_IN_STREAM),
            methods=(
                ("_read", create_method_type(POINTER, ctypes.c_uint32, UINT32_POINTER)),
                (
                    "_seek",
                    create_method_type(ctypes.c_int64, ctypes.c_uint32, UINT64_POINTER),
                ),
            ),
        ),
    )

    __file: io.FileIO | io.BytesIO

    def __init__(self, file: io.FileIO | io.BytesIO) -> None:
        """
        Args:
            file (io.FileIO | io.BytesIO):
                File to read from. It is closed by `close()` or when 7-Zip releases the
                handed over stream.
        """

        super().__init__()
        self.__file = file

    def close(self) -> None:
        """
        Closes the file.
        """

        self.__file.close()

    @override
    def _on_released(self) -> None:
        self.close()

    def _read(self, data: int, size: int, processed_size: Any) -> int:
        """
        Implements `ISequentialInStream::Read`.

        Args:
            data (int): Address of the buffer to fill.
            size (int): Size of the buffer.
            processed_size (Any): Receives the number of read bytes.

        Returns:
            int: `S_OK`.
        """

        count: int = 0
        if size:
            buffer: Any = (ctypes.c_ubyte * size).from_address(data)
            count = self.__file.readinto(buffer) or 0
        if processed_size:
            processed_size[0] = count
        return S_OK

    def _seek(self, offset: int, origin: int, new_position: Any) -> int:
        """
        Implements `IInStream::Seek`.

        Args:
            offset (int): Offset relative to the origin.
            origin (int): Same values as `os.SEEK_SET`, `os.SEEK_CUR` and `os.SEEK_END`.
            new_position (Any): Receives the new position.

        Returns:
            int: `S_OK` or `STG_E_INVALIDFUNCTION` for invalid positions.
        """

        try:
            position: int = self.__file.seek(offset, origin)
        except (OSError, ValueError):
            # Corrupt archives contain invalid offsets. 7-Zip handles this itself.
            return STG_E_INVALIDFUNCTION
        if new_position:
            new_position[0] = position
        return S_OK
