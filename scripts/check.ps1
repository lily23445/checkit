# Run before every merge or push:  .\scripts\check.ps1
# Unit tests, a compile check of the backend, and a production build of the frontend.
# Needs no database: tests never connect to Supabase.
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)
$py = ".\.venv\Scripts\python.exe"
if (-not (Test-Path $py)) { Write-Host "Run .\start.ps1 once first (it creates .venv)." -ForegroundColor Yellow; exit 1 }
$failed = @()
# From here every step is judged by its exit code. Tools such as Vite print warnings (e.g. bundle size)
# on stderr, and under "Stop" Windows PowerShell turns that text into a fatal error and aborts the run.
$ErrorActionPreference = "Continue"

Write-Host "`n[1/4] Whitespace/conflict markers" -ForegroundColor Cyan
git diff --check HEAD; if ($LASTEXITCODE) { $failed += "conflict markers or trailing whitespace" }
if (Select-String -Path backend\**\*.py, frontend\src\**\*.jsx -Pattern '^(<<<<<<<|>>>>>>>)' -Quiet) { $failed += "merge conflict markers" }

Write-Host "`n[2/4] Backend compiles" -ForegroundColor Cyan
& $py -m compileall -q backend seed; if ($LASTEXITCODE) { $failed += "backend compile" }

Write-Host "`n[3/4] Unit tests" -ForegroundColor Cyan
$env:RUN_SCHEDULER = "false"
& $py -m pytest -q tests; if ($LASTEXITCODE) { $failed += "tests" }

Write-Host "`n[4/4] Frontend build" -ForegroundColor Cyan
Push-Location frontend
npx vite build --outDir "$env:TEMP\checkit-build-check" --emptyOutDir --logLevel warn; if ($LASTEXITCODE) { $failed += "frontend build" }
Pop-Location

if ($failed.Count) { Write-Host "`nNOT READY TO MERGE: $($failed -join ', ')" -ForegroundColor Red; exit 1 }
Write-Host "`nAll checks passed. Safe to merge." -ForegroundColor Green
