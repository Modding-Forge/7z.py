"""
Copyright (c) Modding Forge
"""

from __future__ import annotations

import ctypes
from functools import cache
from threading import RLock
from typing import Any, ClassVar, Optional
from weakref import WeakValueDictionary

from .com_interface import ComInterface
from .com_types import QUERY_INTERFACE_METHOD, REFERENCE_METHOD
from .guid import IID_UNKNOWN, Guid
from .hresult import E_ABORT, E_FAIL, E_NOINTERFACE, S_OK


class ComObject:
    """
    Base class for COM objects that are implemented in Python and called by 7-Zip.

    7-Zip calls methods by their position in the vtable. Therefore, every interface that
    does not extend another one needs its own vtable and must be listed separately in
    `_INTERFACES`.

    The vtables are shared by all instances and find the instance by its address. This
    avoids reference cycles, so instances are destroyed as soon as they are not used
    anymore. They stay alive while 7-Zip holds a reference.
    """

    _INTERFACES: ClassVar[tuple[ComInterface, ...]]
    """The implemented interfaces, starting with the primary one."""

    # 7-Zip may use several threads at the same time.
    __LOCK: ClassVar[RLock] = RLock()
    __INSTANCES: ClassVar[WeakValueDictionary[int, ComObject]] = WeakValueDictionary()
    __REFERENCED: ClassVar[dict[int, ComObject]] = {}

    __vtables: list[tuple[Any, list[Any]]]
    __pointers: Any
    __addresses: list[int]
    __reference_count: int
    __owner: Optional[ComObject]
    __error: Optional[BaseException]

    def __init__(self) -> None:
        self.__reference_count = 0
        self.__owner = None
        self.__error = None
        self.__vtables = [
            ComObject.__create_vtable(interface.methods) for interface in self._INTERFACES
        ]

        # An interface pointer is the address of a pointer to the vtable.
        count: int = len(self.__vtables)
        self.__pointers = (ctypes.c_void_p * count)(
            *(ctypes.addressof(vtable) for vtable, _ in self.__vtables)
        )
        start: int = ctypes.addressof(self.__pointers)
        pointer_size: int = ctypes.sizeof(ctypes.c_void_p)
        self.__addresses = [start + index * pointer_size for index in range(count)]
        with ComObject.__LOCK:
            for address in self.__addresses:
                ComObject.__INSTANCES[address] = self

    @staticmethod
    @cache
    def __create_vtable(methods: tuple[tuple[str, Any], ...]) -> tuple[Any, list[Any]]:
        """
        Creates the vtable of an interface.

        Args:
            methods (tuple[tuple[str, Any], ...]): Method names and function types.

        Returns:
            tuple[Any, list[Any]]:
                The vtable and the functions that must be kept alive with it.
        """

        def create_function(name: str, method_type: Any) -> Any:
            def call(this: int, *args: Any) -> int:
                return ComObject.__dispatch(name, this, args)

            return method_type(call)

        functions: list[Any] = [
            QUERY_INTERFACE_METHOD(ComObject.__query_interface),
            REFERENCE_METHOD(ComObject.__add_reference),
            REFERENCE_METHOD(ComObject.__release),
            *(create_function(name, method_type) for name, method_type in methods),
        ]
        vtable: Any = (ctypes.c_void_p * len(functions))(
            *(ctypes.cast(function, ctypes.c_void_p).value for function in functions)
        )
        return vtable, functions

    @staticmethod
    def __dispatch(name: str, this: int, args: tuple[Any, ...]) -> int:
        """
        Calls the Python implementation of a COM method.

        An exception must not leave a ctypes callback: ctypes would only print it and
        return 0 (`S_OK`) to 7-Zip. It is recorded instead and the operation aborted,
        so that the caller of the operation can raise it.

        Args:
            name (str): Name of the Python method.
            this (int): Interface pointer.
            args (tuple[Any, ...]): Remaining arguments.

        Returns:
            int: HRESULT of the method or `E_ABORT` if it raised an exception.
        """

        with ComObject.__LOCK:
            instance: Optional[ComObject] = ComObject.__INSTANCES.get(this)
        if instance is None:
            return E_FAIL

        try:
            return getattr(instance, name)(*args)
        except BaseException as ex:
            instance._record_error(ex)
            return E_ABORT

    @staticmethod
    def __query_interface(this: int, id_address: int, result_address: int) -> int:
        """
        Implements `IUnknown::QueryInterface`.

        Args:
            this (int): Interface pointer.
            id_address (int): Address of the requested interface ID.
            result_address (int): Address that receives the interface pointer.

        Returns:
            int: `S_OK` or an error code.
        """

        result: ctypes.c_void_p = ctypes.c_void_p.from_address(result_address)
        result.value = None
        with ComObject.__LOCK:
            instance: Optional[ComObject] = ComObject.__INSTANCES.get(this)
        if instance is None:
            return E_FAIL

        requested_id: bytes = ctypes.string_at(id_address, ctypes.sizeof(Guid))
        address: Optional[int] = None
        if requested_id == bytes(IID_UNKNOWN):
            address = instance.address
        for interface_address, interface in zip(
            instance.__addresses, instance._INTERFACES, strict=True
        ):
            if requested_id in map(bytes, interface.interface_ids):
                address = interface_address
        if address is None:
            return E_NOINTERFACE

        result.value = address
        ComObject.__add_reference(address)
        return S_OK

    @staticmethod
    def __add_reference(this: int) -> int:
        """
        Implements `IUnknown::AddRef`.

        Args:
            this (int): Interface pointer.

        Returns:
            int: New number of references held by 7-Zip.
        """

        with ComObject.__LOCK:
            instance: Optional[ComObject] = ComObject.__INSTANCES.get(this)
            if instance is None:
                return 0

            instance.__reference_count += 1
            ComObject.__REFERENCED[id(instance)] = instance
            return instance.__reference_count

    @staticmethod
    def __release(this: int) -> int:
        """
        Implements `IUnknown::Release`.

        Args:
            this (int): Interface pointer.

        Returns:
            int: Remaining number of references held by 7-Zip.
        """

        with ComObject.__LOCK:
            instance: Optional[ComObject] = ComObject.__INSTANCES.get(this)
            if instance is None or not instance.__reference_count:
                return 0

            instance.__reference_count -= 1
            if instance.__reference_count:
                return instance.__reference_count
            ComObject.__REFERENCED.pop(id(instance), None)

        if instance.__owner is not None:
            try:
                instance._on_released()
            except Exception as ex:
                instance._record_error(ex)
        return 0

    def hand_over(self, owner: ComObject) -> int:
        """
        Passes this object to 7-Zip, which keeps it alive until it releases it.

        Args:
            owner (ComObject): Object that receives the errors of this object.

        Returns:
            int: Interface pointer with a reference for 7-Zip.
        """

        self.__owner = owner
        ComObject.__add_reference(self.address)
        return self.address

    def _on_released(self) -> None:
        """
        Frees the resources after 7-Zip released an object that was handed over.
        """

    def _record_error(self, error: BaseException) -> None:
        """
        Remembers the first error or passes it to the owner.

        Args:
            error (BaseException): Error to remember.
        """

        if self.__owner is not None:
            self.__owner._record_error(error)
        elif self.__error is None:
            self.__error = error

    def raise_if_error(self) -> None:
        """
        Raises the first error that occurred while 7-Zip called this object.

        Raises:
            BaseException: The recorded error, if any.
        """

        error: Optional[BaseException] = self.__error
        self.__error = None
        if error is None:
            return
        try:
            raise error
        finally:
            # The traceback of the error references this frame.
            del error

    @property
    def address(self) -> int:
        """The primary interface pointer."""

        return self.__addresses[0]
