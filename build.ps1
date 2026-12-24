$ErrorActionPreference = "Stop"

Set-Location $PSScriptRoot

$python = ".\.venv\Scripts\python.exe"

if (!(Test-Path $python)) {
    throw "Python virtual environment not found"
}

if (!(Test-Path ".\assets\autopress.ico")) {
    throw "Application icon not found"
}

& $python -m ruff check src tests
if ($LASTEXITCODE -ne 0) { throw "Ruff check failed" }

& $python -m mypy src tests
if ($LASTEXITCODE -ne 0) { throw "Mypy check failed" }

& $python -m pytest -q
if ($LASTEXITCODE -ne 0) { throw "Tests failed" }

& $python -m PyInstaller `
    --noconfirm `
    --clean `
    --onefile `
    --windowed `
    --uac-admin `
    --name "AutoPress" `
    --icon ".\assets\autopress.ico" `
    --paths "." `
    --distpath ".\dist" `
    --workpath ".\build" `
    ".\src\main.py"

if ($LASTEXITCODE -ne 0) { throw "Build failed" }

Get-Item ".\dist\AutoPress.exe" |
    Select-Object Name, @{N="SizeMB";E={[math]::Round($_.Length/1MB,2)}}

Write-Host "AutoPress build completed successfully" -ForegroundColor Green
