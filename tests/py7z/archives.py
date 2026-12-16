"""
Copyright (c) Modding Forge
"""

import base64
import struct
import zlib

# Both archives were created by the official 7-Zip with the password "RealPw" and contain
# a file "secret.txt" with the content "top secret".
ENCRYPTED_ARCHIVE: bytes = base64.b64decode(
    "N3q8ryccAAQ8ZS8yEAAAAAAAAAByAAAAAAAAADOrW8pWl2BFmOYn/0zotRDjnY47AQQGAAEJEAAHCwEA"
    "AiQG8QcBElMPixXjgKs8fLHZlCwDvNLmfgEAAQAMCgoACAoBq+J/EQAABQEZAwAAABEXAHMAZQBjAHIA"
    "ZQB0AC4AdAB4AHQAAAAZBAAAAAAUCgEAKJvvCoCN3QEVBgEAIAAAAAAA"
)
ENCRYPTED_FILE_LIST_ARCHIVE: bytes = base64.b64decode(
    "N3q8ryccAAQzgzevkAAAAAAAAAAvAAAAAAAAAHDyRdspZRqlPhUzd6yPOiCsgtysxBmHUscxo3ZCdBda"
    "r4c4jBxxy5JYsNXXLx7nF9ByeJlgIREh5C8Ay5ujdkzCpse238l/wJ3Q/IgLTf93E/ZP8sZCbJ8Tf3pq"
    "0lSzYb62dBf8E8+zsSNEpE/n7djsuAEcs8bZapqImVvNxl3jxZ+ghSCy2ks37dm1DwJvgpqiFN0XBhAB"
    "CYCAAAcLAQABJAbxBwESUw9UgjPWXnzPNEwauBMKhFLdDHIKAeK4BeEAAA=="
)


def create_rar4_archive(name: str, content: bytes) -> bytes:
    """
    Creates an uncompressed RAR4 archive with a single file.

    Args:
        name (str): Name of the file.
        content (bytes): Content of the file.

    Returns:
        bytes: The archive.
    """

    def create_block(block_type: int, flags: int, body: bytes) -> bytes:
        header: bytes = struct.pack("<BHH", block_type, flags, 7 + len(body)) + body
        return struct.pack("<H", zlib.crc32(header) & 0xFFFF) + header

    size: int = len(content)
    file_header: bytes = struct.pack(
        "<IIBIIBBHI", size, size, 2, zlib.crc32(content), 0, 20, 0x30, len(name), 0x20
    )
    return (
        b"Rar!\x1a\x07\x00"
        + create_block(0x73, 0, bytes(6))
        + create_block(0x74, 0x8000, file_header + name.encode())
        + content
        + create_block(0x7B, 0x4000, b"")
    )


def create_rar5_archive(name: str, content: bytes) -> bytes:
    """
    Creates an uncompressed RAR5 archive with a single file.

    Args:
        name (str): Name of the file (less than 128 characters).
        content (bytes): Content of the file (less than 128 bytes).

    Returns:
        bytes: The archive.
    """

    def create_block(body: bytes) -> bytes:
        header: bytes = bytes([len(body)]) + body
        return struct.pack("<I", zlib.crc32(header)) + header

    size: int = len(content)
    file_header: bytes = (
        bytes([2, 2, size, 4, size, 0x20])
        + struct.pack("<I", zlib.crc32(content))
        + bytes([0, 0, len(name)])
        + name.encode()
    )
    return (
        b"Rar!\x1a\x07\x01\x00"
        + create_block(bytes([1, 0, 0]))
        + create_block(file_header)
        + content
        + create_block(bytes([5, 0, 0]))
    )
