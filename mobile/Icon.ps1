# Render the Deskvia mark (windows/deskvia.svg) into the Android launcher icons and the in-app logo.
param([Parameter(Mandatory)][string]$Mobile)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName PresentationCore,WindowsBase
[xml]$svg = Get-Content -Raw -LiteralPath "$PSScriptRoot\..\windows\deskvia.svg"
$paths = @($svg.svg.path)

# Draw the 64-unit mark into a square PNG. $Inset is the share of the canvas left empty on each side;
# -GlyphOnly skips the blue tile so the adaptive icon background supplies it.
function Save-Mark([string]$Out, [int]$Size, [double]$Inset = 0, [switch]$GlyphOnly) {
    $drawing = [Windows.Media.DrawingVisual]::new()
    $dc = $drawing.RenderOpen()
    $scale = $Size * (1 - 2 * $Inset) / 64
    $dc.PushTransform([Windows.Media.TranslateTransform]::new($Size * $Inset, $Size * $Inset))
    $dc.PushTransform([Windows.Media.ScaleTransform]::new($scale, $scale))
    $shapes = if ($GlyphOnly) { $paths | Select-Object -Skip 1 } else { $paths }
    foreach ($p in $shapes) {
        $dc.DrawGeometry([Windows.Media.BrushConverter]::new().ConvertFromString($p.fill), $null, [Windows.Media.Geometry]::Parse($p.d))
    }
    $dc.Pop(); $dc.Pop(); $dc.Close()
    $bitmap = [Windows.Media.Imaging.RenderTargetBitmap]::new($Size, $Size, 96, 96, [Windows.Media.PixelFormats]::Pbgra32)
    $bitmap.Render($drawing)
    $encoder = [Windows.Media.Imaging.PngBitmapEncoder]::new()
    $encoder.Frames.Add([Windows.Media.Imaging.BitmapFrame]::Create($bitmap))
    $stream = [IO.File]::Create($Out)
    try { $encoder.Save($stream) } finally { $stream.Dispose() }
}

$res = Join-Path $Mobile 'android\app\src\main\res'
$densities = @{ mdpi = 1; hdpi = 1.5; xhdpi = 2; xxhdpi = 3; xxxhdpi = 4 }
foreach ($d in $densities.Keys) {
    $dir = Join-Path $res "mipmap-$d"
    if (!(Test-Path $dir)) { throw "Missing $dir" }
    # Legacy launchers show the whole tile; adaptive launchers mask a 108 dp layer to its central 66 dp.
    Save-Mark (Join-Path $dir 'ic_launcher.png') ([int](48 * $densities[$d])) 0.04
    Save-Mark (Join-Path $dir 'ic_launcher_foreground.png') ([int](108 * $densities[$d])) 0.27 -GlyphOnly
}
Save-Mark (Join-Path $Mobile 'assets\images\osmium_logo.png') 512
