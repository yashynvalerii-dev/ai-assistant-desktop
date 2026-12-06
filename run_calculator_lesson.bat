@echo off
chcp 65001 >nul
rem T-009b: урок Калькулятора 9+5=14 (pywinauto, Python 3.12 .venv).
rem Перед запуском вручную откройте Калькулятор в обычном режиме.
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Нет .venv. Создайте: py -3.12 -m venv .venv ^&^& .venv\Scripts\python -m pip install -r requirements\pywinauto-py312.txt
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -m calculator_tutor --approved-gui --approved-demo-input --backend pywinauto
