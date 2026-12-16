"""
Copyright (c) Modding Forge
"""

from ..exceptions import HResultError

S_OK: int = 0x00000000
S_FALSE: int = 0x00000001
E_NOINTERFACE: int = 0x80004002
E_ABORT: int = 0x80004004
E_FAIL: int = 0x80004005
E_INVALIDARG: int = 0x80070057
STG_E_INVALIDFUNCTION: int = 0x80030001


def succeeded(hresult: int) -> bool:
    """
    Checks whether an HRESULT is a success code.

    Args:
        hresult (int): Signed or unsigned HRESULT.

    Returns:
        bool: `True` for success codes, including `S_FALSE`.
    """

    return not hresult & 0x80000000


def check_hresult(hresult: int, operation: str) -> None:
    """
    Raises an exception if an HRESULT is an error code.

    Args:
        hresult (int): Signed or unsigned HRESULT.
        operation (str): Name of the failed operation for the error message.

    Raises:
        HResultError: If the HRESULT is an error code.
    """

    if not succeeded(hresult):
        unsigned: int = hresult & 0xFFFFFFFF
        raise HResultError(unsigned, f"{operation} failed: HRESULT 0x{unsigned:08X}")
