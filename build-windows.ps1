$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
py -3 -m venv .venv
if ($LASTEXITCODE -ne 0) { throw 'venv creation failed' }
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt 'pyinstaller>=6.11,<7'
if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed' }
& .\.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean --windowed --onedir --uac-admin --name SD-Flash --add-data "packaging/sd-flash.svg:packaging" app.py
if ($LASTEXITCODE -ne 0) { throw 'Build failed' }
Copy-Item README.md dist\SD-Flash\
& .\.venv\Scripts\python.exe packaging/collect_licenses.py dist\SD-Flash
if ($LASTEXITCODE -ne 0) { throw 'License collection failed' }
Compress-Archive -Path dist\SD-Flash -DestinationPath dist\SD-Flash-Windows.zip -Force
