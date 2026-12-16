# 7z.py

[![PyPI - Version](https://img.shields.io/pypi/v/7z.py)](https://pypi.org/project/7z.py/) [![PyPI - Python Version](https://img.shields.io/pypi/pyversions/7z.py)](https://pypi.org/project/7z.py/) [![PyPI - License](https://img.shields.io/pypi/l/7z.py)](LICENSE) [![Tests](https://github.com/Modding-Forge/7z.py/actions/workflows/ci.yml/badge.svg)](https://github.com/Modding-Forge/7z.py/actions/workflows/ci.yml)

Reads and creates archives with the native [7-Zip](https://7-zip.org) library. No
installation of 7-Zip and no subprocess is required.

- Reads all formats of 7-Zip, e.g. 7z, zip, RAR, tar, cab and iso
- Creates 7z, zip, tar, wim, gzip, bzip2 and xz archives
- Extracts selected files, to any path or stream, in a single pass
- Supports AES-256 encryption and progress callbacks
- Fully typed

---

## Installation

```bash
uv add 7z.py
```

or

```bash
pip install 7z.py
```

Python 3.12 or newer is required.

| Platform                     | Architectures |
| ---------------------------- | ------------- |
| Windows                      | x64, ARM64    |
| Linux (glibc 2.17 or newer)  | x64, ARM64    |

The package can be installed and imported on other platforms, but raises a `DllLoadError`
when it is used.

---

## Reading archives

```python
from pathlib import Path
from py7z import ArchiveReader

with ArchiveReader(Path("archive.7z")) as reader:
    for entry in reader.entries():
        print(entry.path, entry.size, entry.modified_at)

    reader.extract_all(Path("output"))
```

The format is detected from the content, so a wrong file extension does not matter.

### Extracting selected files

Entries can be selected by their path, index or the entry itself. Neither the case nor the
kind of separators matters for paths.

```python
# Keep the directories of the archive
reader.extract_files(["Data/plugin.esp", "Data/readme.txt"], Path("output"))

# Extract all files to the same directory
reader.extract_files(["Data/plugin.esp"], Path("output"), full_paths=False)

# Choose the path of every file
reader.extract_to({"Data/plugin.esp": Path("mods/renamed.esp")})
```

Every call reads the archive once. Files are usually compressed together, so a single call
for several files is a lot faster than one call per file.

### Reading without extracting

```python
# A small file
content = reader.extract_entry("Data/readme.txt")

# A large file, which is stored in a temporary file if necessary
with reader.open("Data/textures.bsa") as file:
    header = file.read(36)

# Many files in a single pass with a constant amount of memory
for entry, stream in reader.iter_streams():
    print(entry.path, stream.read(16))

# Check an archive
reader.test()
```

`extract_to_streams()` writes to your own file objects.

---

## Creating archives

```python
from pathlib import Path
from py7z import ArchiveWriter

with ArchiveWriter(Path("archive.7z"), compression_level=9) as writer:
    writer.add_directory(Path("src"))
    writer.add_file(Path("README.md"), "docs/readme.md")
    writer.add_bytes(b"content", "generated.txt")
```

The archive is written when the `with` block is left without an exception. An existing
archive is only replaced after the new one was written successfully.

---

## Progress

```python
from py7z import ProgressInfo


def on_progress(info: ProgressInfo) -> None:
    print(info.summary)


reader.extract_all(Path("output"), on_progress)
```

```
 42.3%  9.5 MB/s  elapsed 00:00:05  rem 00:00:02  [3/5 files]  'src/foo.py'
```

An exception raised by the callback cancels the operation and is passed to the caller.

---

## Passwords

```python
with ArchiveWriter(
    Path("secret.7z"), password="hunter2", encrypt_file_names=True
) as writer:
    writer.add_directory(Path("src"))

with ArchiveReader(Path("secret.7z"), password="hunter2") as reader:
    reader.extract_all(Path("output"))
```

> **Security notice:** Versions up to 1.0.4 ignored the password and encrypted archives
> with an empty one, so anyone can open them. Recreate these archives with a newer version.
> To extract them, pass `password=""`.

---

## Errors

All specific exceptions inherit from `SevenZipError`.

| Exception               | Reason                                                      |
| ----------------------- | ----------------------------------------------------------- |
| `ArchiveFormatError`    | The file is no archive or its format is not supported       |
| `ArchiveOpenError`      | The archive is corrupt                                      |
| `ExtractionError`       | An entry is corrupt                                         |
| `PasswordRequiredError` | A password is required but not set                          |
| `WrongPasswordError`    | The password is wrong                                       |
| `EntryNotFoundError`    | The archive does not contain the requested entry            |
| `UnsafePathError`       | An entry would be extracted outside of the output directory |
| `DllLoadError`          | The 7-Zip library cannot be loaded                          |

---

## Threads

An `ArchiveReader` can be shared by several threads, but its operations run one after
another. Use one instance per thread to extract in parallel. An `ArchiveWriter` must not be
shared.

---

## Development

The 7-Zip library is built from the official sources, which are included as a submodule.
Windows requires Visual Studio with the C++ build tools, Linux requires `make`.

```bash
git clone --recurse-submodules https://github.com/Modding-Forge/7z.py
uv run --group library python scripts/build_library.py win-amd64
uv run pytest
```

The other platforms are `win-arm64`, `linux-x86_64` and `linux-aarch64`. To update 7-Zip,
check out the tag of a newer release in `external/7zip` and commit the submodule.

---

## License

MIT - see [LICENSE](LICENSE).
Bundles the **7-Zip** library by Igor Pavlov (LGPL-2.1-or-later, BSD and unRAR license
restriction), see the `License.txt` next to it.

---

## About Modding Forge

7z.py was built for the Python tooling powering **[Modding Forge](https://moddingforge.com)** -
a community dedicated to Skyrim modding.
If you enjoy modding or want to connect with other modders, come say hi!
