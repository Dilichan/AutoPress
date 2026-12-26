$ErrorActionPreference = 'Stop'
$project = Split-Path -Parent $PSScriptRoot
$vswhere = Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio/Installer/vswhere.exe'
$vs = & $vswhere -latest -products '*' -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
if (-not $vs) { throw 'Visual Studio C++ x64 build tools are required for the FPS collector' }
$compiler = Join-Path $vs 'VC/Auxiliary/Build/vcvars64.bat'
$native = Join-Path $project 'native/fps'
$output = Join-Path $project 'build/fps'
New-Item -ItemType Directory -Force -Path $output | Out-Null
Push-Location $output
try {
    $command = 'call "' + $compiler + '" && cl /nologo /std:c++20 /EHsc /O2 /MT /LD /DNOMINMAX ' +
        '/DWIN32_LEAN_AND_MEAN /I"' + $native + '" "' + $native + '\bridge.cpp" "' +
        $native + '\fps_collector.cpp" "' + $native + '\presented_frame_window.cpp" "' +
        $native + '\etw_session.cpp" "' + $native + '\hardware_metrics.cpp" "' +
        $native + '\hardware_sensors.cpp" /link /OUT:autopress_fps.dll ' +
        'advapi32.lib ole32.lib oleaut32.lib user32.lib pdh.lib gdi32.lib dxgi.lib wbemuuid.lib'
    & cmd.exe /d /c $command
    if ($LASTEXITCODE) { throw 'FPS collector build failed' }
} finally { Pop-Location }
