# One-command local start (no Docker). First run creates the venv, installs deps and seeds demo data.
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
if (-not (Test-Path .venv)) {
  python -m venv .venv
  .\.venv\Scripts\pip install -r backend\requirements.txt
}
if (-not (Test-Path frontend\node_modules)) { Push-Location frontend; npm install; Pop-Location }
$env:PYTHONPATH = "."
if (-not (Test-Path checkit.db)) { .\.venv\Scripts\python -m seed.synthetic_data }
Start-Process -NoNewWindow .\.venv\Scripts\python -ArgumentList "-m","uvicorn","backend.main:app","--host","0.0.0.0","--port","8000"
Push-Location frontend; npx vite --host 0.0.0.0 --port 5173; Pop-Location
