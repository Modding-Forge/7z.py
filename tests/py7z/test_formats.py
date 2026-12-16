"""
Copyright (c) Modding Forge
"""

import os
import subprocess
import sys
from pathlib import Path

import pytest

from py7z import ArchiveFormat, ArchiveReader, DllLoadError, get_supported_formats


class TestGetSupportedFormats:
    """
    Tests `py7z.formats.get_supported_formats` and the loading of the library.
    """

    def test_common_formats(self) -> None:
        """
        Tests that the common formats are available with their properties.
        """

        # when
        formats: dict[str, ArchiveFormat] = {
            archive_format.name: archive_format
            for archive_format in get_supported_formats()
        }

        # then
        assert {"7z", "zip", "Rar", "Rar5", "tar", "gzip", "Cab"} <= formats.keys()
        assert formats["7z"].is_writable
        assert not formats["Rar5"].is_writable
        assert formats["7z"].signatures == (b"7z\xbc\xaf\x27\x1c",)
        assert len(formats["zip"].signatures) > 1
        assert formats["tar"].signature_offset == 257
        assert formats["gzip"].matches_extension("archive.TGZ")

    def test_missing_library_raises(self, tmp_path: Path) -> None:
        """
        Tests that an invalid path to a library is reported.
        """

        # given
        invalid_path: Path = tmp_path / "invalid.dll"
        invalid_path.write_bytes(b"no library")

        # when / then
        with pytest.raises(DllLoadError, match="not found"):
            get_supported_formats(tmp_path / "missing.dll")
        with pytest.raises(DllLoadError, match="Failed to load"):
            ArchiveReader(tmp_path / "archive.7z", dll_path=invalid_path)

    @pytest.mark.parametrize("platform", ["win32", "macosx-11.0-arm64"])
    def test_unsupported_platform(self, platform: str) -> None:
        """
        Tests that the package can be imported on unsupported platforms and only fails
        when it is used.
        """

        # given
        code: str = (
            "import ctypes, sys, sysconfig\n"
            # Dependencies must not be confused by the simulated platform.
            "from pydantic import BaseModel\n"
            f"sysconfig.get_platform = lambda: {platform!r}\n"
            f"if {platform!r} != 'win32':\n"
            "    sys.platform = 'darwin'\n"
            "    for name in ('WinDLL', 'OleDLL', 'WINFUNCTYPE', 'HRESULT'):\n"
            "        if hasattr(ctypes, name):\n"
            "            delattr(ctypes, name)\n"
            "import py7z\n"
            "try:\n"
            "    py7z.get_supported_formats()\n"
            "except py7z.DllLoadError as ex:\n"
            "    print(ex)\n"
        )

        # when
        result: subprocess.CompletedProcess[str] = subprocess.run(
            [sys.executable, "-c", code],
            capture_output=True,
            text=True,
            check=False,
            env={**os.environ, "PYTHONPATH": os.pathsep.join(sys.path)},
        )

        # then
        assert result.returncode == 0, result.stderr
        assert platform in result.stdout
