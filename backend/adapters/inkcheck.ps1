param([Parameter(Mandatory = $true)][string]$Path, [Parameter(Mandatory = $true)][string]$Rects)
# For each rectangle "x,y,w,h;..." print the share of dark (ink) pixels. Used to tell blank cells from unread marks.
Add-Type -AssemblyName System.Drawing
$bmp = [System.Drawing.Bitmap]::FromFile($Path)
$out = foreach ($r in $Rects.Split(";")) {
  $c = $r.Split(",") | ForEach-Object { [int]$_ }
  $dark = 0; $n = 0
  for ($y = [Math]::Max(0, $c[1]); $y -lt [Math]::Min($bmp.Height, $c[1] + $c[3]); $y += 2) {
    for ($x = [Math]::Max(0, $c[0]); $x -lt [Math]::Min($bmp.Width, $c[0] + $c[2]); $x += 2) {
      $p = $bmp.GetPixel($x, $y); $n++
      if (($p.R + $p.G + $p.B) -lt 330) { $dark++ }
    } }
  if ($n -gt 0) { [Math]::Round($dark / $n, 4) } else { 0 }
}
$bmp.Dispose()
ConvertTo-Json @($out) -Compress
