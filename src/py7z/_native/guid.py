"""
Copyright (c) Modding Forge
"""

from __future__ import annotations

import ctypes
from typing import Any, ClassVar
from uuid import UUID


class Guid(ctypes.Structure):
    """
    Native GUID structure that identifies COM interfaces and classes.
    """

    _fields_: ClassVar[Any] = [("data", ctypes.c_ubyte * 16)]

    @classmethod
    def from_uuid(cls, value: UUID) -> Guid:
        """
        Creates a native GUID.

        Args:
            value (UUID): UUID to convert.

        Returns:
            Guid: Native GUID.
        """

        return cls.from_buffer_copy(value.bytes_le)


def _create_interface_id(group: int, index: int) -> Guid:
    """
    Creates the ID of a 7-Zip interface.

    Args:
        group (int): Interface group.
        index (int): Index of the interface within the group.

    Returns:
        Guid: Interface ID.
    """

    return Guid.from_uuid(UUID(f"23170F69-40C1-278A-0000-00{group:02X}00{index:02X}0000"))


IID_UNKNOWN: Guid = Guid.from_uuid(UUID("00000000-0000-0000-C000-000000000046"))
IID_PROGRESS: Guid = _create_interface_id(0x00, 0x05)
IID_SEQUENTIAL_IN_STREAM: Guid = _create_interface_id(0x03, 0x01)
IID_SEQUENTIAL_OUT_STREAM: Guid = _create_interface_id(0x03, 0x02)
IID_IN_STREAM: Guid = _create_interface_id(0x03, 0x03)
IID_OUT_STREAM: Guid = _create_interface_id(0x03, 0x04)
IID_CRYPTO_GET_TEXT_PASSWORD: Guid = _create_interface_id(0x05, 0x10)
IID_CRYPTO_GET_TEXT_PASSWORD_2: Guid = _create_interface_id(0x05, 0x11)
IID_SET_PROPERTIES: Guid = _create_interface_id(0x06, 0x03)
IID_ARCHIVE_OPEN_CALLBACK: Guid = _create_interface_id(0x06, 0x10)
IID_ARCHIVE_EXTRACT_CALLBACK: Guid = _create_interface_id(0x06, 0x20)
IID_IN_ARCHIVE: Guid = _create_interface_id(0x06, 0x60)
IID_ARCHIVE_UPDATE_CALLBACK: Guid = _create_interface_id(0x06, 0x80)
IID_OUT_ARCHIVE: Guid = _create_interface_id(0x06, 0xA0)
