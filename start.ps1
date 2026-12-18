# One-command local start. Data lives in Supabase (PostgreSQL); set DATABASE_URL in .env first.
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
$dbLine = Select-String -Path .env -Pattern '^DATABASE_URL=postgresql' -Quiet
if (-not $dbLine -or (Select-String -Path .env -Pattern '<password>|<project-ref>' -Quiet)) {
  Write-Host "Set DATABASE_URL in .env to your Supabase Session pooler connection string first (see .env.example)." -ForegroundColor Yellow
  exit 1
}
if (-not (Test-Path .venv)) {
  python -m venv .venv
  .\.venv\Scripts\pip install -r backend\requirements.txt
}
if (-not (Test-Path frontend\node_modules)) { Push-Location frontend; npm install; Pop-Location }
$env:PYTHONPATH = "."
Start-Process -NoNewWindow .\.venv\Scripts\python -ArgumentList "-m","uvicorn","backend.main:app","--host","0.0.0.0","--port","8000"
Push-Location frontend; npx vite --host 0.0.0.0 --port 5173; Pop-Location
