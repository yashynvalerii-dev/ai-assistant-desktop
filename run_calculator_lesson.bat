@echo off
rem T-009b: Calculator lesson 9+5=14 (pywinauto, Python 3.12 .venv).
rem Open Calculator in Standard mode before running.
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo .venv not found. Create it: py -3.12 -m venv .venv ^&^& .venv\Scripts\python -m pip install -r requirements\pywinauto-py312.txt
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -m calculator_tutor --approved-gui --approved-demo-input --backend pywinauto
if errorlevel 1 pause
