@echo off
REM Daily run for Windows Task Scheduler: collect, extract, match.
cd /d "%~dp0"
if exist .venv\Scripts\activate.bat call .venv\Scripts\activate.bat
python -m jobagent daily >> data\daily.log 2>&1
