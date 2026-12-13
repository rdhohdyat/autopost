@echo off
setlocal
title AutoPost Studio Launcher
cd /d "%~dp0"

echo ==================================================
echo   AutoPost Studio - menyalakan backend + frontend
echo ==================================================
echo.

rem ---------- Backend: siapkan virtualenv bila belum ada ----------
if not exist "backend\.venv\Scripts\python.exe" (
    echo [setup] Membuat virtual environment backend...
    python -m venv "backend\.venv" || goto :fail
    "backend\.venv\Scripts\python.exe" -m pip install -q -r "backend\requirements.txt" || goto :fail
)

rem ---------- Frontend: install dependensi bila belum ada ----------
if not exist "frontend\node_modules" (
    echo [setup] Menginstall dependensi frontend...
    call pnpm --dir frontend install || goto :fail
)

rem ---------- Jalankan backend (port 8000) ----------
curl.exe -s -o nul http://127.0.0.1:8000/api/health
if errorlevel 1 (
    echo [1/2] Menyalakan backend di http://127.0.0.1:8000 ...
    start "AutoPost Backend" /D "%~dp0backend" cmd /k ".venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8000"
) else (
    echo [1/2] Backend sudah berjalan, dilewati.
)

rem ---------- Jalankan frontend (port 5173) ----------
curl.exe -s -o nul http://localhost:5173/
if errorlevel 1 (
    echo [2/2] Menyalakan frontend di http://localhost:5173 ...
    start "AutoPost Frontend" /D "%~dp0frontend" cmd /k "pnpm dev"
) else (
    echo [2/2] Frontend sudah berjalan, dilewati.
)

rem ---------- Tunggu backend siap lalu buka browser ----------
echo.
echo Menunggu backend siap...
set /a tries=0
:wait_backend
curl.exe -s -o nul http://127.0.0.1:8000/api/health
if not errorlevel 1 goto :open
set /a tries+=1
if %tries% geq 30 (
    echo [!] Backend belum merespons setelah 30 detik. Cek jendela "AutoPost Backend".
    goto :open
)
timeout /t 1 /nobreak >nul
goto :wait_backend

:open
timeout /t 2 /nobreak >nul
start "" http://localhost:5173
echo.
echo AutoPost Studio siap: http://localhost:5173
echo Tutup jendela "AutoPost Backend" dan "AutoPost Frontend" untuk mematikan.
timeout /t 5 >nul
exit /b 0

:fail
echo.
echo [x] Setup gagal. Periksa pesan error di atas.
pause
exit /b 1
