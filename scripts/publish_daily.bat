@echo off
REM ---------------------------------------------------------------
REM Daily TVBox refresh and publish (Windows Task Scheduler target)
REM ASCII-only on purpose: cmd.exe reads .bat as GBK, non-ASCII breaks it.
REM ---------------------------------------------------------------
setlocal
cd /d "%~dp0.."

if not exist tmp mkdir tmp

echo === %date% %time% start ===> tmp\daily.log

REM 1) refresh source pool (weekly-ish; cheap enough to run daily)
python scripts\harvest.py >> tmp\daily.log 2>&1

REM 2) probe + end-to-end playback test (this machine = mainland network)
python scripts\probe.py >> tmp\daily.log 2>&1
python scripts\playtest.py 60 >> tmp\daily.log 2>&1

REM 3) naming + ranking + config generation
python scripts\fetch_names.py >> tmp\daily.log 2>&1
python scripts\build.py >> tmp\daily.log 2>&1

REM 4) publish to GitHub (jsDelivr serves it to the TV box)
python scripts\publish.py --repo https://github.com/coldfire430/tvbox.git >> tmp\daily.log 2>&1

echo === %date% %time% done ===>> tmp\daily.log
endlocal
