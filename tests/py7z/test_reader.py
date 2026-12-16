"""
Copyright (c) Modding Forge
"""

import bz2
import gzip
import io
import lzma
import os
import sys
import tarfile
import threading
import zipfile
from pathlib import Path, PureWindowsPath

import pytest

from py7z import (
    ArchiveEntry,
    ArchiveFormatError,
    ArchiveOpenError,
    ArchiveReader,
    ArchiveWriter,
    EntryNotFoundError,
    ExtractionError,
    PasswordRequiredError,
    ProgressInfo,
    UnsafePathError,
    WrongPasswordError,
)

from .archives import (
    ENCRYPTED_ARCHIVE,
    ENCRYPTED_FILE_LIST_ARCHIVE,
    create_rar4_archive,
    create_rar5_archive,
)

FILES: dict[str, bytes] = {
    "root.txt": b"root",
    "Data/a.bin": os.urandom(50_000),
    "Data/b.txt": b"b" * 20_000,
    "Data/Sub/c.txt": b"c",
    "Data/Sub/empty.txt": b"",
}
"""Content of the archive that is created by the `archive` fixture."""

LARGE_FILE_SIZE: int = 20 * 1024 * 1024
"""Size that exceeds all internal buffers."""

FILE_COUNT: int = 9000
"""More files than the 8192 that a process can open at once on Windows."""


@pytest.fixture
def archive(tmp_path: Path) -> Path:
    """
    Creates a solid 7z archive with several files and an empty directory.

    Args:
        tmp_path (Path): Temporary directory.

    Returns:
        Path: Path to the archive.
    """

    source_dir: Path = tmp_path / "source"
    (source_dir / "Data" / "Empty").mkdir(parents=True)
    for name, content in FILES.items():
        (source_dir / name).parent.mkdir(parents=True, exist_ok=True)
        (source_dir / name).write_bytes(content)

    path: Path = tmp_path / "archive.7z"
    with ArchiveWriter(path) as writer:
        writer.add_directory(source_dir, base=source_dir)
    return path


@pytest.fixture
def corrupt_archive(tmp_path: Path) -> Path:
    """
    Creates a zip archive with a corrupt file between two valid ones.

    Args:
        tmp_path (Path): Temporary directory.

    Returns:
        Path: Path to the archive.
    """

    path: Path = tmp_path / "corrupt.zip"
    with zipfile.ZipFile(path, "w") as file:
        file.writestr("first.txt", "first")
        file.writestr("corrupt.txt", "original")
        file.writestr("last.txt", "last")
    path.write_bytes(path.read_bytes().replace(b"original", b"modified"))
    return path


def read_files(directory: Path) -> dict[str, bytes]:
    """
    Reads all files of a directory.

    Args:
        directory (Path): Directory to read.

    Returns:
        dict[str, bytes]: Content by relative path.
    """

    return {
        path.relative_to(directory).as_posix(): path.read_bytes()
        for path in directory.rglob("*")
        if path.is_file()
    }


