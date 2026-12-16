"""
Copyright (c) Modding Forge

Builds the 7-Zip library that is bundled with py7z from the sources in `external/7zip`.

Windows libraries require Visual Studio with the C++ build tools. Linux libraries require
`make` and the package `ziglang`. Its compiler targets an old glibc version without a
container, can build for other architectures and links the C++ standard library
statically.
"""

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

PROJECT_DIR: Path = Path(__file__).resolve().parents[1]
SOURCE_DIR: Path = PROJECT_DIR / "external" / "7zip"
BUNDLE_DIR: Path = Path("CPP") / "7zip" / "Bundles" / "Format7zF"

WINDOWS_ARCHITECTURES: dict[str, str] = {
    "win-amd64": "x64",
    "win-arm64": "arm64",
}
"""Names used by the 7-Zip makefiles for the Windows platforms."""

LINUX_TARGETS: dict[str, str] = {
    "linux-x86_64": "x86_64-linux-gnu.2.17",
    "linux-aarch64": "aarch64-linux-gnu.2.17",
}
"""Names used by Zig for the Linux platforms including the minimum glibc version."""


def find_vcvarsall() -> Path:
    """
    Finds the script that sets up the build environment of Visual Studio.

    Returns:
        Path: Path to `vcvarsall.bat`.

    Raises:
        FileNotFoundError: If Visual Studio or its C++ build tools are not installed.
    """

    program_files = Path(os.environ["PROGRAMFILES(X86)"])
    output: str = subprocess.run(
        [
            program_files / "Microsoft Visual Studio" / "Installer" / "vswhere.exe",
            "-latest",
            "-products",
            "*",
            "-find",
            r"VC\Auxiliary\Build\vcvarsall.bat",
        ],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    if not output:
        raise FileNotFoundError("The C++ build tools of Visual Studio are required.")
    return Path(output.splitlines()[0])


def build_windows_library(source_dir: Path, architecture: str) -> Path:
    """
    Builds a 7z.dll with Visual Studio.

    Args:
        source_dir (Path): Directory with the 7-Zip sources.
        architecture (str): Target architecture as named by the 7-Zip makefiles.

    Returns:
        Path: Path to the built library.
    """

    environment: str = "x64" if architecture == "x64" else f"x64_{architecture}"
    # A batch file avoids the quoting rules of cmd.exe for nested commands.
    batch_file: Path = source_dir / "build_py7z.bat"
    batch_file.write_text(
        "@echo off\n"
        f'call "{find_vcvarsall()}" {environment} || exit /b 1\n'
        f"nmake /nologo PLATFORM={architecture}\n",
        encoding="utf-8",
    )
    subprocess.run(
        ["cmd.exe", "/d", "/c", str(batch_file)], check=True, cwd=source_dir / BUNDLE_DIR
    )
    return source_dir / BUNDLE_DIR / architecture / "7z.dll"


def build_linux_library(source_dir: Path, target: str) -> Path:
    """
    Builds a 7z.so with Zig.

    Args:
        source_dir (Path): Directory with the 7-Zip sources.
        target (str): Target platform as named by Zig.

    Returns:
        Path: Path to the built library.
    """

    zig: str = os.environ.get("ZIG", f"{sys.executable} -m ziglang")
    subprocess.run(
        [
            "make",
            "--silent",
            f"--jobs={os.cpu_count()}",
            "--file=makefile.gcc",
            f"CC={zig} cc -target {target}",
            f"CXX={zig} c++ -target {target}",
            # Clang reports warnings for the sources that are treated as errors.
            "CFLAGS_WARN_WALL=-w",
        ],
        check=True,
        cwd=source_dir / BUNDLE_DIR,
    )
    return source_dir / BUNDLE_DIR / "_o" / "7z.so"


def main() -> None:
    """
    Builds the library for the platform given on the command line.

    Raises:
        FileNotFoundError: If the submodule with the sources is not checked out.
    """

    parser = argparse.ArgumentParser(description="Builds the bundled 7-Zip library.")
    parser.add_argument("platform", choices=[*WINDOWS_ARCHITECTURES, *LINUX_TARGETS])
    parser.add_argument("--output-dir", type=Path, default=PROJECT_DIR / "res")
    arguments: argparse.Namespace = parser.parse_args()
    platform: str = arguments.platform

    if not (SOURCE_DIR / BUNDLE_DIR).is_dir():
        raise FileNotFoundError(
            "The 7-Zip sources are missing. Run 'git submodule update --init' first."
        )

    with tempfile.TemporaryDirectory() as temp_dir:
        # Keep the submodule free of build artifacts.
        source_dir: Path = Path(temp_dir) / "7zip"
        shutil.copytree(SOURCE_DIR, source_dir, ignore=shutil.ignore_patterns(".git"))
        if platform in WINDOWS_ARCHITECTURES:
            library: Path = build_windows_library(
                source_dir, WINDOWS_ARCHITECTURES[platform]
            )
        else:
            library = build_linux_library(source_dir, LINUX_TARGETS[platform])

        output_dir: Path = arguments.output_dir / platform
        output_dir.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(library, output_dir / library.name)
        shutil.copyfile(source_dir / "DOC" / "License.txt", output_dir / "License.txt")


if __name__ == "__main__":
    main()
