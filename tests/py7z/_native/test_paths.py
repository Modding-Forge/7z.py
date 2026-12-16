"""
Copyright (c) Modding Forge
"""

import sys
from pathlib import Path, PureWindowsPath

import pytest

from py7z._native.paths import (
    get_extended_path,
    normalize_entry_path,
    resolve_destination,
)
from py7z.exceptions import UnsafePathError


class TestPaths:
    """
    Tests `py7z._native.paths`.
    """

    def test_normalize_entry_path(self) -> None:
        """
        Tests that different spellings of a path are equal.
        """

        # when / then
        for path in ("Data/Sub/File.TXT", r"data\sub\file.txt", "./DATA//Sub/file.txt"):
            assert normalize_entry_path(path) == "data/sub/file.txt"
        assert normalize_entry_path(PureWindowsPath("Data/a")) == "data/a"

    @pytest.mark.parametrize(
        ("entry_path", "expected"),
        [
            ("a/b.txt", "a/b.txt"),
            (r"a\b.txt", "a/b.txt"),
            ("./a//b.txt", "a/b.txt"),
            ("a..b/..c/d...", "a..b/..c/d..."),
            ("", ""),
        ],
    )
    def test_resolve_destination(self, entry_path: str, expected: str) -> None:
        """
        Tests that harmless paths stay inside of the output directory.
        """

        # when / then
        assert resolve_destination(Path("out"), entry_path) == Path("out") / expected

    @pytest.mark.parametrize(
        "entry_path",
        ["..", "../a", r"..\a", "a/../../b", "/a", r"\a", "//server/a", "a/.. /b", "..."],
    )
    def test_resolve_unsafe_destination_raises(self, entry_path: str) -> None:
        """
        Tests that paths outside of the output directory are rejected.
        """

        # when / then
        with pytest.raises(UnsafePathError):
            resolve_destination(Path("out"), entry_path)

    @pytest.mark.skipif(sys.platform != "win32", reason="Only special on Windows")
    @pytest.mark.parametrize("entry_path", ["C:/a", "C:a", "a/b.txt:stream"])
    def test_resolve_windows_specific_destination_raises(self, entry_path: str) -> None:
        """
        Tests that drives and alternate data streams are rejected.
        """

        # when / then
        with pytest.raises(UnsafePathError):
            resolve_destination(Path("out"), entry_path)

    @pytest.mark.skipif(sys.platform != "win32", reason="Only required on Windows")
    def test_get_extended_path(self) -> None:
        """
        Tests that only long paths get the extended-length prefix.
        """

        # given
        long_name: str = "a" * 250

        # when / then
        assert get_extended_path(Path("a.txt")) == Path("a.txt")
        assert str(get_extended_path(Path("C:/") / long_name)) == rf"\\?\C:\{long_name}"
        assert (
            str(get_extended_path(Path("//server/share") / long_name))
            == rf"\\?\UNC\server\share\{long_name}"
        )
