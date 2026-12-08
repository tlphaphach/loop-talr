param(
    [switch]$SkipFrontendBuild
)

$ErrorActionPreference = "Stop"
$RootDir = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location $RootDir

if (-not $SkipFrontendBuild) {
    Write-Host "[1/4] Building frontend production bundle..."
    Push-Location (Join-Path $RootDir "frontend")
    npm ci
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    npm run build
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    Pop-Location
}

Write-Host "[2/4] Building LoopTalr.exe with PyInstaller..."
$PythonExe = Join-Path $RootDir ".venv\Scripts\python.exe"
if (-not (Test-Path $PythonExe)) {
    $PythonExe = "python"
}
& $PythonExe -m PyInstaller --noconfirm --clean (Join-Path $RootDir "packaging\looptalr.spec")
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host "[3/4] Creating portable ZIP..."
$BundleDir = Join-Path $RootDir "dist\LoopTalr"
$ZipPath = Join-Path $RootDir "dist\LoopTalr-windows-portable.zip"
if (Test-Path $ZipPath) { Remove-Item $ZipPath -Force }
Compress-Archive -Path "$BundleDir\*" -DestinationPath $ZipPath -Force
Write-Host "Created: $ZipPath"

Write-Host "[4/4] Checking for WiX v4 CLI (optional MSI build)..."
$WixCmd = Get-Command wix -ErrorAction SilentlyContinue
if ($WixCmd) {
    $MsiPath = Join-Path $RootDir "dist\LoopTalr-windows.msi"
    $IconPath = Join-Path $RootDir "assets\icon.ico"
    if (Test-Path $MsiPath) { Remove-Item $MsiPath -Force }
    & wix build (Join-Path $RootDir "packaging\looptalr.wxs") -d "SourceDir=$BundleDir" -d "IconPath=$IconPath" -o $MsiPath
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    Write-Host "Created: $MsiPath"
} else {
    Write-Host "WiX v4 ('wix') not found on PATH; skipping .msi creation (portable .zip is ready)."
}
