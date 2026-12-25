@echo off
chcp 65001 >nul
cd /d "%~dp0"

set "PY_CMD="

:: 1. 优先尝试常见本机 Python / Anaconda 路径
for %%P in (
    "D:\anaconda\python.exe"
    "%USERPROFILE%\anaconda3\python.exe"
    "%USERPROFILE%\miniconda3\python.exe"
    "C:\ProgramData\anaconda3\python.exe"
) do (
    if not defined PY_CMD if exist %%~P (
        set "PY_CMD=%%~P"
    )
)

:: 2. 检测 PATH 中有效的 python（排除 WindowsApps 空壳占位）
if not defined PY_CMD (
    for /f "delims=" %%I in ('where python 2^>nul') do (
        echo %%I | findstr /I "WindowsApps" >nul
        if errorlevel 1 (
            if not defined PY_CMD set "PY_CMD=%%I"
        )
    )
)

:: 3. 检测 py 启动器
if not defined PY_CMD (
    where py >nul 2>&1
    if not errorlevel 1 set "PY_CMD=py -3"
)

if not defined PY_CMD (
    echo [错误] 未检测到可用的 Python 3 环境，请先安装 Python 3.8+ 后重试。
    pause
    exit /b 1
)

echo 正在启动 DOSO Robotics 事项进展看板 (%PY_CMD%) ...
start "DOSO Robotics 事项进展看板" /min cmd /c "%PY_CMD% -u server.py"
ping 127.0.0.1 -n 2 >nul
start "" http://localhost:8787
