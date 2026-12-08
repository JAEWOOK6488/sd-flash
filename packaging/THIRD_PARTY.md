# Third-party components

SD Flash uses dynamically linked PySide6 / Qt and Shiboken (LGPLv3 option),
python-zstandard (BSD), Python (PSF), and the PyInstaller bootloader
(GPL with the PyInstaller bootloader exception). Bundled notices are in licenses/.

Sources and license details:
- PySide6 / Shiboken: https://code.qt.io/cgit/pyside/pyside-setup.git/
- Qt: https://download.qt.io/official_releases/qt/
- python-zstandard: https://github.com/indygreg/python-zstandard
- Python: https://www.python.org/downloads/source/
- PyInstaller: https://github.com/pyinstaller/pyinstaller
- AppImage tools/runtime: https://github.com/AppImage

Shared libraries can be replaced in the extracted AppImage:
`./SD-Flash-x86_64.AppImage --appimage-extract`, then inspect
`squashfs-root/usr/bin/_internal/`. Run `squashfs-root/AppRun --demo`
for a preview without disk access.
