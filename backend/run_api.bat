@echo off
cd /d "%~dp0"
if exist ".venv\Scripts\uvicorn.exe" (
    .venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8000 --reload
) else (
    uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
)
