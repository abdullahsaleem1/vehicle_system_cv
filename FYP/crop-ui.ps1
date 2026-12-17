# Crop regions out of an image so OCR can read each mockup separately.
# Usage: powershell -File crop-ui.ps1 <src> <outDir> "x,y,w,h" "x,y,w,h" ...
param(
  [Parameter(Mandatory = $true)][string]$Src,
  [Parameter(Mandatory = $true)][string]$OutDir,
  [Parameter(Mandatory = $true)][string]$Regions
)

Add-Type -AssemblyName System.Drawing

$img = [System.Drawing.Image]::FromFile((Resolve-Path $Src).Path)
New-Item -ItemType Directory -Force -Path $OutDir | Out-Null

$i = 0
foreach ($r in ($Regions -split ';')) {
  if ([string]::IsNullOrWhiteSpace($r)) { continue }
  $p = $r -split ','
  $x = [int]$p[0]; $y = [int]$p[1]; $w = [int]$p[2]; $h = [int]$p[3]
  $x = [math]::Max(0, [math]::Min($x, $img.Width - 1))
  $y = [math]::Max(0, [math]::Min($y, $img.Height - 1))
  $w = [math]::Min($w, $img.Width - $x)
  $h = [math]::Min($h, $img.Height - $y)

  $rect = New-Object System.Drawing.Rectangle $x, $y, $w, $h
  $crop = New-Object System.Drawing.Bitmap $w, $h
  $g = [System.Drawing.Graphics]::FromImage($crop)
  $g.DrawImage($img, (New-Object System.Drawing.Rectangle 0, 0, $w, $h), $rect, [System.Drawing.GraphicsUnit]::Pixel)
  $g.Dispose()

  # 3x upscale + sharpen-ish: small UI text OCRs far better when enlarged.
  $big = New-Object System.Drawing.Bitmap ($w * 3), ($h * 3)
  $g2 = [System.Drawing.Graphics]::FromImage($big)
  $g2.InterpolationMode = [System.Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic
  $g2.DrawImage($crop, 0, 0, ($w * 3), ($h * 3))
  $g2.Dispose()

  $out = Join-Path $OutDir ("region{0}_{1}x{2}.png" -f $i, $w, $h)
  $big.Save($out, [System.Drawing.Imaging.ImageFormat]::Png)
  Write-Output "region$i -> $out  (${w}x${h} @ $x,$y)"
  $big.Dispose(); $crop.Dispose()
  $i++
}

$img.Dispose()
