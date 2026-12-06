$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$python = Join-Path $root ".venv\Scripts\python.exe"
$pyinstaller = Join-Path $root ".venv\Scripts\pyinstaller.exe"
$distDir = Join-Path $root "dist\FaceTrackHR"

if (!(Test-Path $python)) {
    throw "Virtual environment not found: $python"
}

if (!(Test-Path $pyinstaller)) {
    & $python -m pip install pyinstaller
}

Push-Location $root
try {
    & $pyinstaller --noconfirm --clean "FaceTrackHR.spec"

    New-Item -ItemType Directory -Force (Join-Path $distDir "instance") | Out-Null
    if (Test-Path "instance\app.db") {
        Copy-Item "instance\app.db" (Join-Path $distDir "instance\app.db") -Force
    }

    New-Item -ItemType Directory -Force (Join-Path $distDir "uploads") | Out-Null
    if (Test-Path "uploads") {
        Copy-Item "uploads\*" (Join-Path $distDir "uploads") -Force -ErrorAction SilentlyContinue
    }

    Write-Host "Built: $distDir\FaceTrackHR.exe"
}
finally {
    Pop-Location
}
