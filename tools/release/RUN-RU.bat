@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
title F95Checker - русская версия
echo ==============================================
echo   F95Checker - запуск из исходников
echo ==============================================
echo.

set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY (where python >nul 2>nul && set "PY=python")
if not defined PY goto noPython

echo Python: %PY%
echo Устанавливаю зависимости (первый раз это может занять несколько минут)...
%PY% -m pip install --upgrade pip >nul 2>nul
%PY% -m pip install -r requirements.txt
if errorlevel 1 goto pipFail

echo.
echo Запускаю F95Checker...
%PY% main.py
echo.
echo Программа закрыта.
pause
exit /b 0

:noPython
echo Python не найден. Установите Python 3.12 с https://www.python.org/downloads/
echo и при установке отметьте "Add python.exe to PATH". Затем запустите этот файл снова.
echo.
pause
exit /b 1

:pipFail
echo Не удалось установить зависимости. Проверьте интернет и повторите.
echo.
pause
exit /b 1
