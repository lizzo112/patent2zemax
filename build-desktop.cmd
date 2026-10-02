@echo off
chcp 65001 >nul
cd /d "%~dp0"
".venv\Scripts\python.exe" -m pip install "pyinstaller>=6,<7"
if errorlevel 1 exit /b 1
".venv\Scripts\python.exe" -m PyInstaller Patent2Zemax.spec --noconfirm --distpath dist/0.2.14
if errorlevel 1 exit /b 1
copy /y "docs\桌面版使用说明.txt" "dist\0.2.14\Patent2Zemax\使用说明.txt" >nul
if exist "专利\非球面\CN112859299A.pdf" (
  if not exist "dist\0.2.14\Patent2Zemax\专利" mkdir "dist\0.2.14\Patent2Zemax\专利"
  copy /y "专利\非球面\CN112859299A.pdf" "dist\0.2.14\Patent2Zemax\专利\CN112859299A.pdf" >nul
)
if exist "专利\L1\CN218848437U.pdf" (
  if not exist "dist\0.2.14\Patent2Zemax\专利" mkdir "dist\0.2.14\Patent2Zemax\专利"
  copy /y "专利\L1\CN218848437U.pdf" "dist\0.2.14\Patent2Zemax\专利\CN218848437U.pdf" >nul
)
if exist "专利\L1\US7423819.pdf" (
  if not exist "dist\0.2.14\Patent2Zemax\专利" mkdir "dist\0.2.14\Patent2Zemax\专利"
  copy /y "专利\L1\US7423819.pdf" "dist\0.2.14\Patent2Zemax\专利\US7423819.pdf" >nul
)
if exist "专利\L1\US20130063829A1.pdf" (
  if not exist "dist\0.2.14\Patent2Zemax\专利" mkdir "dist\0.2.14\Patent2Zemax\专利"
  copy /y "专利\L1\US20130063829A1.pdf" "dist\0.2.14\Patent2Zemax\专利\US20130063829A1.pdf" >nul
)
if exist "专利\L1\US3489488.pdf" (
  if not exist "dist\0.2.14\Patent2Zemax\专利" mkdir "dist\0.2.14\Patent2Zemax\专利"
  copy /y "专利\L1\US3489488.pdf" "dist\0.2.14\Patent2Zemax\专利\US3489488.pdf" >nul
)
if exist "专利\L2\CN218158525U.pdf" (
  if not exist "dist\0.2.14\Patent2Zemax\专利" mkdir "dist\0.2.14\Patent2Zemax\专利"
  copy /y "专利\L2\CN218158525U.pdf" "dist\0.2.14\Patent2Zemax\专利\CN218158525U.pdf" >nul
)
echo 软件已生成：dist\0.2.14\Patent2Zemax\Patent2Zemax.exe
echo 分发时请复制整个 Patent2Zemax 文件夹，不要只复制 EXE。
pause
