# Deeper UI reference analysis: exact palette + accurate colour-family map.
param(
  [Parameter(Mandatory = $true)][string]$Path,
  [int]$Cols = 110
)

Add-Type -AssemblyName System.Drawing

$img = [System.Drawing.Image]::FromFile((Resolve-Path $Path).Path)
$W = $img.Width; $H = $img.Height
$bmp = New-Object System.Drawing.Bitmap $W, $H
$gfx = [System.Drawing.Graphics]::FromImage($bmp)
$gfx.DrawImage($img, 0, 0, $W, $H)
$gfx.Dispose()

Write-Output "FILE : $Path"
Write-Output "SIZE : ${W} x ${H}"
Write-Output ''

# --- exact colour histogram -------------------------------------------------
$hist = @{}
$stepY = [math]::Max(1, [int]($H / 500))
$sampled = 0
for ($y = 0; $y -lt $H; $y += $stepY) {
  for ($x = 0; $x -lt $W; $x += $stepY) {
    $p = $bmp.GetPixel($x, $y)
    $k = ('{0:X2}{1:X2}{2:X2}' -f $p.R, $p.G, $p.B)
    if ($hist.ContainsKey($k)) { $hist[$k]++ } else { $hist[$k] = 1 }
    $sampled++
  }
}

Write-Output 'EXACT PALETTE (top 14 non-white/non-black):'
$hist.GetEnumerator() |
  Where-Object { $_.Key -ne 'FFFFFF' -and $_.Key -ne '000000' } |
  Sort-Object Value -Descending | Select-Object -First 14 | ForEach-Object {
    $r = [Convert]::ToInt32($_.Key.Substring(0, 2), 16)
    $g = [Convert]::ToInt32($_.Key.Substring(2, 2), 16)
    $b = [Convert]::ToInt32($_.Key.Substring(4, 2), 16)
    $max = [math]::Max($r, [math]::Max($g, $b)); $min = [math]::Min($r, [math]::Min($g, $b))
    $sat = if ($max -eq 0) { 0 } else { [math]::Round(($max - $min) / $max, 2) }
    $lum = [math]::Round((0.299 * $r + 0.587 * $g + 0.114 * $b) / 255, 2)
    '{0}  #{1}  sat={2,-4} lum={3,-4} {4,5}%' -f $_.Key, $_.Key, $sat, $lum, [math]::Round(100 * $_.Value / $sampled, 2)
  }
Write-Output ''
Write-Output ('  white #FFFFFF : {0}%' -f [math]::Round(100 * $hist['FFFFFF'] / $sampled, 2))
Write-Output ('  black #000000 : {0}%' -f [math]::Round(100 * $hist['000000'] / $sampled, 2))
Write-Output ''

# --- accurate colour-family map ---------------------------------------------
function Get-Charset([int]$r, [int]$g, [int]$b) {
  $max = [math]::Max($r, [math]::Max($g, $b)); $min = [math]::Min($r, [math]::Min($g, $b))
  $v = $max; $s = if ($max -eq 0) { 0 } else { ($max - $min) / $max }

  if ($s -lt 0.18) {
    if ($v -lt 45) { return '#' }
    if ($v -lt 100) { return '=' }
    if ($v -lt 160) { return '-' }
    if ($v -lt 215) { return ':' }
    return '.'
  }
  if ($r -ge $g -and $r -ge $b) {
    if ($g -gt ($b + 20)) { if ($v -lt 100) { return 'B' } else { return 'O' } }
    if ($g -gt ($b + 10)) { return 'Y' }
    return 'R'
  }
  if ($g -ge $r -and $g -ge $b) {
    if ($b -gt ($r + 20)) { return 'T' }
    if ($v -lt 100) { return 'G' } else { return 'g' }
  }
  # blue dominant
  if (($b - $g) -gt 60) { if ($v -lt 130) { return 'B' } else { return 'b' } }  # vivid blue
  if ($v -lt 75) { return 'B' }
  if ($v -lt 145) { return 'b' }
  return 'c'
}

$cellH = [math]::Max(1, [math]::Round($Cols * ($H / $W) / 2.0))
$rows = [int][math]::Floor($H / $cellH)
Write-Output "LAYOUT MAP ($Cols x $rows):"
Write-Output '  B=navy b=vivid-blue c=light-blue T=teal G=green g=lt-green Y=yellow O=orange R=red'
Write-Output '  #=black ==dark-grey -=grey :=light-grey .=white'

for ($ry = 0; $ry -lt $rows; $ry++) {
  $line = ''
  $y0 = $ry * $cellH; $y1 = [math]::Min($H, $y0 + $cellH)
  for ($rx = 0; $rx -lt $Cols; $rx++) {
    $x0 = [int][math]::Round($rx * $W / $Cols); $x1 = [int][math]::Round(($rx + 1) * $W / $Cols)
    if ($x1 -le $x0) { $x1 = $x0 + 1 }
    $sr = 0; $sg = 0; $sb = 0; $n = 0
    for ($y = $y0; $y -lt $y1; $y += 2) {
      for ($x = $x0; $x -lt $x1; $x += 2) { $p = $bmp.GetPixel($x, $y); $sr += $p.R; $sg += $p.G; $sb += $p.B; $n++ }
    }
    if ($n -eq 0) { $line += ' '; continue }
    $line += Get-Charset ([int]($sr / $n)) ([int]($sg / $n)) ([int]($sb / $n))
  }
  '{0,3} |{1}' -f $ry, $line
}

$bmp.Dispose(); $img.Dispose()
