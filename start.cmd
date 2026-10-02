@echo off
chcp 65001 >nul
cd /d "%~dp0"
if exist "dist\0.2.14\Patent2Zemax\Patent2Zemax.exe" (
  set "PATENT2ZEMAX_HOME=%~dp0"
  start "" "dist\0.2.14\Patent2Zemax\Patent2Zemax.exe"
  exit /b 0
)
if exist "dist\Patent2Zemax\Patent2Zemax.exe" (
  set "PATENT2ZEMAX_HOME=%~dp0"
  start "" "dist\Patent2Zemax\Patent2Zemax.exe"
  exit /b 0
)
if not exist ".venv\Scripts\pythonw.exe" (
  echo 请先运行 setup.cmd 安装项目依赖。
  pause
  exit /b 1
)
start "" ".venv\Scripts\pythonw.exe" -m patent2zemax.desktop_entry
