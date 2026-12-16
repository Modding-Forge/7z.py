"""
Copyright (c) Modding Forge
"""

import datetime
import os
import shutil
import sys
import zipfile
from pathlib import Path
from typing import Any

import pytest

from py7z import (
    ArchiveEntry,
    ArchiveEntryInput,
    ArchiveFormatError,
    ArchiveReader,
    ArchiveWriter,
    HResultError,
    PasswordRequiredError,
    ProgressInfo,
    PropertyId,
    WrongPasswordError,
)

FILE_COUNT: int = 9000
"""More files than the 8192 that a process can open at once on Windows."""


class TestArchiveWriter:
    """
    Tests `py7z.writer.ArchiveWriter`.
    """

    @pytest.mark.parametrize("extension", ["7z", "zip", "tar", "wim", "gz", "bz2", "xz"])
    def test_supported_formats(self, tmp_path: Path, extension: str) -> None:
        """
        Tests that archives of all writable formats can be created.
        """

        # given
        (tmp_path / "data.txt").write_bytes(b"content")
        path: Path = tmp_path / f"data.txt.{extension}"

        # when
        with ArchiveWriter(path) as writer:
            writer.add_file(tmp_path / "data.txt")

        # then
        with ArchiveReader(path) as reader:
            assert reader.extract_entry("data.txt") == b"content"

    def test_format_selection(self, tmp_path: Path) -> None:
        """
        Tests the format for explicit names, unknown extensions and read-only formats.
        """

        # given
        paths: dict[Path, str | None] = {
            tmp_path / "a.fomod": "zip",
            tmp_path / "b.fomod": None,
        }

        # when
        names: list[str] = []
        for path, name in paths.items():
            with ArchiveWriter(path, archive_format=name) as writer:
                writer.add_bytes(b"content", "data.txt")
            with ArchiveReader(path) as reader:
                names.append(reader.archive_format.name)

        # then
        assert names == ["zip", "7z"]
        with pytest.raises(ArchiveFormatError, match="cannot be created"):
            ArchiveWriter(tmp_path / "c.rar")

    def test_add_entries(self, tmp_path: Path) -> None:
        """
        Tests all ways to add entries.
        """

        # given
        source_dir: Path = tmp_path / "source"
        (source_dir / "sub").mkdir(parents=True)
        (source_dir / "a.txt").write_bytes(b"a")
        (source_dir / "sub" / "b.txt").write_bytes(b"b")
        path: Path = tmp_path / "archive.zip"

        # when
        with ArchiveWriter(path) as writer:
            writer.add_file(source_dir / "a.txt")
            writer.add_file(source_dir / "a.txt", "renamed/ä.txt")
            writer.add_directory(source_dir)
            writer.add_directory(source_dir, base=source_dir / "sub", recursive=False)
            writer.add_bytes(b"", "empty.txt")
            writer.add_entry(ArchiveEntryInput.from_bytes(b"entry", "entry.txt"))

        # then
        with zipfile.ZipFile(path) as file:
            contents: dict[str, bytes] = {
                info.filename: file.read(info)
                for info in file.infolist()
                if not info.is_dir()
            }
            assert "source/sub/" in file.namelist()
        assert contents == {
            "a.txt": b"a",
            "renamed/ä.txt": b"a",
            "source/a.txt": b"a",
            "source/sub/b.txt": b"b",
            "empty.txt": b"",
            "entry.txt": b"entry",
        }

    def test_write_exceeds_open_file_limit(self, tmp_path: Path) -> None:
        """
        Tests that more files can be added than a process can open at once, and that they
        are not locked afterwards.
        """

        # given
        source_dir: Path = tmp_path / "source"
        source_dir.mkdir()
        for index in range(FILE_COUNT):
            (source_dir / f"{index}.txt").write_bytes(b"content")
        path: Path = tmp_path / "many.7z"

        # when
        with ArchiveWriter(path, compression_level=0) as writer:
            writer.add_directory(source_dir)

        # then
        shutil.rmtree(source_dir)
        with ArchiveReader(path) as reader:
            sizes: list[int] = [entry.size for entry in reader.entries()]
        assert sizes == [len(b"content")] * FILE_COUNT

    @pytest.mark.parametrize("extension", ["7z", "zip"])
    def test_password(self, tmp_path: Path, extension: str) -> None:
        """
        Tests that an encrypted archive can only be extracted with its password.
        """

        # given
        path: Path = tmp_path / f"encrypted.{extension}"

        # when
        with ArchiveWriter(path, password="correct") as writer:
            writer.add_bytes(b"top secret" * 100, "secret.txt")

        # then
        assert b"top secret" not in path.read_bytes()
        for wrong_password in ("", "wrong"):
            with (
                ArchiveReader(path, password=wrong_password) as reader,
                pytest.raises(WrongPasswordError),
            ):
                reader.extract_entry(0)
        with ArchiveReader(path, password="correct") as reader:
            entry: ArchiveEntry = reader.get_entry(0)
            assert entry.encrypted
            assert "AES" in str(entry.method)
            assert reader.extract_entry(0) == b"top secret" * 100

    def test_encrypted_file_names(self, tmp_path: Path) -> None:
        """
        Tests that the list of entries can be encrypted.
        """

        # given
        path: Path = tmp_path / "encrypted.7z"

        # when
        with ArchiveWriter(path, password="pässword", encrypt_file_names=True) as writer:
            writer.add_bytes(b"content", "secret.txt")

        # then
        with pytest.raises(PasswordRequiredError):
            ArchiveReader(path)
        with ArchiveReader(path, password="pässword") as reader:
            assert reader.get_entry(0).path == "secret.txt"

    @pytest.mark.parametrize(
        ("name", "settings"),
        [
            ("a.tar", {"password": "password"}),
            ("a.zip", {"password": "password", "encrypt_file_names": True}),
            ("a.7z", {"encrypt_file_names": True}),
        ],
    )
    def test_unsupported_encryption_raises(
        self, tmp_path: Path, name: str, settings: dict[str, Any]
    ) -> None:
        """
        Tests that encryption settings without effect are not ignored.
        """

        # when / then
        with pytest.raises(ValueError, match="password"):
            ArchiveWriter(tmp_path / name, **settings)

    @pytest.mark.parametrize("solid", [True, False])
    def test_solid(self, tmp_path: Path, solid: bool) -> None:
        """
        Tests that files are only compressed together if requested.
        """

        # given
        path: Path = tmp_path / "archive.7z"

        # when
        with ArchiveWriter(path, solid=solid) as writer:
            writer.add_bytes(b"a" * 100, "a.txt")
            writer.add_bytes(b"b" * 100, "b.txt")

        # then
        with ArchiveReader(path) as reader:
            assert reader.get_archive_property(PropertyId.SOLID) is solid

    @pytest.mark.parametrize(
        ("extension", "method"), [("7z", "PPMd"), ("7z", "BZip2"), ("zip", "LZMA")]
    )
    def test_compression_settings(
        self, tmp_path: Path, extension: str, method: str
    ) -> None:
        """
        Tests that the level and the method are applied.
        """

        # given
        sizes: list[int] = []
        for level in (0, 9):
            path: Path = tmp_path / f"{level}.{extension}"

            # when
            with ArchiveWriter(path, compression_level=level) as writer:
                writer.add_bytes(b"content" * 1000, "data.txt")
            sizes.append(path.stat().st_size)
        with ArchiveWriter(path, compression_method=method) as writer:
            writer.add_bytes(b"content" * 1000, "data.txt")

        # then
        assert sizes[0] > 7000 > sizes[1]
        with ArchiveReader(path) as reader:
            assert method.lower() in str(reader.get_entry(0).method).lower()

    def test_unknown_compression_method_raises(self, tmp_path: Path) -> None:
        """
        Tests that an invalid setting is reported and no archive is created.
        """

        # given
        path: Path = tmp_path / "archive.7z"
        writer = ArchiveWriter(path, compression_method="Unknown")
        writer.add_bytes(b"content", "data.txt")

        # when / then
        with pytest.raises(HResultError):
            writer.write()
        assert not list(tmp_path.iterdir())

    def test_missing_source_file_raises(self, tmp_path: Path) -> None:
        """
        Tests that a missing source file is not silently left out and that an existing
        archive is kept.
        """

        # given
        source: Path = tmp_path / "source.txt"
        source.write_bytes(b"content")
        path: Path = tmp_path / "archive.7z"
        path.write_bytes(b"existing")
        writer = ArchiveWriter(path)
        writer.add_file(source)
        source.unlink()

        # when / then
        with pytest.raises(FileNotFoundError):
            writer.write()
        assert path.read_bytes() == b"existing"
        assert list(tmp_path.iterdir()) == [path]
        with pytest.raises(FileNotFoundError):
            writer.add_file(source)
        with pytest.raises(NotADirectoryError):
            writer.add_directory(source)

    def test_exception_in_with_block_keeps_archive(self, tmp_path: Path) -> None:
        """
        Tests that an existing archive is kept if the with-block fails.
        """

        # given
        path: Path = tmp_path / "archive.7z"
        path.write_bytes(b"existing")

        # when
        with pytest.raises(RuntimeError), ArchiveWriter(path):
            raise RuntimeError

        # then
        assert path.read_bytes() == b"existing"

    def test_explicit_write(self, tmp_path: Path) -> None:
        """
        Tests that the archive is not written again at the end of the with-block.
        """

        # given
        path: Path = tmp_path / "new" / "archive.7z"

        # when
        with ArchiveWriter(path) as writer:
            writer.add_bytes(b"content", "data.txt")
            writer.write()
            path.unlink()

        # then
        assert not path.exists()

    def test_progress(self, tmp_path: Path) -> None:
        """
        Tests that the reported progress is plausible.
        """

        # given
        calls: list[ProgressInfo] = []
        writer = ArchiveWriter(tmp_path / "archive.7z")
        for index in range(3):
            writer.add_bytes(os.urandom(100_000), f"{index}.bin")

        # when
        writer.write(lambda info: calls.append(info.model_copy()))

        # then
        assert calls[-1].completed_files == calls[-1].total_files == 3
        assert calls[-1].completed_bytes == calls[-1].total_bytes == 300_000
        assert calls[-1].is_compressing
        assert {info.current_file for info in calls} >= {"0.bin", "2.bin"}

    def test_progress_callback_aborts_writing(self, tmp_path: Path) -> None:
        """
        Tests that an exception of the callback reaches the caller.
        """

        # given
        writer = ArchiveWriter(tmp_path / "archive.7z")
        writer.add_bytes(b"content", "data.txt")

        def cancel(_: ProgressInfo) -> None:
            raise InterruptedError("cancelled")

        # when / then
        with pytest.raises(InterruptedError, match="cancelled"):
            writer.write(cancel)
        assert not list(tmp_path.iterdir())

    def test_entries_as_progress_callback_raise(self, tmp_path: Path) -> None:
        """
        Tests that passing entries to `write()` does not create an empty archive.
        """

        # given
        entries: Any = []

        # when / then
        with pytest.raises(TypeError):
            ArchiveWriter(tmp_path / "archive.7z").write(entries)
        assert not list(tmp_path.iterdir())

    @pytest.mark.parametrize("extension", ["7z", "zip", "tar"])
    def test_modification_time(self, tmp_path: Path, extension: str) -> None:
        """
        Tests that modification times are stored and restored.
        """

        # given
        timestamp: int = 1_577_934_246
        source: Path = tmp_path / "old.txt"
        source.write_bytes(b"content")
        os.utime(source, (timestamp, timestamp))
        path: Path = tmp_path / f"archive.{extension}"

        # when
        with ArchiveWriter(path) as writer:
            writer.add_file(source)
            writer.add_bytes(
                b"content",
                "bytes.txt",
                datetime.datetime.fromtimestamp(timestamp, datetime.UTC),
            )
        with ArchiveReader(path) as reader:
            reader.extract_all(tmp_path / "output")
            timestamps: set[float | None] = {
                entry.modified_timestamp for entry in reader.entries()
            }

        # then
        assert timestamps == {timestamp}
        for name in ("old.txt", "bytes.txt"):
            assert (tmp_path / "output" / name).stat().st_mtime == timestamp

    @pytest.mark.skipif(sys.platform == "win32", reason="Windows has no POSIX modes")
    @pytest.mark.parametrize("extension", ["7z", "zip", "tar"])
    def test_executable_files(self, tmp_path: Path, extension: str) -> None:
        """
        Tests that files stay executable.
        """

        # given
        for name, mode in (("script.sh", 0o755), ("data.txt", 0o644)):
            (tmp_path / name).write_bytes(b"content")
            (tmp_path / name).chmod(mode)
        path: Path = tmp_path / f"archive.{extension}"

        # when
        with ArchiveWriter(path) as writer:
            writer.add_file(tmp_path / "script.sh")
            writer.add_file(tmp_path / "data.txt")
        with ArchiveReader(path) as reader:
            reader.extract_all(tmp_path / "output")

        # then
        assert (tmp_path / "output" / "script.sh").stat().st_mode & 0o111
        assert not (tmp_path / "output" / "data.txt").stat().st_mode & 0o111
