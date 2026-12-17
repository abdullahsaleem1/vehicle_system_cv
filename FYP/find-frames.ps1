# Locate strongly-blue frame regions (the mockup outlines) in an image.
# Prints the bounding boxes so each screen can be cropped and OCR'd alone.
param(
  [Parameter(Mandatory = $true)][string]$Path
)

Add-Type -AssemblyName System.Drawing
$img = [System.Drawing.Image]::FromFile((Resolve-Path $Path).Path)
$W = $img.Width; $H = $img.Height
$bmp = New-Object System.Drawing.Bitmap $W, $H
$g = [System.Drawing.Graphics]::FromImage($bmp)
$g.DrawImage($img, 0, 0, $W, $H)
$g.Dispose()

# Column profile: how many saturated-blue pixels per column.
$colHit = New-Object int[] $W
$rowHit = New-Object int[] $H
$total = 0
for ($y = 0; $y -lt $H; $y += 2) {
  for ($x = 0; $x -lt $W; $x += 2) {
    $p = $bmp.GetPixel($x, $y)
    $max = [math]::Max($p.R, [math]::Max($p.G, $p.B))
    $min = [math]::Min($p.R, [math]::Min($p.G, $p.B))
    if ($max -eq 0) { continue }
    $sat = ($max - $min) / $max
    # vivid blue: blue dominant AND clearly more blue than green
    if ($sat -gt 0.45 -and $p.B -ge $p.G -and ($p.B - $p.G) -gt 60 -and $p.R -lt $p.G + 40) {
      $colHit[$x]++; $rowHit[$y]++; $total++
    }
  }
}

Write-Output "BLUE PIXELS SAMPLED: $total"
Write-Output ''
Write-Output 'Column runs with blue (candidate mockup x-bounds):'
$inRun = $false; $start = 0
for ($x = 0; $x -lt $W; $x++) {
  $hit = $colHit[$x] -gt 3
  if ($hit -and -not $inRun) { $inRun = $true; $start = $x }
  elseif (-not $hit -and $inRun) { $inRun = $false; if (($x - $start) -gt 20) { Write-Output "  x: $start .. $($x - 1)   (w=$($x - $start))" } }
}
if ($inRun) { Write-Output "  x: $start .. $($W - 1)" }

Write-Output ''
Write-Output 'Row runs with blue (candidate mockup y-bounds):'
$inRun = $false; $start = 0
for ($y = 0; $y -lt $H; $y++) {
  $hit = $rowHit[$y] -gt 3
  if ($hit -and -not $inRun) { $inRun = $true; $start = $y }
  elseif (-not $hit -and $inRun) { $inRun = $false; if (($y - $start) -gt 15) { Write-Output "  y: $start .. $($y - 1)   (h=$($y - $start))" } }
}
if ($inRun) { Write-Output "  y: $start .. $($H - 1)" }

$bmp.Dispose(); $img.Dispose()
