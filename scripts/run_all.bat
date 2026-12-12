@echo off
REM ==========================================================
REM  run_all.bat - Cai thu vien, loc ngon ngu, lam bang Phu luc C
REM  Cach dung: nhap dup vao file nay (hoac keo tha thu muc/file CSV vao file nay)
REM ==========================================================
setlocal
chcp 65001 >nul
set PYTHONIOENCODING=utf-8
cd /d "%~dp0.."
REM (file nam trong scripts\, chay tu thu muc goc cua repo)

REM ---- 1. Tim Python ----
set PY=
python --version >nul 2>&1 && set PY=python
if not defined PY ( py --version >nul 2>&1 && set PY=py )
if not defined PY (
  echo.
  echo [LOI] Khong tim thay Python.
  echo   Tai Python 3.12 tai https://www.python.org/downloads/
  echo   Khi cai, NHO TICK o "Add python.exe to PATH", roi chay lai file nay.
  pause
  exit /b 1
)
echo Dung Python:
%PY% --version

REM ---- 2. Cai thu vien (chi lau o lan dau) ----
echo.
echo [1/3] Dang cai thu vien trong requirements.txt ...
%PY% -m pip install -r requirements.txt
if errorlevel 1 (
  echo [LOI] Cai thu vien that bai. Kiem tra mang Internet roi chay lai.
  pause
  exit /b 1
)

REM ---- 3. Chon du lieu dau vao ----
set INPUT=%~1
if "%INPUT%"=="" (
  echo.
  echo Nhap duong dan THU MUC chua cac file CSV ^(hoac 1 file CSV^).
  echo Bam Enter de dung thu muc mac dinh: data\raw
  set /p INPUT=Duong dan:
)
if "%INPUT%"=="" set INPUT=data\raw
set INPUT=%INPUT:"=%
if not exist "%INPUT%" (
  echo [LOI] Khong tim thay: %INPUT%
  pause
  exit /b 1
)

set NAME=ketqua
set /p NAME=Ten bo ket qua (Enter = ketqua):
set OUT=%CD%\data\processed

REM ---- 4. Loc ngon ngu ----
echo.
echo [2/3] Dang loc ngon ngu ...
%PY% src\preprocess\filter_lang.py "%INPUT%" --name %NAME% --outdir "%OUT%"
if errorlevel 1 ( echo [LOI] filter_lang.py bi loi, xem thong bao o tren. & pause & exit /b 1 )

REM ---- 5. Bang Phu luc C ----
echo.
echo [3/3] Dang lam bang Phu luc C ^(lan dau can mang de tai tokenizer^) ...
%PY% src\preprocess\stats_appendixC.py "%OUT%\%NAME%_labeled.csv" --name %NAME%_appendixC --outdir "%OUT%" --tokenizer uitnlp/visobert
if errorlevel 1 ( echo [LOI] stats_appendixC.py bi loi, xem thong bao o tren. & pause & exit /b 1 )

echo.
echo XONG. Ket qua nam trong thu muc: %OUT%
echo   - %NAME%_appendixC.xlsx  : bang Phu luc C, so sanh Muc 4, Go/No-go
echo   - %NAME%_sample200.csv   : 200 mau de 2 nguoi kiem tay
start "" "%OUT%"
pause
