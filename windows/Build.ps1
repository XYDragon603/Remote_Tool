param(
    [Parameter(Mandatory)][string]$ServerName,
    [Parameter(Mandatory)][string]$NativeRelease,
    [Parameter(Mandatory)][string]$FFmpegRoot,
    [switch]$Offline
)
$ErrorActionPreference = 'Stop'
Push-Location (Split-Path $PSScriptRoot)
try {
    $native = (Resolve-Path -LiteralPath $NativeRelease).Path
    $ffmpeg = (Resolve-Path -LiteralPath $FFmpegRoot).Path
    python windows/prepare.py $ServerName
    if ($LASTEXITCODE) { throw 'Source preparation failed' }
    $dest = 'build\personal\native\bin\x64\Release'
    New-Item -ItemType Directory -Force $dest | Out-Null
    foreach ($file in 'OsmiumEngine.dll','SDL3.dll','avcodec-62.dll','avutil-60.dll','swscale-9.dll','swresample-6.dll','gamecontrollerdb.txt') {
        Copy-Item -LiteralPath (Join-Path $native $file) -Destination $dest
    }
    & "$PSScriptRoot\Icon.ps1" -Assets "$pwd\build\personal\assets"
    $restore = @()
    if ($Offline) {
        if (!$env:NUGET_PACKAGES) { throw 'Set NUGET_PACKAGES to the local cache for offline builds.' }
        $restore = @("-p:RestoreSources=$env:NUGET_PACKAGES",'-p:NuGetAudit=false')
    }
    dotnet build build/personal/src/Osmium.App/Osmium.App.csproj -c Release -p:Platform=x64 -r win-x64 -p:RuntimeIdentifiers=win-x64 -m:2 @restore
    if ($LASTEXITCODE) { throw 'Desktop build failed' }
    python windows/package.py $ffmpeg
    if ($LASTEXITCODE) { throw 'Package failed' }
} finally { Pop-Location }
