# Build VFG as a 32-bit (x86) Windows EXE for clients on 32-bit Windows.
#
# Prerequisites:
#   1. Install Python 3.11 Windows installer (32-bit) from
#      https://www.python.org/downloads/release/python-3119/
#      (scroll to "Windows installer (32-bit)")
#   2. During install, enable "Add python.exe to PATH" OR note the install path
#      (typical: C:\Users\<you>\AppData\Local\Programs\Python\Python311-32\python.exe)
#
# Usage (PowerShell, from project root):
#   .\build_exe_32bit.ps1
#   .\build_exe_32bit.ps1 -Python32 "C:\Path\To\Python311-32\python.exe"
#
# Output:
#   dist\VisionFitnessGYM32\   (32-bit package — give this folder to 32-bit Windows clients)

param(
    [string]$Python32 = ""
)

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

function Write-Step($msg) {
    Write-Host ""
    Write-Host "==== $msg ====" -ForegroundColor Cyan
}

function Test-Is32BitPython([string]$py) {
    $arch = & $py -c "import struct; print(struct.calcsize('P') * 8)"
    return ($arch.Trim() -eq "32")
}

function Find-Python32 {
    if ($Python32 -and (Test-Path $Python32)) {
        return (Resolve-Path $Python32).Path
    }
    if ($env:VisionFitnessGYM_PYTHON32 -and (Test-Path $env:VisionFitnessGYM_PYTHON32)) {
        return (Resolve-Path $env:VisionFitnessGYM_PYTHON32).Path
    }

    $candidates = @(
        "$env:LOCALAPPDATA\Programs\Python\Python311-32\python.exe",
        "$env:LOCALAPPDATA\Programs\Python\Python311\python.exe",
        "$env:ProgramFiles(x86)\Python311-32\python.exe",
        "${env:ProgramFiles(x86)}\Python311-32\python.exe",
        "C:\Python311-32\python.exe",
        "C:\Python311\python.exe"
    )

    # Also ask Windows for all python.exe via where.exe
    try {
        $where = & where.exe python 2>$null
        if ($where) { $candidates = @($where) + $candidates }
    } catch {}

    foreach ($c in $candidates) {
        if (-not $c) { continue }
        if (-not (Test-Path $c)) { continue }
        try {
            if (Test-Is32BitPython $c) {
                return (Resolve-Path $c).Path
            }
        } catch {}
    }
    return $null
}

Write-Step "Locating 32-bit Python 3.11"
$py32 = Find-Python32
if (-not $py32) {
    Write-Host @"

ERROR: No 32-bit Python found.

Install Python 3.11 Windows installer (32-bit), then re-run:
  .\build_exe_32bit.ps1
Or pass the path:
  .\build_exe_32bit.ps1 -Python32 "C:\Users\YOU\AppData\Local\Programs\Python\Python311-32\python.exe"

Download:
  https://www.python.org/downloads/release/python-3119/
  -> Windows installer (32-bit)

"@ -ForegroundColor Red
    exit 1
}

$bits = & $py32 -c "import struct; print(struct.calcsize('P') * 8)"
$ver = & $py32 -c "import sys; print(sys.version.split()[0])"
Write-Host "Using: $py32  (Python $ver, ${bits}-bit)" -ForegroundColor Green
if ($bits.Trim() -ne "32") {
    Write-Host "ERROR: That interpreter is not 32-bit." -ForegroundColor Red
    exit 1
}

$venvDir = Join-Path $PSScriptRoot ".venv32"
$venvPython = Join-Path $venvDir "Scripts\python.exe"

Write-Step "Creating / refreshing 32-bit venv at .venv32"
if (-not (Test-Path $venvPython)) {
    & $py32 -m venv $venvDir
}
if (-not (Test-Path $venvPython)) {
    Write-Host "ERROR: Failed to create .venv32" -ForegroundColor Red
    exit 1
}
if (-not (Test-Is32BitPython $venvPython)) {
    Write-Host "ERROR: .venv32 is not 32-bit. Delete .venv32 and re-run." -ForegroundColor Red
    exit 1
}

Write-Step "Upgrading pip / wheel"
& $venvPython -m pip install --upgrade pip wheel setuptools

Write-Step "Installing EXE requirements (32-bit wheels)"
& $venvPython -m pip install -r (Join-Path $PSScriptRoot "requirements-exe.txt")
if ($LASTEXITCODE -ne 0) {
    Write-Host @"

pip install failed. On 32-bit Python some wheels may be unavailable.
Try again, or install Visual C++ Build Tools and retry.
If a specific package fails (e.g. cryptography/numpy), paste the pip error.

"@ -ForegroundColor Red
    exit 1
}

Write-Step "Building 32-bit EXE (dist\VisionFitnessGYM32)"
$env:VisionFitnessGYM_ARCH = "x86"
$env:PYTHONUTF8 = "1"
$env:PYTHONIOENCODING = "utf-8"
& $venvPython (Join-Path $PSScriptRoot "build_exe.py") --arch x86
if ($LASTEXITCODE -ne 0) {
    Write-Host "32-bit build failed." -ForegroundColor Red
    exit 1
}

Write-Step "Done"
Write-Host "Package: $(Join-Path $PSScriptRoot 'dist\VisionFitnessGYM32')" -ForegroundColor Green
Write-Host "Give the ENTIRE dist\VisionFitnessGYM32 folder to the 32-bit Windows client." -ForegroundColor Green
Write-Host "Keep dist\VisionFitnessGYM for 64-bit clients." -ForegroundColor Yellow
