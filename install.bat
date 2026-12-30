@echo off
chcp 65001 >nul
title chess-pgn-ocr - установка
cd /d "%~dp0"

set "PY="
where py >nul 2>&1
if not errorlevel 1 set "PY=py -3"
if not defined PY (
    where python >nul 2>&1
    if not errorlevel 1 set "PY=python"
)
if not defined PY goto no_python

echo [i] Устанавливаю зависимости...
echo.
%PY% -m pip install --upgrade pip
%PY% -m pip install -r requirements.txt
if errorlevel 1 goto pip_fail
echo ok>".deps_ok"
echo.
echo [i] Готово. Теперь запускайте run.bat
echo.
pause
exit /b 0

:no_python
echo.
echo [ОШИБКА] Python не найден.
echo Установите Python 3.10 или новее: https://www.python.org/downloads/
echo При установке отметьте галочку "Add python.exe to PATH".
echo.
pause
exit /b 1

:pip_fail
echo.
echo [ОШИБКА] Не удалось установить зависимости.
echo Проверьте интернет и попробуйте ещё раз.
echo.
pause
exit /b 1
