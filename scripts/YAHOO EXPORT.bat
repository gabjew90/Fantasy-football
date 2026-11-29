@echo off
title draftkit - yahoo export
rem Twice a day from Task Scheduler ("draftkit yahoo export": 11:00 and 13:00 UTC = 7 PM and 9 PM Hong Kong),
rem from the folder kept for it (Desktop\ff-yahoo-export), never from the working checkout.
rem Pulls Keefamania from the Yahoo API into data\yahoo\keefamania\ and pushes only those files to main
rem (scripts\yahoo_export.py, DECISIONS #255). The Yahoo credentials stay where they are: the .env and the
rem token file of the main checkout, which also lends its venv. YAHOO_CREDS_ROOT overrides that folder.
rem The last line ends the batch itself, so a later update of this file can never be read mid-run.
cd /d "%~dp0.."
set PYTHONIOENCODING=utf-8
set "MAIN=%YAHOO_CREDS_ROOT%"
if "%MAIN%"=="" set "MAIN=%~dp0..\..\fantasy-football"
if not exist "%MAIN%\data\logs" mkdir "%MAIN%\data\logs"
"%MAIN%\venv\Scripts\python.exe" scripts\yahoo_export.py --league keefamania --creds-root "%MAIN%" --push >> "%MAIN%\data\logs\yahoo_export.log" 2>&1 & exit /b
