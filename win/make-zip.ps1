# Build the zip for Windows users: dist\cambridge-win-<version>.zip
# Contains one folder "cambridge" with everything flat in it. Unpacking it over an existing
# installation updates the program; cambridge.toml, .venv, ffmpeg, mediamtx and the data
# are not in the zip and stay as they are.
#
#   powershell -ExecutionPolicy Bypass -File win\make-zip.ps1 [-Version 1.0]
#
# Normally GitHub runs this (.github/workflows/release.yml) when a tag v* is pushed.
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
    # a tag v1.0 on this commit gives 1.0, otherwise the commit id
    $tag = git -C $repo tag --points-at HEAD --list "v*" | Select-Object -First 1
    $Version = if ($tag) { $tag.TrimStart("v") } else { git -C $repo rev-parse --short HEAD }
}
$changed = git -C $repo status --porcelain -- $files
if ($changed) {
    Write-Warning "not committed, the zip contains the working copy:`n$($changed -join "`n")"
}

$dist = Join-Path $repo "dist"
New-Item -ItemType Directory -Force $dist | Out-Null
$zip = Join-Path $dist "cambridge-win-$Version.zip"
if (Test-Path $zip) { Remove-Item $zip }

# Entries written one by one as "cambridge/<file>": Compress-Archive and ZipFile under
# Windows PowerShell 5.1 put "\" into the paths, which other unzip tools take literally.
Add-Type -AssemblyName System.IO.Compression, System.IO.Compression.FileSystem
$archive = [IO.Compression.ZipFile]::Open($zip, "Create")
try {
    foreach ($f in $files) {
        $source = Join-Path $repo $f
        $name = "cambridge/" + (Split-Path $f -Leaf)
        [IO.Compression.ZipFileExtensions]::CreateEntryFromFile($archive, $source, $name, "Optimal") | Out-Null
    }
} finally {
    $archive.Dispose()
}
Write-Output "built $zip"
