@echo off
cd /d "%~dp0"
py -3.10-64 -m venv .venv
if errorlevel 1 goto fail
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto fail
py -3.10-32 -c "import struct; assert struct.calcsize('P')==4; print('32-bit worker Python ready')"
if errorlevel 1 goto fail
py -3.10-32 -c "import sys; print(sys.executable)" > worker_python.txt
if errorlevel 1 goto fail
echo Setup completed. Run start.bat.
pause
exit /b 0
:fail
echo Setup failed. See the message above.
pause
exit /b 1
