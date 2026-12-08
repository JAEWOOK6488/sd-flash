$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
python -m venv .venv
if ($LASTEXITCODE -ne 0) { throw 'venv creation failed' }
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt 'pyinstaller>=6.11,<7' pillow
if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed' }
& .\.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean --windowed --onefile --uac-admin --name SD-Flash --icon packaging/sd-flash.png --add-data "packaging/sd-flash.svg:packaging" --add-data "packaging/licenses:licenses" --add-data "packaging/THIRD_PARTY.md:." app.py
if ($LASTEXITCODE -ne 0) { throw 'Build failed' }
$package = 'build\SD-Flash-Windows'
New-Item -ItemType Directory -Force $package | Out-Null
Copy-Item dist\SD-Flash.exe $package\
Copy-Item README.md $package\
& .\.venv\Scripts\python.exe packaging/collect_licenses.py $package
if ($LASTEXITCODE -ne 0) { throw 'License collection failed' }
Compress-Archive -Path "$package\*" -DestinationPath dist\SD-Flash-Windows.zip -Force
