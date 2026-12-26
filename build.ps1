$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$python = ".\.venv\Scripts\python.exe"
$buildPython = ".\.venv-build\Scripts\python.exe"

if (!(Test-Path $python)) {
    throw "Development environment not found"
}

if (!(Test-Path $buildPython)) {
    throw "Build environment not found"
}

& $buildPython -m pip check
if ($LASTEXITCODE -ne 0) { throw "Build dependencies check failed" }

& $python -m ruff check src tests scripts
if ($LASTEXITCODE -ne 0) { throw "Ruff check failed" }

& $python -m mypy src tests scripts
if ($LASTEXITCODE -ne 0) { throw "Mypy check failed" }

& $python -m pytest -q
if ($LASTEXITCODE -ne 0) { throw "Tests failed" }

& $python -m scripts.generate_icon
if ($LASTEXITCODE -ne 0) { throw "Icon generation failed" }

& $python -m scripts.generate_version
if ($LASTEXITCODE -ne 0) { throw "Version generation failed" }

& .\scripts\build_fps.ps1

& $buildPython -m PyInstaller `
    --noconfirm `
    --clean `
    --onefile `
    --add-binary ".\build\fps\autopress_fps.dll;." `
    --add-data ".\licenses;licenses" `
    --add-data ".\THIRD_PARTY_NOTICES.md;." `
    --add-data ".\LICENSE;." `
    --hidden-import win32timezone `
    --windowed `
    --uac-admin `
    --name "AutoPress" `
    --icon ".\assets\autopress.ico" `
    --version-file ".\build\version_info.txt" `
    --paths "." `
    --distpath ".\dist" `
    --workpath ".\build" `
    ".\src\main.py"

if ($LASTEXITCODE -ne 0) { throw "Build failed" }

$file = Get-Item ".\dist\AutoPress.exe"

$file | Select-Object Name, @{N="SizeMB";E={[math]::Round($_.Length/1MB,2)}}

$file.VersionInfo | Select-Object ProductName, ProductVersion, FileVersion, FileDescription

Write-Host "AutoPress build completed successfully" -ForegroundColor Green

