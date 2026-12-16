"""
Copyright (c) Modding Forge

Compares the speed of py7z with the command line version of 7-Zip.
"""

import argparse
import os
import shutil
import subprocess
import tempfile
import time
from collections.abc import Callable
from pathlib import Path

from py7z import ArchiveReader, ArchiveWriter


def measure(name: str, function: Callable[[], object]) -> None:
    """
    Prints the shortest duration of three runs.

    Args:
        name (str): Name to print.
        function (Callable[[], object]): Function to measure.
    """

    durations: list[float] = []
    for _ in range(3):
        start: float = time.perf_counter()
        function()
        durations.append(time.perf_counter() - start)
    print(f"  {name:<32} {min(durations):7.3f} s")


def read_streams(path: Path) -> int:
    """
    Reads all files of an archive as streams.

    Args:
        path (Path): Path to the archive.

    Returns:
        int: Number of read bytes.
    """

    with ArchiveReader(path) as reader:
        return sum(len(stream.read()) for _, stream in reader.iter_streams())


def run_benchmark(work_dir: Path, file_count: int, file_size: int, cli: str) -> None:
    """
    Measures all operations for a set of files.

    Args:
        work_dir (Path): Empty directory for temporary files.
        file_count (int): Number of files.
        file_size (int): Size of each file in bytes.
        cli (str): Command of the 7-Zip command line version.
    """

    print(f"{file_count} files with {file_size / 1024:.0f} KiB each")
    source_dir: Path = work_dir / "source"
    for index in range(file_count):
        path: Path = source_dir / str(index % 50) / f"{index}.bin"
        path.parent.mkdir(parents=True, exist_ok=True)
        # Half of the content can be compressed.
        path.write_bytes(os.urandom(file_size // 2) + bytes(file_size - file_size // 2))

    archive: Path = work_dir / "archive.7z"
    output_dir: Path = work_dir / "output"

    def write_with_py7z() -> None:
        with ArchiveWriter(archive, compression_level=1) as writer:
            writer.add_directory(source_dir)

    def write_with_cli() -> None:
        archive.unlink(missing_ok=True)
        subprocess.run(
            [cli, "a", "-mx1", str(archive), str(source_dir)],
            check=True,
            stdout=subprocess.DEVNULL,
        )

    def extract_with_py7z() -> None:
        shutil.rmtree(output_dir, ignore_errors=True)
        with ArchiveReader(archive) as reader:
            reader.extract_all(output_dir)

    def extract_with_cli() -> None:
        shutil.rmtree(output_dir, ignore_errors=True)
        subprocess.run(
            [cli, "x", "-y", f"-o{output_dir}", str(archive)],
            check=True,
            stdout=subprocess.DEVNULL,
        )

    def list_entries() -> None:
        with ArchiveReader(archive) as reader:
            list(reader.entries())

    measure("create, 7-Zip", write_with_cli)
    measure("create, py7z", write_with_py7z)
    measure("extract, 7-Zip", extract_with_cli)
    measure("extract, py7z", extract_with_py7z)
    measure("list, py7z", list_entries)
    measure("iter_streams, py7z", lambda: read_streams(archive))


def main() -> None:
    """
    Runs the benchmark for many small and a few large files.
    """

    parser = argparse.ArgumentParser(description="Compares py7z with 7-Zip.")
    parser.add_argument("--cli", default="7z", help="7-Zip command")
    arguments: argparse.Namespace = parser.parse_args()

    for file_count, file_size in ((5000, 4 * 1024), (8, 32 * 1024 * 1024)):
        with tempfile.TemporaryDirectory() as work_dir:
            run_benchmark(Path(work_dir), file_count, file_size, arguments.cli)


if __name__ == "__main__":
    main()
