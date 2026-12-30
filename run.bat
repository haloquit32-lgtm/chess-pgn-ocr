@echo off
chcp 65001 >nul
title chess-pgn-ocr
cd /d "%~dp0"

rem ---- поиск Python ---------------------------------------------------------
set "PY="
where py >nul 2>&1
if not errorlevel 1 set "PY=py -3"
if not defined PY (
    where python >nul 2>&1
    if not errorlevel 1 set "PY=python"
)
if not defined PY goto no_python

rem ---- зависимости ставятся один раз ----------------------------------------
if exist ".deps_ok" goto menu
%PY% -c "import mss, cv2, numpy, PIL, chess, rapidocr_onnxruntime" >nul 2>&1
if errorlevel 1 goto install_deps
echo ok>".deps_ok"
goto menu

:no_python
echo.
echo [ОШИБКА] Python не найден.
echo Установите Python 3.10 или новее: https://www.python.org/downloads/
echo При установке отметьте галочку "Add python.exe to PATH".
echo.
pause
exit /b 1

:install_deps
echo.
echo [i] Первый запуск: устанавливаю зависимости, это займёт пару минут...
echo.
%PY% -m pip install --upgrade pip
%PY% -m pip install -r requirements.txt
if errorlevel 1 goto pip_fail
echo ok>".deps_ok"
echo.
echo [i] Готово.
goto menu

:pip_fail
echo.
echo [ОШИБКА] Не удалось установить зависимости.
echo Проверьте интернет и запустите install.bat ещё раз.
echo.
pause
exit /b 1

rem ---- меню -----------------------------------------------------------------
:menu
cls
echo ================================================================
echo    chess-pgn-ocr: ходы с экрана -^> файл PGN
echo ================================================================
echo.
echo    [1] Записать партию: панель ходов ищется автоматически
echo    [2] Записать партию: выделить панель мышкой
echo    [3] Проверить, что панель находится  (detect)
echo    [4] Разобрать скриншот в PGN
echo    [5] Отрисовать PGN в PNG
echo    [0] Выход
echo.
echo    PGN-файлы складываются в папку games рядом с этим файлом.
echo.
set "choice="
set /p "choice=Выберите пункт и нажмите Enter: "
if "%choice%"=="1" goto run_auto
if "%choice%"=="2" goto run_select
if "%choice%"=="3" goto detect
if "%choice%"=="4" goto parse_image
if "%choice%"=="5" goto render_pgn
if "%choice%"=="0" exit /b 0
goto menu

rem ---- пункты меню ----------------------------------------------------------
:run_auto
echo.
echo [i] Запуск. Остановить запись: Ctrl+C. Файлы появятся в папке games.
echo.
%PY% -m chess_pgn_ocr run --out "%CD%\games" --interval 1.0
echo.
pause
goto menu

:run_select
echo.
echo [i] Откроется полноэкранная рамка: протяните мышкой прямоугольник
echo     вокруг панели ходов. Отмена: Esc.
echo.
%PY% -m chess_pgn_ocr run --select --out "%CD%\games" --interval 1.0
echo.
pause
goto menu

:detect
echo.
%PY% -m chess_pgn_ocr detect
echo.
pause
goto menu

:parse_image
echo.
set "img="
set /p "img=Перетащите сюда файл скриншота и нажмите Enter: "
if not defined img goto menu
set "img=%img:"=%"
for %%F in ("%img%") do set "base=%%~nF"
echo.
%PY% -m chess_pgn_ocr parse-image "%img%" --out "%CD%\games\%base%.pgn" --png "%CD%\games\%base%.png"
echo.
pause
goto menu

:render_pgn
echo.
set "pgnf="
set /p "pgnf=Перетащите сюда файл .pgn и нажмите Enter: "
if not defined pgnf goto menu
set "pgnf=%pgnf:"=%"
echo.
%PY% -m chess_pgn_ocr render "%pgnf%"
echo.
pause
goto menu
