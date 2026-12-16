"""
Copyright (c) Modding Forge
"""


class SevenZipError(Exception):
    """
    Base class of all exceptions that are specific to py7z.
    """


class DllLoadError(SevenZipError):
    """
    Raised when the 7-Zip library cannot be loaded.
    """


class HResultError(SevenZipError):
    """
    Raised when 7-Zip reports an error that has no more specific exception.
    """

    hresult: int
    """The unsigned error code."""

    def __init__(self, hresult: int, message: str = "") -> None:
        """
        Args:
            hresult (int): Error code.
            message (str, optional): Description. Defaults to the error code.
        """

        self.hresult = hresult
        super().__init__(message or f"HRESULT 0x{hresult & 0xFFFFFFFF:08X}")


class ArchiveOpenError(SevenZipError):
    """
    Raised when an archive is corrupt.
    """


class ArchiveFormatError(ArchiveOpenError):
    """
    Raised when a file is not an archive or its format is not supported.
    """


class EntryNotFoundError(SevenZipError, LookupError):
    """
    Raised when an archive does not contain the requested entry.
    """


class UnsafePathError(SevenZipError):
    """
    Raised when an entry would be extracted outside of the output directory.
    """


class PasswordRequiredError(SevenZipError):
    """
    Raised when a password is required but not provided.
    """


class WrongPasswordError(SevenZipError):
    """
    Raised when the provided password is wrong.

    Most formats cannot tell a wrong password from corrupt encrypted data.
    """


class ExtractionError(SevenZipError):
    """
    Raised when the content of an entry is not valid.
    """

    operation_result: int
    """The result code reported by 7-Zip."""

    def __init__(self, operation_result: int, message: str = "") -> None:
        """
        Args:
            operation_result (int): Result code reported by 7-Zip.
            message (str, optional): Description. Defaults to the result code.
        """

        self.operation_result = operation_result
        super().__init__(message or f"Extraction failed (result={operation_result})")
