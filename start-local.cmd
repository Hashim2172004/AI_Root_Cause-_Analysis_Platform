@echo off
cd /d "%~dp0"
set "PY=.venv\Scripts\python.exe"
if not exist "apps\web\dist\index.html" (
  call npm.cmd --prefix apps/web ci || exit /b 1
  call npm.cmd --prefix apps/web run build || exit /b 1
)
"%PY%" scripts\local_db.py || exit /b 1
"%PY%" -m alembic upgrade head || exit /b 1
echo Open http://127.0.0.1:8000/ and keep this window open.
"%PY%" -m uvicorn apps.api.main:app --host 127.0.0.1 --port 8000
