# Start the real LAN ADMS receiver (skyhighgym-punch) for local Skyhigh desk.
# Gym app must already be running on :8000.

$PunchRoot = "C:\Clients\skyhighgym-punch"
$Script = Join-Path $PunchRoot "scripts\run_real_local_adms.ps1"
if (-not (Test-Path $Script)) {
    Write-Error "Punch app not found at $PunchRoot"
}
& $Script
