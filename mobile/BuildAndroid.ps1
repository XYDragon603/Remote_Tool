# Build the signed Deskvia Android APK. One-time setup is described in mobile/README.md.
param(
    [string]$ServerName = 'deskvia.xydragon.com',
    [string]$Flutter = 'D:\DeskviaBuild\flutter-3.47.9\bin\flutter.bat',
    [string]$KeyProperties = "$PSScriptRoot\..\.local\android\key.properties"
)
$ErrorActionPreference = 'Stop'
Push-Location (Split-Path $PSScriptRoot)
try {
    python mobile/prepare.py $ServerName android
    if ($LASTEXITCODE) { throw 'Source preparation failed' }
    # Release signing: without key.properties Gradle falls back to the debug key, which must never be published.
    if (!(Test-Path $KeyProperties)) { throw "Missing $KeyProperties" }
    Copy-Item $KeyProperties build\android\mobile\android\key.properties
    Push-Location build\android\mobile
    # Flutter and Gradle print warnings on stderr; Windows PowerShell 5.1 would turn those into terminating
    # errors under 'Stop', so judge the native steps by their exit codes only.
    $ErrorActionPreference = 'Continue'
    try {
        & $Flutter pub get
        if ($LASTEXITCODE) { throw 'flutter pub get failed' }
        & $Flutter build apk --release
        if ($LASTEXITCODE) { throw 'flutter build apk failed' }
    } finally { Pop-Location; $ErrorActionPreference = 'Stop' }
    $version = (Select-String -Path build\android\mobile\pubspec.yaml -Pattern '^version:\s*([0-9.]+)').Matches[0].Groups[1].Value
    $out = New-Item -ItemType Directory -Force artifacts\android
    $apk = Join-Path $out "Deskvia-Android-$version.apk"
    Copy-Item build\android\mobile\build\app\outputs\flutter-apk\app-release.apk $apk
    $hash = (Get-FileHash $apk -Algorithm SHA256).Hash.ToLower()
    "$hash  $(Split-Path $apk -Leaf)" | Set-Content -Encoding ascii "$apk.sha256"
    "$apk`n$hash"
} finally { Pop-Location }
