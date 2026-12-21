param([string]$PublicServer, [switch]$Offline)
$ErrorActionPreference = 'Stop'
Push-Location (Split-Path $PSScriptRoot)
try {
    $rev = git -C .local/osmium rev-parse HEAD
    if ($rev -ne '6cd34d744c05435e2ed60b970f17aa695dfa4513') { throw 'Unexpected upstream revision' }
    cl.exe /nologo /std:c++20 /EHsc /utf-8 /I.local\osmium\native\osmium-engine\include /I.local\osmium\native\osmium-engine\src tests\input.cpp /Fobuild\input.obj /Febuild\input.exe user32.lib ws2_32.lib
    if ($LASTEXITCODE) { throw 'Native fixture failed to compile' }
    $restore = @()
    if ($Offline) {
        if (!$env:NUGET_PACKAGES) { throw 'Set NUGET_PACKAGES to the local cache for offline tests.' }
        $restore = @("-p:RestoreSources=$env:NUGET_PACKAGES",'-p:NuGetAudit=false')
    }
    dotnet build tests/Deskvia.Smoke -c Release -p:Platform=x64 @restore
    if ($LASTEXITCODE) { throw 'Test build failed' }
    $test = 'tests/Deskvia.Smoke/bin/x64/Release/net10.0-windows10.0.26100.0/Deskvia.Smoke.dll'
    dotnet $test
    if ($LASTEXITCODE) { throw 'Local scenario failed' }
    if ($PublicServer) {
        dotnet $test --public $PublicServer
        if ($LASTEXITCODE) { throw 'WSS scenario failed' }
    }
} finally { Pop-Location }
