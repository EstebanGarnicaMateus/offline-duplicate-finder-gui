@echo off
cd /d "%~dp0"
set PYTHONDONTWRITEBYTECODE=1
python -B main.py
if errorlevel 1 (
    echo.
    echo Ocurrio un error al iniciar la aplicacion.
    pause
)
