@echo off
rem Build CF Port Tool: needs Python 3 with numpy, pillow, etcpak, texture2ddecoder and pyinstaller
rem   python -m pip install numpy pillow etcpak texture2ddecoder pyinstaller
cd /d "%~dp0"
tasklist /fi "imagename eq CFPortTool.exe" | find /i "CFPortTool.exe" >nul && (echo Close CF Port Tool first: its files are in use. & exit /b 1)
python -m PyInstaller CFPortTool.spec --noconfirm --distpath dist --workpath build || exit /b 1
rem put CFPortTool.exe and _internal next to this script
if exist _internal rmdir /s /q _internal
xcopy /e /i /q /y "dist\CF Port Tool" . >nul
echo Built: %~dp0CFPortTool.exe
