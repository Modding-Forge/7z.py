"""
Copyright (c) Modding Forge
"""

import ctypes
from typing import Any, BinaryIO, ClassVar

from .com_interface import ComInterface
from .com_object import ComObject
from .com_types import POINTER, UINT32_POINTER, create_method_type
from .guid import IID_SEQUENTIAL_OUT_STREAM
from .hresult import S_OK


class OutStream(ComObject):
    """
    Lets 7-Zip write to a Python file from start to end.
    """

    _INTERFACES: ClassVar[tuple[ComInterface, ...]] = (
        ComInterface(
            interface_ids=(IID_SEQUENTIAL_OUT_STREAM,),
            methods=(
                ("_write", create_method_type(POINTER, ctypes.c_uint32, UINT32_POINTER)),
            ),
        ),
    )

    _file: BinaryIO
    """The file to write to."""

    def __init__(self, file: BinaryIO) -> None:
        """
        Args:
            file (BinaryIO): File to write to. It is not closed by this class.
        """

        super().__init__()
        self._file = file

    def _write(self, data: int, size: int, processed_size: Any) -> int:
        """
        Implements `ISequentialOutStream::Write`.

        Args:
            data (int): Address of the data.
            size (int): Size of the data.
            processed_size (Any): Receives the number of written bytes.

        Returns:
            int: `S_OK`.
        """

        count: int = self._file.write(ctypes.string_at(data, size)) if size else 0
        if processed_size:
            processed_size[0] = count
        return S_OK
