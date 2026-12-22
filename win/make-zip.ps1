# Build the zip for Windows users: dist\cambridge-win-<version>.zip
# Contains one folder "cambridge" with everything flat in it. Unpacking it over an existing
# installation updates the program; cambridge.toml, .venv, ffmpeg, mediamtx and the data
# are not in the zip and stay as they are.
#
#   powershell -ExecutionPolicy Bypass -File win\make-zip.ps1 [-Version 1.0]
param([string]$Version)

$ErrorActionPreference = "Stop"
$repo = Split-Path $PSScriptRoot -Parent
$files = @(
    "cambridge\cambridge.py",
    "cambridge\tray.py",
    "cambridge\cambridge.example.toml",
    "win\start.bat",
    "win\setup.bat",
    "win\get_tools.py",
    "win\requirements.txt",
    "win\README.md"
)

if (-not $Version) {
    $Version = git -C $repo rev-parse --short HEAD
}
$changed = git -C $repo status --porcelain -- $files
if ($changed) {
    Write-Warning "not committed, the zip contains the working copy:`n$($changed -join "`n")"
}

$stage = Join-Path ([IO.Path]::GetTempPath()) "cambridge-zip-$PID"
$folder = Join-Path $stage "cambridge"
New-Item -ItemType Directory -Force $folder | Out-Null
try {
    foreach ($f in $files) { Copy-Item (Join-Path $repo $f) $folder }
    $dist = Join-Path $repo "dist"
    New-Item -ItemType Directory -Force $dist | Out-Null
    $zip = Join-Path $dist "cambridge-win-$Version.zip"
    Compress-Archive -Path $folder -DestinationPath $zip -Force
    Write-Output "built $zip"
} finally {
    Remove-Item -Recurse -Force $stage
}
