# Rebuilding AutoPress

AutoPress 0.6.2 for Windows x64

## Requirements

- Windows 10 or 11
- Python 3.12.10 x64
- PowerShell
- Git
- Visual Studio Build Tools with the MSVC x64 toolchain

## Build environments

Run from the repository root:

    py -3.12 -m venv .venv
    .\.venv\Scripts\python.exe -m pip install -r requirements-build.txt pytest pytest-qt ruff mypy types-pywin32 "Pillow>=13,<14"
    py -3.12 -m venv .venv-build
    .\.venv-build\Scripts\python.exe -m pip install -r requirements-build.txt

## Modified libraries

Users may modify and replace LGPL-covered libraries.

Build compatible modified Qt, PySide6 and Shiboken6 libraries
from their corresponding sources and install the resulting
packages or compatible binaries into the build environment.

Run the application tests before packaging modified libraries.

## Packaging

    powershell -ExecutionPolicy Bypass -File .\build.ps1

The resulting executable is located at dist\AutoPress.exe.

No private release signing key is required to build or run
a locally rebuilt executable.

Official release signatures are used for authenticating
official updates, not for restricting local builds.

Modified executables must not be represented as official releases.

## License rights

Nothing in the AutoPress license restricts rights granted
by applicable third-party licenses, including modification
and reverse engineering for debugging modified LGPL libraries.

See LICENSE, THIRD_PARTY_NOTICES.md and licenses/.

## Verification status

Independent packaging of version 0.4.0 from a clean Git worktree was successfully tested on Windows on 2026-12-25 without the private signing key.

Version 0.5.0 was built on Windows 11 x64 with `build.ps1` from a clean checkout of `81f7d45` using the pinned environments and without the release signing key. The executable was checked for PE version 0.5.0, the Windows GUI subsystem, the administrator manifest and bundled license files. The source archive was checked against the library versions in the build environment.

Rebuilding with modified LGPL libraries remains unverified.


