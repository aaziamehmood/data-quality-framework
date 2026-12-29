@echo off
setlocal
cd /d "%~dp0"
set PYTHONPATH=%~dp0src
set PYTHONWARNINGS=ignore
set PY=.venv\Scripts\python.exe
if "%1"=="setup" goto setup
if "%1"=="" goto help
if not exist %PY% (
  echo Run this first: run.bat setup
  exit /b 1
)
if "%1"=="dashboard" goto dashboard
if "%1"=="test" goto test
if "%1"=="report" goto report
if "%1"=="all" goto all
for %%c in (batch stream accuracy benchmark) do if "%1"=="%%c" goto pipeline
goto help

:setup
if not exist .cache\tmp mkdir .cache\tmp
if not exist .cache\pip mkdir .cache\pip
set TEMP=%~dp0.cache\tmp
set TMP=%~dp0.cache\tmp
set PIP_CACHE_DIR=%~dp0.cache\pip
if not exist %PY% python -m venv --system-site-packages .venv || exit /b 1
%PY% -m pip install --disable-pip-version-check -q -r requirements.txt || exit /b 1
%PY% scripts\download_data.py || exit /b 1
echo Setup is complete. Next: run.bat dashboard
exit /b 0

:dashboard
echo Dashboard: http://localhost:8000   Press Ctrl+C to stop.
start "" cmd /c "timeout /t 4 >nul & start http://localhost:8000"
%PY% -m uvicorn api.main:app --port 8000 --log-level warning
exit /b %errorlevel%

:pipeline
%PY% -m dqf.cli %*
exit /b %errorlevel%

:test
%PY% -m pytest
exit /b %errorlevel%

:report
%PY% scripts\make_report.py
exit /b %errorlevel%

:all
for %%c in (batch stream accuracy benchmark) do %PY% -m dqf.cli %%c || exit /b 1
exit /b 0

:help
echo Usage: run.bat ^<command^>
echo   dashboard   open the dashboard with the saved results
echo   setup       install packages and download the data
echo   batch       run both batch pipelines (add nyc_taxi or online_retail for one)
echo   stream      run the streaming pipeline (add --resume to continue a stopped one)
echo   accuracy    measure how well known errors are detected
echo   benchmark   run the scalability test
echo   all         run batch, stream, accuracy and benchmark
echo   test        run the automated tests
echo   report      rebuild the Word report from the saved results
exit /b 0
