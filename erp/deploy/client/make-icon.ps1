# Deseneaza iconita DM (ca logo-ul din aplicatie) si o salveaza ca dm.ico, cu imagini PNG de 256, 48, 32 si 16 px.
# Se ruleaza o singura data, pe calculatorul de dezvoltare; dm.ico se pastreaza in depozit.
Add-Type -AssemblyName System.Drawing
$out = Join-Path $PSScriptRoot "dm.ico"

function Draw-Logo([int]$size) {
    $bmp = New-Object System.Drawing.Bitmap $size, $size
    $g = [System.Drawing.Graphics]::FromImage($bmp)
    $g.SmoothingMode = "AntiAlias"
    $g.Clear([System.Drawing.Color]::Transparent)
    $k = $size / 64.0
    # Patratul rotunjit inchis la culoare
    $r = 16 * $k
    $path = New-Object System.Drawing.Drawing2D.GraphicsPath
    $path.AddArc(0, 0, 2 * $r, 2 * $r, 180, 90)
    $path.AddArc($size - 2 * $r, 0, 2 * $r, 2 * $r, 270, 90)
    $path.AddArc($size - 2 * $r, $size - 2 * $r, 2 * $r, 2 * $r, 0, 90)
    $path.AddArc(0, $size - 2 * $r, 2 * $r, 2 * $r, 90, 90)
    $path.CloseFigure()
    $g.FillPath((New-Object System.Drawing.SolidBrush ([System.Drawing.Color]::FromArgb(20, 20, 22))), $path)
    # Litera D (semicerc alb)
    $s = 0.8 * $k
    $ox = 6 * $k; $oy = 6 * $k
    $white = New-Object System.Drawing.SolidBrush ([System.Drawing.Color]::White)
    $d = New-Object System.Drawing.Drawing2D.GraphicsPath
    $d.AddLine([single]($ox + 6 * $s), [single]($oy + 14 * $s), [single]($ox + 13 * $s), [single]($oy + 14 * $s))
    $d.AddArc([single]($ox - 5 * $s), [single]($oy + 14 * $s), [single](36 * $s), [single](36 * $s), 270, 180)
    $d.AddLine([single]($ox + 13 * $s), [single]($oy + 50 * $s), [single]($ox + 6 * $s), [single]($oy + 50 * $s))
    $d.CloseFigure()
    $g.FillPath($white, $d)
    # Litera M: doua arcuri, alb si violet
    $penW = 8 * $s
    $whitePen = New-Object System.Drawing.Pen ([System.Drawing.Color]::White), $penW
    $violetPen = New-Object System.Drawing.Pen ([System.Drawing.Color]::FromArgb(140, 112, 255)), $penW
    foreach ($pair in @(@(34, $whitePen), @(46, $violetPen))) {
        $x = $pair[0]; $pen = $pair[1]
        $m = New-Object System.Drawing.Drawing2D.GraphicsPath
        $m.AddLine([single]($ox + $x * $s), [single]($oy + 50 * $s), [single]($ox + $x * $s), [single]($oy + 22 * $s))
        $m.AddArc([single]($ox + $x * $s), [single]($oy + 16 * $s), [single](12 * $s), [single](12 * $s), 180, 180)
        $m.AddLine([single]($ox + ($x + 12) * $s), [single]($oy + 22 * $s), [single]($ox + ($x + 12) * $s), [single]($oy + 50 * $s))
        $g.DrawPath($pen, $m)
    }
    $g.Dispose()
    return $bmp
}

$sizes = 256, 48, 32, 16
$images = foreach ($size in $sizes) {
    $bmp = Draw-Logo $size
    $ms = New-Object System.IO.MemoryStream
    $bmp.Save($ms, [System.Drawing.Imaging.ImageFormat]::Png)
    $bmp.Dispose()
    , $ms.ToArray()
}

# Fisierul .ico: antet, cate o intrare pe imagine, apoi imaginile PNG.
$fs = [System.IO.File]::Create($out)
$w = New-Object System.IO.BinaryWriter $fs
$w.Write([UInt16]0); $w.Write([UInt16]1); $w.Write([UInt16]$sizes.Count)
$offset = 6 + 16 * $sizes.Count
for ($i = 0; $i -lt $sizes.Count; $i++) {
    $size = $sizes[$i]; $data = $images[$i]
    $w.Write([byte]($(if ($size -ge 256) { 0 } else { $size })))
    $w.Write([byte]($(if ($size -ge 256) { 0 } else { $size })))
    $w.Write([byte]0); $w.Write([byte]0)
    $w.Write([UInt16]1); $w.Write([UInt16]32)
    $w.Write([UInt32]$data.Length); $w.Write([UInt32]$offset)
    $offset += $data.Length
}
foreach ($data in $images) { $w.Write($data) }
$w.Close()
Write-Output "Iconita: $out"
