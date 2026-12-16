"""
Copyright (c) Modding Forge
"""

from typing import Any

from pydantic import BaseModel

from .guid import Guid


class ComInterface(BaseModel, frozen=True, arbitrary_types_allowed=True):
    """
    Describes a COM interface that is implemented in Python.
    """

    interface_ids: tuple[Guid, ...]
    """The IDs of the interface and the interfaces it extends."""

    methods: tuple[tuple[str, Any], ...]
    """The method names and function types in vtable order without `IUnknown`."""
