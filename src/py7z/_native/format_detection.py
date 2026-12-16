"""
Copyright (c) Modding Forge
"""

from collections.abc import Sequence
from pathlib import Path

from ..archive_format import ArchiveFormat

_EXECUTABLE_FORMAT: str = "PE"
"""Name of the format that treats a Windows program itself as an archive."""

_SELF_EXTRACTING_FORMATS: tuple[str, ...] = ("7z", "Rar5", "Rar", "zip", "Nsis", "Cab")
"""Names of the formats that are commonly embedded into Windows programs."""


def detect_formats(path: Path, formats: Sequence[ArchiveFormat]) -> list[ArchiveFormat]:
    """
    Determines the formats a file may have from its content and extension.

    Args:
        path (Path): Path to the file.
        formats (Sequence[ArchiveFormat]): Supported formats.

    Returns:
        list[ArchiveFormat]: Possible formats, starting with the most likely one.

    Raises:
        OSError: If the file cannot be read.
    """

    header_size: int = max(
        archive_format.signature_offset + len(signature)
        for archive_format in formats
        for signature in archive_format.signatures
    )
    with path.open("rb") as file:
        header: bytes = file.read(header_size)

    ranked_formats: list[tuple[bool, int, ArchiveFormat]] = []
    for archive_format in formats:
        # A longer signature is less likely to match by accident.
        matched_size: int = max(
            (
                len(signature)
                for signature in archive_format.signatures
                if header.startswith(signature, archive_format.signature_offset)
            ),
            default=0,
        )
        has_extension: bool = archive_format.matches_extension(path.name)
        if matched_size or has_extension:
            # The content is more reliable than the extension, which is often wrong.
            rank: int = matched_size * 2 + has_extension
            ranked_formats.append((bool(matched_size), rank, archive_format))

    ranked_formats.sort(key=lambda item: item[:2], reverse=True)
    result: list[ArchiveFormat] = []
    for _, _, archive_format in ranked_formats:
        if archive_format.name == _EXECUTABLE_FORMAT:
            result.extend(
                embedded_format
                for name in _SELF_EXTRACTING_FORMATS
                for embedded_format in formats
                if embedded_format.name == name
            )
        result.append(archive_format)
    return result
