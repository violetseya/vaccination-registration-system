@echo off
chcp 65001 >nul
cd /d "%~dp0"
python --version >nul 2>nul
if errorlevel 1 (
    echo 未检测到 Python。请先安装 Python 3.10 或更新版本，并在安装时勾选 Add Python to PATH。
    pause
    exit /b 1
)
python main.py
echo.
pause
