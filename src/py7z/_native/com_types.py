"""
Copyright (c) Modding Forge
"""

import ctypes
from typing import Any

# The native types are annotated with `Any` because ctypes creates function and pointer
# types at runtime, which cannot be expressed statically.
HRESULT: Any = ctypes.c_int32
ULONG: Any = ctypes.c_uint32
POINTER: Any = ctypes.c_void_p
INT32_POINTER: Any = ctypes.POINTER(ctypes.c_int32)
UINT32_POINTER: Any = ctypes.POINTER(ctypes.c_uint32)
UINT64_POINTER: Any = ctypes.POINTER(ctypes.c_uint64)
POINTER_POINTER: Any = ctypes.POINTER(ctypes.c_void_p)


def create_method_type(*argument_types: Any, result_type: Any = HRESULT) -> Any:
    """
    Creates the function type of a COM method.

    64-bit Windows has a single calling convention. Therefore, `CFUNCTYPE` is equivalent
    to `WINFUNCTYPE` and keeps this package importable on other platforms.

    Args:
        *argument_types (Any): Types of the arguments after the interface pointer.
        result_type (Any, optional): Type of the result. Defaults to HRESULT.

    Returns:
        Any: Function type.
    """

    return ctypes.CFUNCTYPE(result_type, POINTER, *argument_types)


REFERENCE_METHOD: Any = create_method_type(result_type=ULONG)
"""Type of `IUnknown::AddRef` and `IUnknown::Release`."""

QUERY_INTERFACE_METHOD: Any = create_method_type(POINTER, POINTER)
"""Type of `IUnknown::QueryInterface`."""
