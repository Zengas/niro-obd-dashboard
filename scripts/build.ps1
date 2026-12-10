<#
  Build the portable NiroDash package.
  Usage (from the project folder):   .\scripts\build.ps1
  Result: dist\NiroDash\NiroDash.exe  and  dist\NiroDash-portable-<version>.zip
#>
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$py = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $py)) { throw "Virtual environment not found. See README section 'Run from source'." }

Write-Host "1/4 Running tests..."
& $py -m pytest -q -p no:warnings
if ($LASTEXITCODE -ne 0) { throw "Tests failed - not building." }

Write-Host "2/4 Generating icon and simulator templates..."
& $py scripts\make_icon.py
Copy-Item assets\nirodash.ico src\nirodash\assets\nirodash.ico -Force
Copy-Item assets\nirodash.png src\nirodash\assets\nirodash.png -Force
& $py scripts\make_sim_templates.py

Write-Host "3/4 PyInstaller..."
& $py -m PyInstaller packaging\nirodash.spec --noconfirm --clean --distpath dist --workpath build\out
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed." }

Write-Host "4/4 Self-test and zip..."
$p = Start-Process -FilePath "dist\NiroDash\NiroDash.exe" -ArgumentList "--selftest" -Wait -PassThru
if ($p.ExitCode -ne 0) { throw "Self-test of the built exe failed (exit $($p.ExitCode)). See the app log." }
$version = (& $py -c "import sys; sys.path.insert(0,'src'); import nirodash; print(nirodash.__version__)").Trim()
$zip = "dist\NiroDash-portable-$version.zip"
if (Test-Path $zip) { Remove-Item $zip }
Compress-Archive -Path "dist\NiroDash" -DestinationPath $zip
Write-Host "Done: $zip"