class TestArchiveReader:
    """
    Tests `py7z.reader.ArchiveReader`.
    """

    def test_entries(self, archive: Path) -> None:
        """
        Tests the metadata of the entries.
        """

        # when
        with ArchiveReader(archive) as reader:
            entries: dict[str, ArchiveEntry] = {
                entry.path.replace("\\", "/"): entry for entry in reader.entries()
            }
            count: int = reader.count()

        # then
        assert count == len(entries) == len(FILES) + 3
        assert entries["Data"].is_directory
        assert entries["Data/Empty"].is_directory
        for name, content in FILES.items():
            assert not entries[name].is_directory
            assert entries[name].size == len(content)

    def test_extract_all(self, archive: Path, tmp_path: Path) -> None:
        """
        Tests that all files and empty directories are extracted.
        """

        # given
        output_dir: Path = tmp_path / "new" / "output"

        # when
        with ArchiveReader(archive) as reader:
            reader.extract_all(output_dir)

        # then
        assert read_files(output_dir) == FILES
        assert (output_dir / "Data" / "Empty").is_dir()

    def test_extract_all_exceeds_open_file_limit(self, tmp_path: Path) -> None:
        """
        Tests that an archive may contain more files than a process can open at once.
        """

        # given
        path: Path = tmp_path / "many.zip"
        with zipfile.ZipFile(path, "w") as file:
            for index in range(FILE_COUNT):
                file.writestr(f"{index}.txt", str(index))

        # when
        with ArchiveReader(path) as reader:
            reader.extract_all(tmp_path / "output")

        # then
        assert len(list((tmp_path / "output").iterdir())) == FILE_COUNT

    @pytest.mark.parametrize("overwrite", [True, False])
    def test_overwrite(self, archive: Path, tmp_path: Path, overwrite: bool) -> None:
        """
        Tests that existing files are only replaced if requested.
        """

        # given
        output_dir: Path = tmp_path / "output"
        output_dir.mkdir()
        (output_dir / "root.txt").write_bytes(b"existing")

        # when
        with ArchiveReader(archive) as reader:
            reader.extract_all(output_dir, overwrite=overwrite)

        # then
        expected: bytes = FILES["root.txt"] if overwrite else b"existing"
        assert read_files(output_dir) == {**FILES, "root.txt": expected}

    def test_overwrite_keeps_hard_links(self, archive: Path, tmp_path: Path) -> None:
        """
        Tests that replacing a file does not change other hard links to it.
        """

        # given
        output_dir: Path = tmp_path / "output"
        output_dir.mkdir()
        original: Path = tmp_path / "original.txt"
        original.write_bytes(b"original")
        os.link(original, output_dir / "root.txt")

        # when
        with ArchiveReader(archive) as reader:
            reader.extract_all(output_dir)

        # then
        assert original.read_bytes() == b"original"
        assert (output_dir / "root.txt").read_bytes() == FILES["root.txt"]

    def test_extract_files(self, archive: Path, tmp_path: Path) -> None:
        """
        Tests that only the selected entries are extracted, regardless of their order and
        the kind of selection.
        """

        # given
        calls: list[ProgressInfo] = []

        # when
        with ArchiveReader(archive) as reader:
            index: int = reader.get_entry("root.txt").index
            reader.extract_files(
                [
                    r"data\sub\C.TXT",
                    index,
                    reader.get_entry("Data/b.txt"),
                    PureWindowsPath("Data/b.txt"),
                ],
                tmp_path / "output",
                progress_cb=lambda info: calls.append(info.model_copy()),
            )

        # then
        assert read_files(tmp_path / "output") == {
            name: FILES[name] for name in ("root.txt", "Data/b.txt", "Data/Sub/c.txt")
        }
        assert calls[-1].completed_files == calls[-1].total_files == 3

    def test_extract_files_flat(self, archive: Path, tmp_path: Path) -> None:
        """
        Tests that files can be extracted without their directories.
        """

        # when
        with ArchiveReader(archive) as reader:
            reader.extract_files(
                ["Data", "Data/b.txt", "Data/Sub/c.txt"],
                tmp_path / "output",
                full_paths=False,
            )

        # then
        assert read_files(tmp_path / "output") == {
            "b.txt": FILES["Data/b.txt"],
            "c.txt": FILES["Data/Sub/c.txt"],
        }

    def test_extract_files_flat_name_conflict_raises(self, tmp_path: Path) -> None:
        """
        Tests that files with the same name do not silently replace each other.
        """

        # given
        path: Path = tmp_path / "archive.zip"
        with zipfile.ZipFile(path, "w") as file:
            file.writestr("a/Same.txt", "a")
            file.writestr("b/same.txt", "b")

        # when / then
        with ArchiveReader(path) as reader, pytest.raises(ValueError, match=r"same\.txt"):
            reader.extract_files([0, 1], tmp_path / "output", full_paths=False)

    def test_extract_nothing(self, archive: Path, tmp_path: Path) -> None:
        """
        Tests that an empty selection does not extract everything.
        """

        # when
        with ArchiveReader(archive) as reader:
            reader.extract_files([], tmp_path / "output")

        # then
        assert not list((tmp_path / "output").iterdir())

    def test_extract_to(self, archive: Path, tmp_path: Path) -> None:
        """
        Tests that entries can be extracted to individual paths.
        """

        # when
        with ArchiveReader(archive) as reader:
            reader.extract_to(
                {
                    "Data/b.txt": tmp_path / "x" / "renamed.txt",
                    "root.txt": tmp_path / "y.txt",
                }
            )

        # then
        assert (tmp_path / "x" / "renamed.txt").read_bytes() == FILES["Data/b.txt"]
        assert (tmp_path / "y.txt").read_bytes() == FILES["root.txt"]

    def test_extract_to_streams(self, archive: Path) -> None:
        """
        Tests that entries can be written to any file and skipped.
        """

        # given
        buffers: dict[str, io.BytesIO] = {}

        def create_buffer(entry: ArchiveEntry) -> io.BytesIO | None:
            if entry.suffix != ".txt":
                return None
            return buffers.setdefault(entry.path.replace("\\", "/"), io.BytesIO())

        # when
        with ArchiveReader(archive) as reader:
            reader.extract_to_streams(create_buffer)

        # then
        assert {name: buffer.getvalue() for name, buffer in buffers.items()} == {
            name: content for name, content in FILES.items() if name.endswith(".txt")
        }

    def test_extract_entry(self, archive: Path, tmp_path: Path) -> None:
        """
        Tests that an entry can be extracted to the memory and to a directory.
        """

        # when
        with ArchiveReader(archive) as reader:
            content: bytes = reader.extract_entry("Data/a.bin")
            same_content: bytes = reader.extract_entry("Data/a.bin", tmp_path / "output")
            directory_content: bytes = reader.extract_entry("Data")

        # then
        assert content == same_content == FILES["Data/a.bin"]
        assert directory_content == b""
        assert read_files(tmp_path / "output") == {"Data/a.bin": content}

    def test_open(self, archive: Path) -> None:
        """
        Tests that an opened entry supports seeking and outlives the reader.
        """

        # when
        with ArchiveReader(archive) as reader:
            file = reader.open("Data/a.bin")
            with pytest.raises(IsADirectoryError):
                reader.open("Data")

        # then
        with file:
            file.seek(40_000)
            assert file.read() == FILES["Data/a.bin"][40_000:]
            file.seek(0)
            assert file.read(10) == FILES["Data/a.bin"][:10]

    def test_iter_streams(self, archive: Path) -> None:
        """
        Tests that all files can be read in a single pass.
        """

        # when
        with ArchiveReader(archive) as reader:
            contents: dict[str, bytes] = {
                entry.path.replace("\\", "/"): stream.read()
                for entry, stream in reader.iter_streams()
            }

        # then
        assert contents == FILES

    def test_iter_streams_with_selection(self, archive: Path) -> None:
        """
        Tests that entries can be selected, read partially and skipped.
        """

        # when
        with ArchiveReader(archive) as reader:
            parts: list[bytes] = []
            for entry, stream in reader.iter_streams(["Data/a.bin", "Data/b.txt"]):
                if entry.name == "b.txt":
                    parts.append(stream.read(5))

        # then
        assert parts == [b"bbbbb"]

    def test_iter_streams_with_large_files(self, tmp_path: Path) -> None:
        """
        Tests that files larger than the buffer can be read, skipped and aborted.
        """

        # given
        content: bytes = os.urandom(1024 * 1024) * (LARGE_FILE_SIZE // (1024 * 1024))
        path: Path = tmp_path / "large.7z"
        with ArchiveWriter(path, compression_level=0) as writer:
            for index in range(3):
                writer.add_bytes(content, f"{index}.bin")

        # when
        with ArchiveReader(path) as reader:
            sizes: list[int] = []
            for entry, stream in reader.iter_streams():
                if entry.index != 1:
                    while chunk := stream.read(1_000_003):
                        sizes.append(len(chunk))
            first_bytes: list[bytes] = []
            for _, stream in reader.iter_streams():
                first_bytes.append(stream.read(1))
                break
            is_equal: bool = reader.extract_entry(2) == content

        # then
        assert sum(sizes) == 2 * len(content)
        assert first_bytes == [content[:1]]
        assert is_equal

    def test_iter_streams_blocks_other_operations(self, archive: Path) -> None:
        """
        Tests that using the archive during the iteration raises instead of blocking
        forever, and that closing it ends the iteration.
        """

        # given
        reader = ArchiveReader(archive)
        iterator = reader.iter_streams()
        _, stream = next(iterator)

        # when / then
        assert reader.find("root.txt") is not None
        with pytest.raises(RuntimeError):
            reader.extract_entry("root.txt")
        reader.close()
        with pytest.raises(ValueError, match="closed"):
            next(iterator)
        assert stream.closed
        archive.unlink()

    def test_iter_streams_with_corrupt_entry(self, corrupt_archive: Path) -> None:
        """
        Tests that the corrupt entry raises an exception and the other ones are provided.
        """

        # given
        contents: list[bytes] = []
        errors: list[ExtractionError] = []

        # when
        with ArchiveReader(corrupt_archive) as reader:
            for _, stream in reader.iter_streams():
                try:
                    contents.append(stream.read())
                except ExtractionError as ex:
                    errors.append(ex)

        # then
        assert contents == [b"first", b"last"]
        assert len(errors) == 1

    def test_iter_streams_reports_unread_corrupt_entry(
        self, corrupt_archive: Path
    ) -> None:
        """
        Tests that a corrupt entry is reported at the end if it was not read.
        """

        # when / then
        with ArchiveReader(corrupt_archive) as reader, pytest.raises(ExtractionError):
            for _ in reader.iter_streams():
                pass

    def test_find(self, archive: Path) -> None:
        """
        Tests that paths are found regardless of case and separators.
        """

        # when / then
        with ArchiveReader(archive) as reader:
            entry: ArchiveEntry = reader.get_entry("Data/Sub/c.txt")
            assert reader.find("DATA\\sub/C.txt") is entry
            assert reader.find("./Data/Sub//c.txt") is entry
            assert reader.find("missing.txt") is None

    @pytest.mark.parametrize("selector", ["missing.txt", -1, 100])
    def test_unknown_entry_raises(self, archive: Path, selector: str | int) -> None:
        """
        Tests that unknown paths and indices are not passed to 7-Zip.
        """

        # when / then
        with ArchiveReader(archive) as reader, pytest.raises(EntryNotFoundError):
            reader.get_entry(selector)

    def test_entry_of_other_archive_raises(self, archive: Path, tmp_path: Path) -> None:
        """
        Tests that an entry cannot be used with another archive by mistake.
        """

        # given
        other_path: Path = tmp_path / "other.7z"
        with ArchiveWriter(other_path) as writer:
            writer.add_bytes(b"other", "other.txt")
        with ArchiveReader(other_path) as reader:
            entry: ArchiveEntry = reader.get_entry(0)

        # when / then
        with ArchiveReader(archive) as reader, pytest.raises(EntryNotFoundError):
            reader.extract_entry(entry)

    def test_test(self, archive: Path, corrupt_archive: Path) -> None:
        """
        Tests that corrupt archives are recognized without extracting them.
        """

        # when / then
        with ArchiveReader(archive) as reader:
            reader.test()
        with (
            ArchiveReader(corrupt_archive) as reader,
            pytest.raises(ExtractionError, match=r"corrupt\.txt"),
        ):
            reader.test()

    def test_corrupt_entry(self, corrupt_archive: Path, tmp_path: Path) -> None:
        """
        Tests that the other files are extracted and the corrupt one is deleted.
        """

        # when
        with (
            ArchiveReader(corrupt_archive) as reader,
            pytest.raises(ExtractionError, match=r"corrupt\.txt"),
        ):
            reader.extract_all(tmp_path / "output")

        # then
        assert read_files(tmp_path / "output") == {
            "first.txt": b"first",
            "last.txt": b"last",
        }

    def test_decrypts_archive_created_by_7zip(self, tmp_path: Path) -> None:
        """
        Tests that the password is passed to 7-Zip correctly. An archive written by py7z
        itself would not reveal a password that is ignored on both sides.
        """

        # given
        path: Path = tmp_path / "encrypted.7z"
        path.write_bytes(ENCRYPTED_ARCHIVE)

        # when / then
        with ArchiveReader(path, password="RealPw") as reader:
            assert reader.get_entry(0).encrypted
            assert reader.extract_entry(0) == b"top secret"
        with (
            ArchiveReader(path, password="wrong") as reader,
            pytest.raises(WrongPasswordError),
        ):
            reader.extract_entry(0)
        with ArchiveReader(path) as reader, pytest.raises(PasswordRequiredError):
            reader.extract_entry(0)

    def test_encrypted_file_list(self, tmp_path: Path) -> None:
        """
        Tests that archives with an encrypted file list need the correct password.
        """

        # given
        path: Path = tmp_path / "encrypted.7z"
        path.write_bytes(ENCRYPTED_FILE_LIST_ARCHIVE)

        # when / then
        with pytest.raises(PasswordRequiredError):
            ArchiveReader(path)
        with pytest.raises(WrongPasswordError):
            ArchiveReader(path, password="wrong")
        with ArchiveReader(path, password="RealPw") as reader:
            assert reader.extract_entry("secret.txt") == b"top secret"

    @pytest.mark.parametrize("extension", ["original", "zip", "unknown"])
    @pytest.mark.parametrize(
        ("format_name", "original_extension", "content"),
        [
            ("gzip", "gz", gzip.compress(b"content")),
            ("bzip2", "bz2", bz2.compress(b"content")),
            ("xz", "xz", lzma.compress(b"content")),
            ("Rar", "rar", create_rar4_archive("data.txt", b"content")),
            ("Rar5", "rar", create_rar5_archive("data.txt", b"content")),
        ],
    )
    def test_format_detection(
        self,
        tmp_path: Path,
        format_name: str,
        original_extension: str,
        content: bytes,
        extension: str,
    ) -> None:
        """
        Tests that formats are recognized by their content despite a wrong extension.
        """

        # given
        if extension == "original":
            extension = original_extension
        path: Path = tmp_path / f"data.txt.{extension}"
        path.write_bytes(content)

        # when
        with ArchiveReader(path) as reader:
            reader.extract_all(tmp_path / "output")
            detected_name: str = reader.archive_format.name

        # then
        assert detected_name == format_name
        assert read_files(tmp_path / "output") == {"data.txt": b"content"}

    def test_format_without_signature(self, tmp_path: Path) -> None:
        """
        Tests that formats without a signature are recognized by their extension.
        """

        # given
        path: Path = tmp_path / "data.txt.lzma"
        path.write_bytes(lzma.compress(b"content", format=lzma.FORMAT_ALONE))

        # when / then
        with ArchiveReader(path) as reader:
            assert reader.archive_format.name == "lzma"
            assert reader.extract_entry("data.txt") == b"content"

    def test_explicit_format(self, tmp_path: Path) -> None:
        """
        Tests that the format can be specified.
        """

        # given
        path: Path = tmp_path / "archive.bin"
        with zipfile.ZipFile(path, "w") as file:
            file.writestr("data.txt", "content")

        # when / then
        with ArchiveReader(path, archive_format="ZIP") as reader:
            assert reader.count() == 1
        with pytest.raises(ArchiveFormatError):
            ArchiveReader(path, archive_format="7z")
        with pytest.raises(ArchiveFormatError, match="Unknown"):
            ArchiveReader(path, archive_format="unknown")

    def test_self_extracting_archive(self, archive: Path, tmp_path: Path) -> None:
        """
        Tests that the archive is found in a Windows program instead of its sections.
        """

        # given
        path: Path = tmp_path / "setup.exe"
        path.write_bytes(b"MZ" + bytes(100_000) + archive.read_bytes())

        # when / then
        with ArchiveReader(path) as reader:
            assert reader.archive_format.name == "7z"
            assert reader.extract_entry("root.txt") == FILES["root.txt"]

    def test_tar_archive(self, tmp_path: Path) -> None:
        """
        Tests that tar archives provide the POSIX mode and symbolic links.
        """

        # given
        path: Path = tmp_path / "archive.tar"
        with tarfile.open(path, "w") as file:
            script = tarfile.TarInfo("folder/script.sh")
            script.size = 7
            script.mode = 0o755
            file.addfile(script, io.BytesIO(b"content"))
            link = tarfile.TarInfo("link")
            link.type = tarfile.SYMTYPE
            link.linkname = "/etc/passwd"
            file.addfile(link)

        # when
        with ArchiveReader(path) as reader:
            script_entry: ArchiveEntry = reader.get_entry("folder/script.sh")
            link_entry: ArchiveEntry = reader.get_entry("link")
            reader.extract_all(tmp_path / "output")

        # then
        assert script_entry.is_executable
        assert not script_entry.is_symlink
        assert link_entry.is_symlink
        assert link_entry.symlink_target == "/etc/passwd"
        assert not (tmp_path / "output" / "link").is_symlink()
        script_path: Path = tmp_path / "output" / "folder" / "script.sh"
        assert script_path.read_bytes() == b"content"
        if sys.platform != "win32":
            assert script_path.stat().st_mode & 0o111

    @pytest.mark.parametrize("extension", ["7z", "zip", "rar", "exe", "unknown"])
    @pytest.mark.parametrize("content", [b"", b"this is no archive" * 50])
    def test_invalid_archive_raises(
        self, tmp_path: Path, extension: str, content: bytes
    ) -> None:
        """
        Tests that a file that is no archive is not opened as an empty archive and is not
        kept open.
        """

        # given
        path: Path = tmp_path / f"invalid.{extension}"
        path.write_bytes(content)

        # when / then
        with pytest.raises(ArchiveFormatError):
            ArchiveReader(path)
        path.unlink()

    def test_truncated_archive_raises(self, archive: Path) -> None:
        """
        Tests that a corrupt archive is distinguished from a file that is no archive.
        """

        # given
        archive.write_bytes(archive.read_bytes()[:-20])

        # when / then
        with pytest.raises(ArchiveOpenError) as ex_info:
            ArchiveReader(archive)
        assert not isinstance(ex_info.value, ArchiveFormatError)
        archive.unlink()

    def test_missing_archive_raises(self, tmp_path: Path) -> None:
        """
        Tests that a missing file raises the usual exception.
        """

        # when / then
        with pytest.raises(FileNotFoundError):
            ArchiveReader(tmp_path / "missing.7z")

    @pytest.mark.parametrize(
        "entry_path", ["../evil.txt", "a/../../evil.txt", "/evil.txt", "a/.. /evil.txt"]
    )
    def test_unsafe_path_raises(self, tmp_path: Path, entry_path: str) -> None:
        """
        Tests that no entry can be extracted outside of the output directory.
        """

        # given
        path: Path = tmp_path / "evil.zip"
        with zipfile.ZipFile(path, "w") as file:
            file.writestr("harmless.txt", "harmless")
            file.writestr(entry_path, "evil")
        output_dir: Path = tmp_path / "sub" / "output"

        # when / then
        with ArchiveReader(path) as reader:
            with pytest.raises(UnsafePathError):
                reader.extract_all(output_dir)
            with pytest.raises(UnsafePathError):
                reader.extract_entry(1, output_dir)
            assert reader.extract_entry(1) == b"evil"
        assert not output_dir.exists()
        assert not list(tmp_path.rglob("evil.txt"))

    def test_long_paths(self, tmp_path: Path) -> None:
        """
        Tests that paths can exceed the length limit of Windows.
        """

        # given
        name: str = "/".join(["directory" * 10] * 4) + "/file.txt"
        path: Path = tmp_path / "long.zip"
        with zipfile.ZipFile(path, "w") as file:
            file.writestr(name, "content")

        # when / then
        with ArchiveReader(path) as reader:
            assert reader.extract_entry(0, tmp_path / "output") == b"content"

    def test_progress(self, archive: Path, tmp_path: Path) -> None:
        """
        Tests that the reported progress is plausible.
        """

        # given
        calls: list[ProgressInfo] = []

        # when
        with ArchiveReader(archive) as reader:
            reader.extract_all(
                tmp_path / "output", lambda info: calls.append(info.model_copy())
            )
            count: int = reader.count()

        # then
        percents: list[float] = [info.percent for info in calls]
        assert percents == sorted(percents)
        assert percents[-1] == 100
        assert all(info.completed_bytes <= info.total_bytes for info in calls)
        assert {info.total_files for info in calls} == {count}
        assert calls[-1].completed_files == count
        files: set[str] = {str(info.current_file).replace("\\", "/") for info in calls}
        assert set(FILES) <= files
        assert not calls[-1].is_compressing

    def test_progress_callback_aborts_extraction(
        self, archive: Path, tmp_path: Path
    ) -> None:
        """
        Tests that an exception of the callback reaches the caller and that the archive
        can still be used afterwards.
        """

        # given
        def cancel(_: ProgressInfo) -> None:
            raise InterruptedError("cancelled")

        # when / then
        with ArchiveReader(archive) as reader:
            with pytest.raises(InterruptedError, match="cancelled"):
                reader.extract_all(tmp_path / "output", cancel)
            reader.extract_all(tmp_path / "output")
        assert read_files(tmp_path / "output") == FILES

    def test_callback_cannot_use_reader(self, archive: Path, tmp_path: Path) -> None:
        """
        Tests that using the reader in a callback raises instead of blocking forever.
        """

        # when / then
        with ArchiveReader(archive) as reader, pytest.raises(RuntimeError):
            reader.extract_all(tmp_path / "output", lambda _: reader.close())

    def test_shared_instance(self, archive: Path) -> None:
        """
        Tests that several threads can use the same instance.
        """

        # given
        results: list[bool] = []

        def extract(reader: ArchiveReader) -> None:
            for _ in range(20):
                results.append(reader.extract_entry("Data/a.bin") == FILES["Data/a.bin"])

        # when
        with ArchiveReader(archive) as reader:
            threads: list[threading.Thread] = [
                threading.Thread(target=extract, args=(reader,)) for _ in range(5)
            ]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()

        # then
        assert results == [True] * 100

    def test_closed_archive_raises(self, archive: Path, tmp_path: Path) -> None:
        """
        Tests that a closed archive is released and cannot be used anymore.
        """

        # given
        with ArchiveReader(archive) as reader:
            pass

        # when / then
        reader.close()
        archive.unlink()
        with pytest.raises(ValueError, match="closed"):
            reader.extract_all(tmp_path / "output")
