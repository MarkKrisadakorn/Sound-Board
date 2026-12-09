# Build dist\SoundBoard\SoundBoard.exe (PyInstaller, onedir) and dist\SoundBoard-Setup.exe (Inno Setup 6).
# Usage (from anywhere):  powershell -ExecutionPolicy Bypass -File build\build.ps1
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

Write-Host "==> Tests"
python -m pytest -q
if ($LASTEXITCODE -ne 0) { throw "tests failed" }

Write-Host "==> Icon"
python build\make_icon.py

Write-Host "==> PyInstaller"
python -m PyInstaller build\soundboard.spec --noconfirm --distpath dist --workpath build\build
if ($LASTEXITCODE -ne 0) { throw "pyinstaller failed" }

Write-Host "==> Inno Setup"
$iscc = @(
    "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe",
    "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
    "$env:ProgramFiles\Inno Setup 6\ISCC.exe"
) | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $iscc) {
    $cmd = Get-Command ISCC.exe -ErrorAction SilentlyContinue
    if ($cmd) { $iscc = $cmd.Source }
}
if (-not $iscc) {
    Write-Warning "ISCC.exe not found. Install Inno Setup 6 (winget install JRSoftware.InnoSetup), then re-run."
    Write-Host "App folder is ready: dist\SoundBoard\SoundBoard.exe"
    exit 0
}
$version = (python -c "import sys; sys.path.insert(0, 'src'); import soundboard; print(soundboard.__version__)").Trim()
& $iscc "/DAppVersion=$version" build\installer.iss
if ($LASTEXITCODE -ne 0) { throw "ISCC failed" }
# checksum used by the in-app updater to verify the download
$hash = (Get-FileHash dist\SoundBoard-Setup.exe -Algorithm SHA256).Hash.ToLower()
Set-Content -Path dist\SoundBoard-Setup.exe.sha256 -Value "$hash  SoundBoard-Setup.exe" -Encoding ascii -NoNewline
Write-Host "Done: dist\SoundBoard-Setup.exe (version $version)"
