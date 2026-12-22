# Build the release zips in dist\:
#   cambridge-win-<version>.zip     everything flat in one folder "cambridge"
#   cambridge-docker-<version>.zip  folder "cambridge" with the repository layout
#                                   (cambridge\, docker\), the image is built from it
# Unpacking over an existing installation updates it; the own settings (cambridge.toml,
# .env, config\) and the data are not in the zips and stay as they are.
#
#   powershell -ExecutionPolicy Bypass -File make-zip.ps1 [-Version 1.0]
#
# Normally GitHub runs this (.github/workflows/release.yml) for a tag v*.
param([string]$Version)

$ErrorActionPreference = "Stop"
$repo = $PSScriptRoot

$win = @(
    "cambridge\cambridge.py",
    "cambridge\tray.py",
    "cambridge\cambridge.example.toml",
    "win\start.bat",
    "win\setup.bat",
    "win\get_tools.py",
    "win\requirements.txt",
    "win\README.md",
    "LICENSE"
)
$docker = @(
    "LICENSE",
    ".dockerignore",
    "cambridge\cambridge.py",
    "cambridge\requirements.txt",
    "cambridge\cambridge.example.toml",
    "docker\Dockerfile",
    "docker\docker-compose.yml",
    "docker\.env.example",
    "docker\README.md"
)
# zip name -> (file in the repository -> path in the zip)
$zips = [ordered]@{}
$zips["win"] = [ordered]@{}
foreach ($f in $win) { $zips["win"][$f] = "cambridge/" + (Split-Path $f -Leaf) }
$zips["docker"] = [ordered]@{}
foreach ($f in $docker) { $zips["docker"][$f] = "cambridge/" + $f.Replace("\", "/") }

if (-not $Version) {
    # a tag v1.0 on this commit gives 1.0, otherwise the commit id
    $tag = git -C $repo tag --points-at HEAD --list "v*" | Select-Object -First 1
    $Version = if ($tag) { $tag.TrimStart("v") } else { git -C $repo rev-parse --short HEAD }
}
$all = @($win) + @($docker) | Sort-Object -Unique
$changed = git -C $repo status --porcelain -- $all
if ($changed) {
    Write-Warning "not committed, the zips contain the working copy:`n$($changed -join "`n")"
}

$dist = Join-Path $repo "dist"
New-Item -ItemType Directory -Force $dist | Out-Null
# Entries written one by one with "/": Compress-Archive and ZipFile under Windows
# PowerShell 5.1 put "\" into the paths, which other unzip tools take literally.
Add-Type -AssemblyName System.IO.Compression, System.IO.Compression.FileSystem

foreach ($kind in $zips.Keys) {
    $zip = Join-Path $dist "cambridge-$kind-$Version.zip"
    if (Test-Path $zip) { Remove-Item $zip }
    $archive = [IO.Compression.ZipFile]::Open($zip, "Create")
    try {
        foreach ($entry in $zips[$kind].GetEnumerator()) {
            $source = Join-Path $repo $entry.Key
            [IO.Compression.ZipFileExtensions]::CreateEntryFromFile($archive, $source, $entry.Value, "Optimal") | Out-Null
        }
    } finally {
        $archive.Dispose()
    }
    Write-Output "built $zip"
}
