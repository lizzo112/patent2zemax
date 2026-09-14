@echo off
chcp 65001 >nul
cd /d "%~dp0"
".venv\Scripts\python.exe" -m pip install "pyinstaller>=6,<7"
if errorlevel 1 exit /b 1
".venv\Scripts\python.exe" -m PyInstaller Patent2Zemax.spec --noconfirm --distpath dist/0.2.1
if errorlevel 1 exit /b 1
copy /y "docs\桌面版使用说明.txt" "dist\0.2.1\Patent2Zemax\使用说明.txt" >nul
if exist "专利\非球面\CN112859299A.pdf" (
  if not exist "dist\0.2.1\Patent2Zemax\专利" mkdir "dist\0.2.1\Patent2Zemax\专利"
  copy /y "专利\非球面\CN112859299A.pdf" "dist\0.2.1\Patent2Zemax\专利\CN112859299A.pdf" >nul
)
echo 软件已生成：dist\0.2.1\Patent2Zemax\Patent2Zemax.exe
echo 分发时请复制整个 Patent2Zemax 文件夹，不要只复制 EXE。
pause
