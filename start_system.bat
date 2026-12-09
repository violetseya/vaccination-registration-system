@echo off
setlocal EnableExtensions
chcp 65001 >nul
cd /d "%~dp0"
if errorlevel 1 goto folder_error
if not exist "main.py" goto files_error
if not exist "dashboard\index.html" goto files_error

set "PYTHON_CMD="
py -3 -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>nul
if not errorlevel 1 set "PYTHON_CMD=py -3"
if not defined PYTHON_CMD (
    python -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>nul
    if not errorlevel 1 set "PYTHON_CMD=python"
)
if not defined PYTHON_CMD goto python_error

echo 正在启动疫苗接种登记管理系统，请稍候...
%PYTHON_CMD% main.py 2>"startup_error.log"
set "EXIT_CODE=%errorlevel%"
if not "%EXIT_CODE%"=="0" (
    echo.
    echo 启动失败，错误信息已写入本文件夹的 startup_error.log：
    type "startup_error.log"
)
echo.
pause
exit /b %EXIT_CODE%

:folder_error
echo 无法进入程序目录，请把整个压缩包解压到普通文件夹后重试。
goto stop

:files_error
echo 缺少 main.py 或 dashboard\index.html，请确认已完整解压代码包。
goto stop

:python_error
echo 未检测到 Python 3.10 或更新版本。请安装后重试。
goto stop

:stop
echo.
pause
exit /b 1
