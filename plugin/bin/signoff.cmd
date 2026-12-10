@echo off
rem Runs Signoff from this plugin folder; the arguments are passed on as given.
rem With this variable set, cmd looks for py on PATH only, not in the working folder first.
setlocal
set "NoDefaultCurrentDirectoryInExePath=1"
py -3 -I "%~dp0..\signoff\signoff.py" %*
