# Bootstrap Supabase from desk Excel export (run on your PC, not on Render Free shell).
#
# Prerequisites:
#   - Python venv with: pip install -r requirements-web.txt
#   - gym_members_export.xlsx in project root (or pass -ExportPath)
#   - Supabase Session pooler DATABASE_URL
#
# Usage (from project root):
#   .\scripts\bootstrap_web_db.ps1 -DatabaseUrl "postgresql://..." -ExcelPassword "secret"
#   .\scripts\bootstrap_web_db.ps1 -DatabaseUrl "postgresql://..." -ExcelPassword "secret" -SkipRestore

param(
    [Parameter(Mandatory = $true)]
    [string]$DatabaseUrl,

    [Parameter(Mandatory = $true)]
    [string]$ExcelPassword,

    [string]$ExportPath = "gym_members_export.xlsx",

    [string]$Python = "",

    [switch]$SkipRestore,

    [switch]$KeepCrm
)

$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)

if (-not $Python) {
    if (Test-Path ".\.venv\Scripts\python.exe") { $Python = ".\.venv\Scripts\python.exe" }
    elseif (Test-Path ".\.venv32\Scripts\python.exe") { $Python = ".\.venv32\Scripts\python.exe" }
    else { $Python = "python" }
}

if (-not (Test-Path $ExportPath) -and -not $SkipRestore) {
    Write-Error "Export file not found: $ExportPath (export from desk app first, or pass -SkipRestore)"
}

$env:DATABASE_URL = $DatabaseUrl
$env:DATABASE_SSL_REQUIRE = "True"
$env:EXCEL_PASSWORD = $ExcelPassword
$env:DEBUG = "False"
$env:VisionFitnessGYM_PACKAGING = ""

Write-Host "==== migrate ====" -ForegroundColor Cyan
& $Python manage.py migrate --noinput
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

if (-not $SkipRestore) {
    Write-Host "==== restore_from_export ====" -ForegroundColor Cyan
    $args = @("manage.py", "restore_from_export", "--path", $ExportPath, "--yes")
    if ($KeepCrm) { $args += "--keep-crm" }
    & $Python @args
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

Write-Host "==== setup_users (--keep-existing) ====" -ForegroundColor Cyan
& $Python manage.py setup_users --keep-existing
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host "Done. Log into the Render URL with your desk credentials (or DEVELOPER_* from .env)." -ForegroundColor Green
