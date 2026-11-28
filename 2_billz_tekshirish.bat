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
echo Billz faqat o'qiladi, hech narsa yozilmaydi.
echo Billz'dagi biror mijoz telefonini yozing (masalan 901234567) yoki Enter bosing:
set /p PHONE=Telefon: 
if "%PHONE%"=="" (
    python -m scripts.billz_check
) else (
    python -m scripts.billz_check --phone %PHONE%
)
echo.
echo Natija billz_check_natija.txt faylida. Shu faylni dasturchiga yuboring.
pause
