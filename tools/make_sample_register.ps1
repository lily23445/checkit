param([string]$Json = "templates/_sheet.json", [string]$Out = "templates/sample_register.png")
# Draws a register sheet: printed roll numbers and names, handwritten-style P/A marks (Segoe Print).
Add-Type -AssemblyName System.Drawing
$d = Get-Content $Json -Raw | ConvertFrom-Json
$rowH = 46; $W = 1240; $H = 220 + $rowH * $d.rows.Count
$bmp = New-Object System.Drawing.Bitmap $W, $H
$g = [System.Drawing.Graphics]::FromImage($bmp)
$g.SmoothingMode = "AntiAlias"; $g.TextRenderingHint = "AntiAliasGridFit"
$g.Clear([System.Drawing.Color]::FromArgb(252, 250, 244))
$ink = New-Object System.Drawing.SolidBrush ([System.Drawing.Color]::FromArgb(30, 30, 40))
$pen = New-Object System.Drawing.Pen ([System.Drawing.Color]::FromArgb(170, 170, 185)), 1
$blue = New-Object System.Drawing.SolidBrush ([System.Drawing.Color]::FromArgb(25, 45, 140))
$fTitle = New-Object System.Drawing.Font "Arial", 26, ([System.Drawing.FontStyle]::Bold)
$fHead = New-Object System.Drawing.Font "Arial", 17, ([System.Drawing.FontStyle]::Bold)
$fBody = New-Object System.Drawing.Font "Arial", 18
$fHand = New-Object System.Drawing.Font "Segoe Print", 20, ([System.Drawing.FontStyle]::Bold)
$g.DrawString("Attendance Register - " + $d.title, $fTitle, $ink, 60, 40)
$g.DrawString("Date: " + $d.date, $fBody, $ink, 60, 92)
$y = 160
$g.DrawString("No", $fHead, $ink, 60, $y); $g.DrawString("Roll No", $fHead, $ink, 150, $y)
$g.DrawString("Name", $fHead, $ink, 420, $y); $g.DrawString("Mark", $fHead, $ink, 1010, $y)
$g.DrawLine($pen, 50, $y + 40, $W - 50, $y + 40)
$y += 50
foreach ($r in $d.rows) {
  $g.DrawString([string]$r.n, $fBody, $ink, 60, $y)
  $g.DrawString($r.roll, $fBody, $ink, 150, $y)
  $g.DrawString($r.name, $fBody, $ink, 420, $y)
  $g.DrawString($r.mark, $fHand, $blue, 1025 + (Get-Random -Minimum -6 -Maximum 8), $y - 8 + (Get-Random -Minimum -3 -Maximum 4))
  $g.DrawLine($pen, 50, $y + $rowH - 6, $W - 50, $y + $rowH - 6)
  $y += $rowH
}
$bmp.Save((Join-Path (Get-Location) $Out), [System.Drawing.Imaging.ImageFormat]::Png)
"saved $Out ($W x $H)"
