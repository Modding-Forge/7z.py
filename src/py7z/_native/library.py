"""
Copyright (c) Modding Forge
"""

from __future__ import annotations

import ctypes
import sys
import sysconfig
from functools import cache
from pathlib import Path
from typing import Any, ClassVar, Optional
from uuid import UUID

from ..archive_format import ArchiveFormat
from ..exceptions import ArchiveFormatError, DllLoadError
from .bstr import TEXT_ENCODING
from .com_pointer import ComPointer
from .com_types import HRESULT, POINTER
from .guid import Guid
from .hresult import check_hresult
from .prop_variant import PropVariant


class Library:
    """
    Provides access to a loaded 7-Zip library.
    """

    __FILE_NAME: ClassVar[str] = "7z.dll" if sys.platform == "win32" else "7z.so"

    __NAME_PROPERTY: ClassVar[int] = 0
    __CLASS_ID_PROPERTY: ClassVar[int] = 1
    __EXTENSIONS_PROPERTY: ClassVar[int] = 2
    __IS_WRITABLE_PROPERTY: ClassVar[int] = 4
    __SIGNATURE_PROPERTY: ClassVar[int] = 6
    __MULTI_SIGNATURE_PROPERTY: ClassVar[int] = 7
    __SIGNATURE_OFFSET_PROPERTY: ClassVar[int] = 8

    __dll: Any
    __formats: tuple[ArchiveFormat, ...]

    def __init__(self, path: Path) -> None:
        """
        Args:
            path (Path): Path to the library.

        Raises:
            DllLoadError: If the library cannot be loaded.
        """

        if not path.is_file():
            raise DllLoadError(f"7-Zip library not found at '{path}'.")

        try:
            self.__dll = ctypes.CDLL(str(path.resolve()))
            self.__dll.CreateObject.argtypes = [POINTER, POINTER, POINTER]
            self.__dll.CreateObject.restype = HRESULT
            self.__dll.GetNumberOfFormats.argtypes = [POINTER]
            self.__dll.GetNumberOfFormats.restype = HRESULT
            self.__dll.GetHandlerProperty2.argtypes = [
                ctypes.c_uint32,
                ctypes.c_uint32,
                POINTER,
            ]
            self.__dll.GetHandlerProperty2.restype = HRESULT
        except (OSError, AttributeError) as ex:
            raise DllLoadError(f"Failed to load '{path}': {ex}") from ex

        self.__formats = self.__load_formats()

    @staticmethod
    @cache
    def load(path: Optional[Path] = None) -> Library:
        """
        Loads a library. Each one is only loaded once.

        Args:
            path (Optional[Path], optional):
                Path to a 7z.dll or 7z.so. Defaults to None, which loads the bundled one.

        Returns:
            Library: The loaded library.

        Raises:
            DllLoadError: If the library cannot be loaded.
        """

        return Library(path if path is not None else Library.__get_bundled_path())

    @staticmethod
    def __get_bundled_path() -> Path:
        """
        Returns the path to the bundled library for the current interpreter.

        Returns:
            Path: Path to the library.

        Raises:
            DllLoadError: If no library is bundled for the interpreter.
        """

        # The interpreter may have another architecture than the machine that emulates it.
        platform: str = sysconfig.get_platform()
        relative_path: Path = Path("res") / platform / Library.__FILE_NAME
        # The library is only copied into the package when a wheel is built.
        for directory in (Path(__file__).parents[1], Path(__file__).parents[3]):
            if (directory / relative_path).is_file():
                return directory / relative_path

        raise DllLoadError(
            f"This installation of py7z contains no 7-Zip library for '{platform}'. "
            "Libraries are available for 64-bit Windows and Linux."
        )

    def __load_formats(self) -> tuple[ArchiveFormat, ...]:
        """
        Queries the supported archive formats.

        Returns:
            tuple[ArchiveFormat, ...]: The supported formats.
        """

        count = ctypes.c_uint32()
        hresult: int = self.__dll.GetNumberOfFormats(ctypes.addressof(count))
        check_hresult(hresult, "GetNumberOfFormats")
        return tuple(self.__load_format(index) for index in range(count.value))

    def __load_format(self, index: int) -> ArchiveFormat:
        """
        Queries the properties of an archive format.

        Args:
            index (int): Index of the format.

        Returns:
            ArchiveFormat: The format.
        """

        def get_bytes(property_id: int) -> bytes:
            return self.__get_format_property(index, property_id)[1]

        signatures: list[bytes] = []
        signature: bytes = get_bytes(Library.__SIGNATURE_PROPERTY)
        if signature:
            signatures.append(signature)
        # Every one of multiple signatures is preceded by its length.
        remaining: bytes = get_bytes(Library.__MULTI_SIGNATURE_PROPERTY)
        while remaining:
            end: int = remaining[0] + 1
            signatures.append(remaining[1:end])
            remaining = remaining[end:]

        extensions: str = get_bytes(Library.__EXTENSIONS_PROPERTY).decode(TEXT_ENCODING)
        is_writable: Any = self.__get_format_property(
            index, Library.__IS_WRITABLE_PROPERTY
        )[0]
        signature_offset: Any = self.__get_format_property(
            index, Library.__SIGNATURE_OFFSET_PROPERTY
        )[0]
        return ArchiveFormat(
            name=get_bytes(Library.__NAME_PROPERTY).decode(TEXT_ENCODING),
            extensions=tuple(f".{extension}" for extension in extensions.split()),
            is_writable=bool(is_writable),
            class_id=UUID(bytes_le=get_bytes(Library.__CLASS_ID_PROPERTY)),
            signatures=tuple(signatures),
            signature_offset=signature_offset or 0,
        )

    def __get_format_property(self, index: int, property_id: int) -> tuple[Any, bytes]:
        """
        Queries a property of an archive format.

        Args:
            index (int): Index of the format.
            property_id (int): ID of the property.

        Returns:
            tuple[Any, bytes]:
                The converted value and the raw content if it is a string or binary data.
        """

        variant = PropVariant()
        hresult: int = self.__dll.GetHandlerProperty2(
            index, property_id, ctypes.addressof(variant)
        )
        check_hresult(hresult, "GetHandlerProperty2")
        try:
            return variant.get_value(), variant.get_bytes()
        finally:
            variant.clear()

    def create_archive(
        self, archive_format: ArchiveFormat, interface_id: Guid
    ) -> ComPointer:
        """
        Creates the object that processes archives of a format.

        Args:
            archive_format (ArchiveFormat): Format of the archive.
            interface_id (Guid): ID of the requested interface.

        Returns:
            ComPointer: The created object.

        Raises:
            HResultError: If the object cannot be created.
        """

        class_id: Guid = Guid.from_uuid(archive_format.class_id)
        result = ctypes.c_void_p()
        hresult: int = self.__dll.CreateObject(
            ctypes.addressof(class_id),
            ctypes.addressof(interface_id),
            ctypes.addressof(result),
        )
        check_hresult(hresult, f"CreateObject for format '{archive_format.name}'")
        return ComPointer(result.value or 0)

    def get_format(self, name: str) -> ArchiveFormat:
        """
        Finds a format by its name.

        Args:
            name (str): Name of the format (case-insensitive).

        Returns:
            ArchiveFormat: The format.

        Raises:
            ArchiveFormatError: If there is no format with this name.
        """

        for archive_format in self.__formats:
            if archive_format.name.casefold() == name.casefold():
                return archive_format
        raise ArchiveFormatError(f"Unknown archive format '{name}'.")

    @property
    def formats(self) -> tuple[ArchiveFormat, ...]:
        """The supported archive formats."""

        return self.__formats
