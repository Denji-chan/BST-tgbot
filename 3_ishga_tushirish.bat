@echo off
chcp 65001 >nul
cd /d "%~dp0"
set PYTHONUTF8=1
if not exist .venv (
    echo Avval 1_ornatish.bat ni ishga tushiring.
    pause
    exit /b 1
)
call .venv\Scripts\activate.bat
echo Baza yangilanmoqda...
alembic upgrade head
if errorlevel 1 (
    echo Baza yangilanmadi. Xatoni o'qing.
    pause
    exit /b 1
)
echo Bot ishga tushdi. To'xtatish uchun Ctrl+C bosing yoki oynani yoping.
python app.py
pause
