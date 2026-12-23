@echo off
rem Starts ScoreBug. The first run sets it up, which takes a minute or two.
rem To try it with made-up live games: ScoreBug.cmd --demo
setlocal
cd /d "%~dp0"
if not exist ".venv\ready-2.0" goto setup
if not exist ".venv\Scripts\pythonw.exe" goto setup

:start
start "" ".venv\Scripts\pythonw.exe" -m scorebug %*
exit /b 0

:setup
echo Setting up ScoreBug. This happens once and takes a minute or two.
rem Each choice is really run, because Windows ships a "python" that only opens the Store.
set "PY="
py -3 -c "import sys; sys.exit(sys.version_info < (3, 11))" >nul 2>nul && set "PY=py -3"
if not defined PY python -c "import sys; sys.exit(sys.version_info < (3, 11))" >nul 2>nul && set "PY=python"
if not defined PY goto nopython

rem A setup that was cut short can leave a half-made folder, so repair pip first.
if not exist ".venv\Scripts\python.exe" %PY% -m venv .venv
".venv\Scripts\python.exe" -m pip --version >nul 2>nul || %PY% -m venv --clear .venv
".venv\Scripts\python.exe" -m pip --version >nul 2>nul || goto novenv
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q -r requirements.txt || goto nopip
echo ok> ".venv\ready-2.0"
goto start

:nopython
echo.
echo ScoreBug needs Python 3.11 or newer, and it was not found.
echo Install it from python.org, then run this again.
pause
exit /b 1

:novenv
echo.
echo Python could not make the .venv folder here. Check that this folder can be written to.
pause
exit /b 1

:nopip
echo.
echo The display library could not be downloaded. Check the internet connection and run this again.
pause
exit /b 1
