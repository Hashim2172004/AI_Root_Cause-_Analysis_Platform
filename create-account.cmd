@echo off
cd /d "%~dp0"
".venv\Scripts\python.exe" scripts\local_db.py || exit /b 1
".venv\Scripts\python.exe" -m alembic upgrade head || exit /b 1
".venv\Scripts\python.exe" -m apps.api.provision
pause
