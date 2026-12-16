"""
Copyright (c) Modding Forge

Demonstrates the main features of py7z.
"""

import tempfile
from pathlib import Path

from py7z import (
    ArchiveReader,
    ArchiveWriter,
    ProgressInfo,
    WrongPasswordError,
)


def show_progress(info: ProgressInfo) -> None:
    """
    Prints the progress of an operation.

    Args:
        info (ProgressInfo): Current progress.
    """

    print(info.summary)


def create_archive(path: Path, password: str) -> None:
    """
    Creates an encrypted archive.

    Args:
        path (Path): Path of the archive to create.
        password (str): Password to encrypt the archive with.
    """

    with ArchiveWriter(path, password=password, encrypt_file_names=True) as writer:
        writer.add_directory(Path(__file__).parent / "src")
        writer.add_file(Path(__file__))
        writer.add_bytes(b"Created by py7z", "notes/info.txt")
        writer.write(show_progress)


def read_archive(path: Path, password: str, output_dir: Path) -> None:
    """
    Reads an archive in different ways.

    Args:
        path (Path): Path to the archive.
        password (str): Password of the archive.
        output_dir (Path): Directory to extract to.
    """

    with ArchiveReader(path, password=password) as reader:
        print(f"{reader.archive_format.name} archive with {reader.count()} entries")
        for entry in reader.entries():
            print(f"{entry.size:>10}  {entry.path}")

        # Single files can be read directly. The case and the separators do not matter.
        print(reader.extract_entry("Notes/INFO.txt").decode())

        # Extracting several files at once is a lot faster than one by one.
        scripts: list[str] = [
            entry.path for entry in reader.entries() if entry.suffix == ".py"
        ]
        reader.extract_files(scripts, output_dir / "scripts")
        reader.extract_to({"notes/info.txt": output_dir / "renamed.txt"})

        # Large files do not have to fit into the memory.
        for entry, stream in reader.iter_streams():
            print(f"{entry.name} starts with {stream.read(10)!r}")

        reader.extract_all(output_dir / "all", show_progress)


def main() -> None:
    """
    Creates an archive in a temporary directory and reads it.
    """

    with tempfile.TemporaryDirectory() as temp_dir:
        path: Path = Path(temp_dir) / "example.7z"
        create_archive(path, "password")
        read_archive(path, "password", Path(temp_dir) / "output")
        try:
            ArchiveReader(path, password="wrong")
        except WrongPasswordError as ex:
            print(ex)


if __name__ == "__main__":
    main()
