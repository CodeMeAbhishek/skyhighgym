# Copy local SQLite desk data into Supabase (Render DATABASE_URL).
# Preserves members, payments, roles, users, CRM, audit logs, etc.
#
# Usage (from project root):
#   .\scripts\copy_desk_db_to_web.ps1
#   .\scripts\copy_desk_db_to_web.ps1 -DatabaseUrl "postgresql://..."

param(
    [string]$DatabaseUrl = "",
    [string]$Snapshot = "desk_snapshot.json"
)

$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)

if (-not $DatabaseUrl) {
    if ($env:DATABASE_URL) { $DatabaseUrl = $env:DATABASE_URL }
    else {
        $line = Get-Content ".env" -ErrorAction Stop | Where-Object { $_ -match '^\s*DATABASE_URL\s*=' } | Select-Object -First 1
        if (-not $line) { Write-Error "DATABASE_URL not set. Pass -DatabaseUrl or put it in .env" }
        $DatabaseUrl = ($line -split '=', 2)[1].Trim().Trim('"').Trim("'")
    }
}

Write-Host "==== 1) dump from local SQLite ====" -ForegroundColor Cyan
$env:VisionFitnessGYM_FORCE_SQLITE = "1"
$env:PYTHONUTF8 = "1"
$env:PYTHONIOENCODING = "utf-8"
Remove-Item Env:DATABASE_URL -ErrorAction SilentlyContinue
py -3 manage.py dumpdata contenttypes auth.Permission auth.User auth.Group members crm --natural-foreign --natural-primary --indent 2 --output $Snapshot
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
Remove-Item Env:VisionFitnessGYM_FORCE_SQLITE -ErrorAction SilentlyContinue

if (-not (Test-Path $Snapshot)) { Write-Error "Snapshot not created: $Snapshot" }
$size = (Get-Item $Snapshot).Length
Write-Host "Wrote $Snapshot ($size bytes)" -ForegroundColor Green

Write-Host "==== 2) flush + load into Supabase ====" -ForegroundColor Cyan
$env:DATABASE_URL = $DatabaseUrl
$env:DATABASE_SSL_REQUIRE = "True"
$env:DEBUG = "False"
# Avoid post_migrate re-seeding roles/CRM that conflict with loaddata
$env:VisionFitnessGYM_SKIP_SEED = "1"

py -3 manage.py migrate --noinput
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
py -3 manage.py flush --noinput
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
py -3 manage.py loaddata $Snapshot
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
Remove-Item Env:VisionFitnessGYM_SKIP_SEED -ErrorAction SilentlyContinue
# Preserve Admin/Staff usernames+passwords from the desk dump; only fill gaps / sync developer env passwords
py -3 manage.py setup_users --keep-existing
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host "==== 3) verify counts on Postgres ====" -ForegroundColor Cyan
py -3 manage.py shell -c "from django.contrib.auth import get_user_model; from members.models import Member, MemberMembership, PaymentHistory; U=get_user_model(); print('users', U.objects.count()); print('members', Member.objects.count()); print('memberships', MemberMembership.objects.count()); print('payments', PaymentHistory.objects.count())"
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host "Done. Desk data is on Supabase. Log in at https://visionfitness.onrender.com" -ForegroundColor Green
Write-Host "Snapshot left at $Snapshot (gitignored; delete when done)." -ForegroundColor Yellow
