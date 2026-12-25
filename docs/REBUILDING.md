# Rebuilding AutoPress

AutoPress 0.5.0 for Windows x64

## Requirements

- Windows 10 or 11
- Python 3.12.10 x64
- PowerShell
- Git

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

Independent packaging of version 0.5.0 has not yet been verified.

Rebuilding with modified LGPL libraries remains unverified.


