# Rasterize the original vector mark with Windows' WPF renderer.
param([Parameter(Mandatory)][string]$Assets)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName PresentationCore,WindowsBase
[xml]$svg = Get-Content -Raw -LiteralPath "$PSScriptRoot\deskvia.svg"
Copy-Item -LiteralPath "$PSScriptRoot\deskvia.svg" -Destination "$Assets\osmium_logo.svg"
$sizes = @(16,20,24,32,40,48,64,96,128,256)
$frames = foreach ($size in $sizes) {
    $drawing = [Windows.Media.DrawingVisual]::new()
    $dc = $drawing.RenderOpen()
    $dc.PushTransform([Windows.Media.ScaleTransform]::new($size/64, $size/64))
    foreach ($path in $svg.svg.path) {
        $dc.DrawGeometry([Windows.Media.BrushConverter]::new().ConvertFromString($path.fill),
            $null, [Windows.Media.Geometry]::Parse($path.d))
    }
    $dc.Pop()
    $dc.Close()
    $bitmap = [Windows.Media.Imaging.RenderTargetBitmap]::new($size,$size,96,96,[Windows.Media.PixelFormats]::Pbgra32)
    $bitmap.Render($drawing)
    $encoder = [Windows.Media.Imaging.PngBitmapEncoder]::new()
    $encoder.Frames.Add([Windows.Media.Imaging.BitmapFrame]::Create($bitmap))
    $stream = [IO.MemoryStream]::new()
    $encoder.Save($stream)
    ,$stream.ToArray()
    $stream.Dispose()
}
[IO.File]::WriteAllBytes("$Assets\osmium_logo.png",$frames[-1])
$writer = [IO.BinaryWriter]::new([IO.File]::Create("$Assets\osmium.ico"))
try {
    $writer.Write([uint16]0)
    $writer.Write([uint16]1)
    $writer.Write([uint16]$sizes.Count)
    $offset = 6 + 16*$sizes.Count
    for ($i=0; $i -lt $sizes.Count; $i++) {
        $edge = $sizes[$i] % 256
        $writer.Write([byte[]]@($edge,$edge,0,0))
        $writer.Write([uint16]1)
        $writer.Write([uint16]32)
        $writer.Write([int]$frames[$i].Length)
        $writer.Write([int]$offset)
        $offset += $frames[$i].Length
    }
    foreach ($frame in $frames) { $writer.Write([byte[]]$frame) }
} finally { $writer.Dispose() }
