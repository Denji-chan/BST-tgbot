@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo === BEST SHOP TREND bot: o'rnatish ===

where py >nul 2>nul
if %errorlevel%==0 (
    set PY=py -3.12
) else (
    set PY=python
)
%PY% --version
if errorlevel 1 (
    echo Python 3.12 topilmadi. https://www.python.org/downloads/ dan o'rnating va "Add python.exe to PATH" ni belgilang.
    pause
    exit /b 1
)

if not exist .venv (
    echo Virtual muhit yaratilmoqda...
    %PY% -m venv .venv
    if errorlevel 1 (
        echo Virtual muhit yaratilmadi.
        pause
        exit /b 1
    )
)

call .venv\Scripts\activate.bat
python -m pip install --upgrade pip
pip install -r requirements.txt
if errorlevel 1 (
    echo Paketlar o'rnatilmadi. Internetni tekshiring va qayta urinib ko'ring.
    pause
    exit /b 1
)

if not exist .env (
    copy .env.dist .env >nul
    echo .env fayli yaratildi. Endi u Bloknotda ochiladi: BOT_TOKEN, DEVELOPER_ID va BILLZ_SECRET_TOKEN ni yozing va saqlang.
    notepad .env
)

echo.
echo O'rnatish tugadi. Keyingi qadam: 2_billz_tekshirish.bat
pause
