# Build the release zips in dist\:
#   cambridge-win-<version>.zip     program, start.bat, setup.bat, ... (Windows)
#   cambridge-docker-<version>.zip  docker-compose.yml, .env.example, example toml, README
# Each contains one folder "cambridge" with everything flat in it. Unpacking over an
# existing installation updates it; the own settings (cambridge.toml, .env, config\) and the
# data are not in the zips and stay as they are.
#
#   powershell -ExecutionPolicy Bypass -File make-zip.ps1 [-Version 1.0]
#
# Normally GitHub runs this (.github/workflows/release.yml) for a tag v*.
param([string]$Version)

$ErrorActionPreference = "Stop"
$repo = $PSScriptRoot
$image = "ghcr.io/tiffytaff/cambridge"

$zips = [ordered]@{
    "win" = @(
        "cambridge\cambridge.py",
        "cambridge\tray.py",
        "cambridge\cambridge.example.toml",
        "win\start.bat",
        "win\setup.bat",
        "win\get_tools.py",
        "win\requirements.txt",
        "win\README.md"
    )
    "docker" = @(
        "docker\docker-compose.yml",
        "docker\.env.example",
        "cambridge\cambridge.example.toml",
        "docker\README.md"
    )
}

if (-not $Version) {
    # a tag v1.0 on this commit gives 1.0, otherwise the commit id
    $tag = git -C $repo tag --points-at HEAD --list "v*" | Select-Object -First 1
    $Version = if ($tag) { $tag.TrimStart("v") } else { git -C $repo rev-parse --short HEAD }
}
$all = $zips.Values | ForEach-Object { $_ } | Sort-Object -Unique
$changed = git -C $repo status --porcelain -- $all
if ($changed) {
    Write-Warning "not committed, the zips contain the working copy:`n$($changed -join "`n")"
}

$dist = Join-Path $repo "dist"
New-Item -ItemType Directory -Force $dist | Out-Null
# Entries written one by one as "cambridge/<file>": Compress-Archive and ZipFile under
# Windows PowerShell 5.1 put "\" into the paths, which other unzip tools take literally.
Add-Type -AssemblyName System.IO.Compression, System.IO.Compression.FileSystem

foreach ($kind in $zips.Keys) {
    $zip = Join-Path $dist "cambridge-$kind-$Version.zip"
    if (Test-Path $zip) { Remove-Item $zip }
    $archive = [IO.Compression.ZipFile]::Open($zip, "Create")
    try {
        foreach ($f in $zips[$kind]) {
            $source = Join-Path $repo $f
            $name = "cambridge/" + (Split-Path $f -Leaf)
            if ($f -eq "docker\docker-compose.yml") {
                # the zip uses the image of exactly this version
                $text = [IO.File]::ReadAllText($source)
                $fixed = $text.Replace("${image}:latest", "${image}:$Version")
                if ($fixed -eq $text) { throw "$f does not contain ${image}:latest" }
                $writer = New-Object IO.StreamWriter($archive.CreateEntry($name, "Optimal").Open(), (New-Object Text.UTF8Encoding($false)))
                try { $writer.Write($fixed) } finally { $writer.Dispose() }
            } else {
                [IO.Compression.ZipFileExtensions]::CreateEntryFromFile($archive, $source, $name, "Optimal") | Out-Null
            }
        }
    } finally {
        $archive.Dispose()
    }
    Write-Output "built $zip"
}
