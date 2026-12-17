# Extract the *design* palette: saturated brand colours plus distinct greys.
# Near-white anti-aliasing noise is filtered out so the real tokens stand out.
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

$hist = @{}
$stepY = [math]::Max(1, [int]($H / 600))
$n = 0
for ($y = 0; $y -lt $H; $y += $stepY) {
  for ($x = 0; $x -lt $W; $x += $stepY) {
    $p = $bmp.GetPixel($x, $y)
    $k = ('{0:X2}{1:X2}{2:X2}' -f $p.R, $p.G, $p.B)
    if ($hist.ContainsKey($k)) { $hist[$k]++ } else { $hist[$k] = 1 }
    $n++
  }
}

function Sat([string]$hex) {
  $r = [Convert]::ToInt32($hex.Substring(0, 2), 16)
  $g2 = [Convert]::ToInt32($hex.Substring(2, 2), 16)
  $b = [Convert]::ToInt32($hex.Substring(4, 2), 16)
  $mx = [math]::Max($r, [math]::Max($g2, $b)); $mn = [math]::Min($r, [math]::Min($g2, $b))
  if ($mx -eq 0) { return 0 }
  return ($mx - $mn) / $mx
}
function Lum([string]$hex) {
  $r = [Convert]::ToInt32($hex.Substring(0, 2), 16)
  $g2 = [Convert]::ToInt32($hex.Substring(2, 2), 16)
  $b = [Convert]::ToInt32($hex.Substring(4, 2), 16)
  return [math]::Round((0.299 * $r + 0.587 * $g2 + 0.114 * $b) / 255, 3)
}

Write-Output '=== SATURATED (BRAND) COLOURS ==='
$hist.GetEnumerator() |
  Where-Object { (Sat $_.Key) -gt 0.25 } |
  Sort-Object Value -Descending | Select-Object -First 16 | ForEach-Object {
    '{0}  #{1}  lum={2,-5} {3,6}%' -f $_.Key, $_.Key, (Lum $_.Key), [math]::Round(100 * $_.Value / $n, 2)
  }

Write-Output ''
Write-Output '=== NEUTRALS (greys / near-black) ==='
$hist.GetEnumerator() |
  Where-Object { (Sat $_.Key) -le 0.12 -and (Lum $_.Key) -lt 0.97 -and (Lum $_.Key) -gt 0.02 } |
  Sort-Object Value -Descending | Select-Object -First 12 | ForEach-Object {
    '{0}  #{1}  lum={2,-5} {3,6}%' -f $_.Key, $_.Key, (Lum $_.Key), [math]::Round(100 * $_.Value / $n, 2)
  }

$bmp.Dispose(); $img.Dispose()
