"""
Copyright (c) Modding Forge
"""

from enum import IntEnum


class OperationResult(IntEnum):
    """
    Results that 7-Zip reports after extracting an entry.
    """

    SUCCESS = 0
    UNSUPPORTED_METHOD = 1
    DATA_ERROR = 2
    CRC_ERROR = 3
    UNAVAILABLE = 4
    UNEXPECTED_END = 5
    DATA_AFTER_END = 6
    IS_NOT_ARCHIVE = 7
    HEADERS_ERROR = 8
    WRONG_PASSWORD = 9

    @staticmethod
    def get_description(code: int) -> str:
        """
        Describes a result for error messages.

        Args:
            code (int): Result code, which may be unknown.

        Returns:
            str: Description, e.g. `crc error`.
        """

        try:
            return OperationResult(code).name.lower().replace("_", " ")
        except ValueError:
            return f"unknown error {code}"
