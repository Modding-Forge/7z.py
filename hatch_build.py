"""
Copyright (c) Modding Forge
"""

import os
import sysconfig
from pathlib import Path
from typing import Any, ClassVar, override

from hatchling.builders.hooks.plugin.interface import BuildHookInterface


class LibraryBuildHook(BuildHookInterface[Any]):
    """
    Adds the 7-Zip library of a single platform to the wheel.

    The platform is taken from the environment variable `WHEEL_PLATFORM` and defaults to
    the current one. The value `any` creates a wheel without a library, which can be
    installed everywhere, but cannot process archives.
    """

    __WHEEL_TAGS: ClassVar[dict[str, str]] = {
        "win-amd64": "win_amd64",
        "win-arm64": "win_arm64",
        "linux-x86_64": "manylinux_2_17_x86_64.manylinux2014_x86_64",
        "linux-aarch64": "manylinux_2_17_aarch64.manylinux2014_aarch64",
    }

    @override
    def initialize(self, version: str, build_data: dict[str, Any]) -> None:
        """
        Args:
            version (str): Kind of the wheel, `standard` or `editable`.
            build_data (dict[str, Any]): Settings of the build that are changed.

        Raises:
            FileNotFoundError: If the library was not built yet.
            ValueError: If the platform is not supported.
        """

        # The library is loaded from the project directory during the development.
        if version == "editable":
            return

        platform: str = os.environ.get("WHEEL_PLATFORM", sysconfig.get_platform())
        if platform == "any":
            return
        if platform not in LibraryBuildHook.__WHEEL_TAGS:
            raise ValueError(f"Unsupported platform '{platform}'.")

        source_dir: Path = Path(self.root) / "res" / platform
        file_name: str = "7z.dll" if platform.startswith("win") else "7z.so"
        if not (source_dir / file_name).is_file():
            raise FileNotFoundError(
                "The 7-Zip library is missing. "
                f"Run 'scripts/build_library.py {platform}' first."
            )

        build_data["pure_python"] = False
        build_data["tag"] = f"py3-none-{LibraryBuildHook.__WHEEL_TAGS[platform]}"
        for name in (file_name, "License.txt"):
            build_data["force_include"][str(source_dir / name)] = (
                f"py7z/res/{platform}/{name}"
            )
