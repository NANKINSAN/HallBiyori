@echo off
setlocal
cd /d "%~dp0"

echo === HallBiyori Windows .exe Build ===

set "ADD_ASSETS="
if exist "assets" (
    set "ADD_ASSETS=--add-data assets;assets"
)

where pyinstaller >nul 2>&1
if %errorlevel%==0 (
    set "PYINSTALLER_CMD=pyinstaller"
) else (
    set "PYINSTALLER_CMD=conda run -n GameEmv pyinstaller"
)

echo Running: %PYINSTALLER_CMD% --noconfirm --clean --onefile --noconsole --name "HallBiyori" --collect-all pyxel --add-data "data;data" %ADD_ASSETS% main.py
%PYINSTALLER_CMD% ^
    --noconfirm ^
    --clean ^
    --onefile ^
    --noconsole ^
    --name "HallBiyori" ^
    --collect-all pyxel ^
    --add-data "data;data" ^
    %ADD_ASSETS% ^
    main.py

if %errorlevel% neq 0 (
    echo [ERROR] Build failed with exit code %errorlevel%.
    exit /b %errorlevel%
)

echo === Build Succeeded: dist\HallBiyori.exe ===
endlocal
