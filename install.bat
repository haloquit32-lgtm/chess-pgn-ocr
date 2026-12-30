@echo off
rem ---------------------------------------------------------------------------
rem  chess-pgn-ocr: установка зависимостей.
rem  Запускается вручную (двойной клик) или из run.bat:  install.bat --no-pause
rem ---------------------------------------------------------------------------
chcp 65001 >nul
title chess-pgn-ocr - установка
cd /d "%~dp0"

set "NOPAUSE="
if /i "%~1"=="--no-pause" set "NOPAUSE=1"

set "PY="
where py >nul 2>&1
if not errorlevel 1 set "PY=py -3"
if not defined PY (
    where python >nul 2>&1
    if not errorlevel 1 set "PY=python"
)
if not defined PY goto no_python

%PY% -c "import sys; print('Python ' + sys.version.split()[0])"
echo.
echo [i] Устанавливаю зависимости...
echo.
%PY% -m pip install --upgrade pip
%PY% -m pip install -r requirements.txt
if not errorlevel 1 goto ok

rem --- запасной путь: без жёстких версий (например, если версия пакета не подошла
rem     к этой версии Python) ----------------------------------------------------
echo.
echo [i] Повторная попытка установки пакетов без ограничений версий...
%PY% -m pip install mss numpy opencv-python pillow python-chess rapidocr-onnxruntime
if not errorlevel 1 goto ok
goto pip_fail

:ok
echo ok>".deps_ok"
echo.
echo [i] Готово. Теперь запускайте run.bat
echo.
if not defined NOPAUSE pause
exit /b 0

:no_python
echo.
echo [ОШИБКА] Python не найден.
echo Установите Python 3.10 или новее: https://www.python.org/downloads/
echo При установке отметьте галочку "Add python.exe to PATH".
echo.
if not defined NOPAUSE pause
exit /b 1

:pip_fail
echo.
echo [ОШИБКА] Не удалось установить зависимости.
echo Пришлите текст ошибки выше — проверьте интернет и версию Python
echo (на Python 3.13 пакет rapidocr-onnxruntime ставится версии 1.2.3, это нормально).
echo.
if not defined NOPAUSE pause
exit /b 1
