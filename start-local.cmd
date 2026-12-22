@echo off
setlocal
cd /d "%~dp0" || exit /b 1
chcp 65001 >nul
set "PYTHONUTF8=1"
set "PYTHONDONTWRITEBYTECODE=1"
set "PY=.planner\venv\Scripts\python.exe"
echo Подготовка окружения Планера...
where uv >nul 2>nul
if errorlevel 1 goto python
if not exist "%PY%" uv venv --python 3.12 .planner\venv
if not exist "%PY%" goto failed
uv pip install --quiet --link-mode copy --python "%PY%" -r requirements.txt || goto failed
goto start

:python
if exist "%PY%" goto install
where py >nul 2>nul
if errorlevel 1 goto missing
py -3.12 -m venv .planner\venv || goto missing
:install
"%PY%" -m pip install --disable-pip-version-check -q -r requirements.txt || goto failed

:start
"%PY%" -u planner_desktop.py %*
if errorlevel 1 goto failed
exit /b 0

:missing
echo Установите uv или Python 3.12 с Python Launcher для Windows и повторите запуск.
:failed
if "%~1"=="" pause
exit /b 1
