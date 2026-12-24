@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
title F95Checker - русская локализация
echo ==============================================
echo   F95Checker : установка русской локализации
echo ==============================================
echo.

set "TARGET="
for /f "delims=" %%F in ('dir /b /s "%~dp0F95Checker*.exe" 2^>nul') do set "TARGET=%%~dpF"
if not defined TARGET for /f "delims=" %%F in ('dir /b /s "%~dp0..\F95Checker*.exe" 2^>nul') do set "TARGET=%%~dpF"
if defined TARGET set "TARGET=%TARGET:~0,-1%"
if not defined TARGET (
    echo Не удалось найти F95Checker.exe рядом с этим файлом.
    echo Распакуйте архив в папку с F95Checker.exe и запустите снова,
    echo или введите путь к папке программы ниже.
    echo.
    set /p TARGET=Путь к папке F95Checker: 
)
if not defined TARGET goto fail

echo Папка программы: %TARGET%
echo.

set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY (where python >nul 2>nul && set "PY=python")

if defined PY (
    %PY% tools\patch_frozen.py --target "%TARGET%" --apply
    goto done
)
if exist "%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" (
    echo Python не найден, использую PowerShell.
    echo.
    powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\patch_frozen.ps1" -Target "%TARGET%"
    goto done
)
echo Не найден ни Python, ни PowerShell. Установите Python 3 с python.org и повторите.
goto fail

:done
echo.
pause
exit /b 0

:fail
echo.
pause
exit /b 1
