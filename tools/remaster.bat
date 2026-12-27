@echo off
rem remaster.bat: starts remaster.py on Windows with a Python environment of its own (remaster_work\env beside this file).
rem Anything written after the file's name goes to remaster.py:  remaster.bat trial   remaster.bat textures --profile max
setlocal
cd /d "%~dp0"
title Remaster (UltimateFIXDP)
set "ENVDIR=%~dp0remaster_work\env"
set "PYEXE=%ENVDIR%\Scripts\python.exe"
set "OK=import sys; sys.exit(0 if sys.version_info[:2] >= (3, 10) and sys.maxsize > 2**32 else 1)"
if exist "%PYEXE%" goto run

set "PY="
for %%V in (3.12 3.13 3.11 3.10) do if not defined PY py -%%V -c "%OK%" >nul 2>nul && set "PY=py -%%V"
if not defined PY py -3 -c "%OK%" >nul 2>nul && set "PY=py -3"
if not defined PY python -c "%OK%" >nul 2>nul && set "PY=python"
if not defined PY goto nopython

echo Making the tool's own Python environment in remaster_work\env ...
if not exist "%~dp0remaster_work" mkdir "%~dp0remaster_work"
%PY% -m venv "%ENVDIR%"
if errorlevel 1 goto fail

:run
"%PYEXE%" "%~dp0remaster.py" %*
if errorlevel 1 goto fail
echo.
pause
exit /b 0

:nopython
echo Python 3.10 or newer, 64-bit, was not found.
echo Install it from https://www.python.org/downloads/windows/ and tick "Add python.exe to PATH",
echo or type:   winget install Python.Python.3.12
echo Then start this file again.
echo.
pause
exit /b 1

:fail
echo.
echo It did not finish (see above). Starting the same again carries on from where it stopped.
pause
exit /b 1
