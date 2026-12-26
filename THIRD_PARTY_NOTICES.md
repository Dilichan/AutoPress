# Third-party notices

AutoPress 0.5.1

The original AutoPress source code is licensed under the MIT License.
Third-party components retain their respective licenses.

## Runtime components

| Component | Version | License |
|---|---|---|
| Python | 3.12.10 | PSF License |
| Qt | 6.12.1 | LGPL-3.0 for applicable modules |
| PySide6 Essentials | 6.12.1 | LGPL-3.0 |
| Shiboken6 | 6.12.1 | LGPL-3.0 |
| pywin32 | 312 | See bundled license notices |
| Pydantic | 2.14.4 | MIT |
| Pydantic Core | 2.50.5 | MIT |
| Cryptography | 51.0.1 | Apache-2.0 OR BSD-3-Clause |
| CFFI | 2.1.1 | MIT |
| Mesa | 11.2.2 | MIT and component-specific licenses |
| LLVM | 3.6.2 | University of Illinois/NCSA |
| OpenSSL (Python) | 3.0.16 | Apache-2.0 |
| OpenSSL (Cryptography) | 4.1.1 | Apache-2.0 |

## Build components

PyInstaller 6.22.3 is distributed under the GPL with a special
exception permitting distribution of generated executables.

Additional dependency licenses are provided in the licenses directory.
Exact Python dependency versions are recorded in requirements-build.txt.

## Qt and PySide6

Upstream repositories:

- https://code.qt.io/qt/qtbase.git
- https://code.qt.io/qt/qtsvg.git
- https://code.qt.io/qt/qtimageformats.git
- https://code.qt.io/pyside/pyside-setup.git

The LGPL and GPL license texts are provided in the licenses directory.

Users retain the rights granted by the applicable LGPL license,
including modification of covered libraries and reverse engineering
for debugging such modifications.

## Corresponding sources and rebuilding

Corresponding third-party source archives are provided alongside
official binary releases as AutoPress-0.5.1-third-party-sources.zip.

Release files are available at:

https://github.com/Dilichan/AutoPress/releases

Build requirements and rebuilding instructions are documented in
docs/REBUILDING.md and requirements-build.txt.

Independent rebuilding with modified LGPL libraries remains unverified.

No private release signing key is required to build or run
a locally rebuilt executable.
# FluxTop monitoring

AutoPress adapts the MIT-licensed DXGI/D3D9 ETW collector, system counters,
GPU and disk sampling, temperature providers, and display thresholds from
FluxTop (`Dilichan/FluxTop`, revision `8c32300`). Copyright (c) 2026 FluxTop
contributors. The full license is included in `licenses/FluxTop.txt`.

