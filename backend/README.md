# IG Autopost — Backend (FastAPI + CLI)

Backend REST API untuk sistem penjadwalan dan auto-posting **Instagram Reels** berbasis Python (**FastAPI**) yang terintegrasi dengan Instagram Graph API (Unified Login) dan Cloudflare Quick Tunnel.

---

## Prasyarat

1. **Python 3.10+**
2. **Cloudflared** (untuk Cloudflare Quick Tunnel agar video lokal bisa diakses oleh server Meta saat proses posting)
   - Pastikan `cloudflared` tersedia di `PATH` atau atur lokasinya pada `CLOUDFLARED_PATH` di `config.env`.
3. **Instagram Access Token** (Meta App → API setup with Unified Login → Generate token).

---

## Instalasi & Setup Awal

Masuk ke folder `backend`:

```powershell
cd backend
```

### 1. Buat Virtual Environment & Install Dependensi

> Jika folder `.venv` sudah ada, Anda bisa melewati langkah pembuatan venv.

```powershell
python -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements.txt
```

### 2. Konfigurasi `config.env`

Salin `config.env.example` menjadi `config.env` (jika belum ada), lalu sesuaikan isinya:

```env
IG_ACCESS_TOKEN=tempel_token_di_sini
IG_USERNAME=username_ig_tanpa_at
VIDEO_DIR=D:/data/konten/post/
THUMB_DIR=D:/data/konten/post/thumb
JADWAL_FILE=jadwal.csv
INTERVAL_MENIT=10
LABEL_AI=false
API_VERSION=v26.0
PORT=8765
CLOUDFLARED_PATH=C:/Program Files (x86)/cloudflared/cloudflared.exe
```

> **Catatan:** `PORT=8765` digunakan oleh server file sementara milik Cloudflare Tunnel saat proses posting berlangsung, sedangkan server REST API berjalan di port `8000` sehingga tidak bentrok.

---

## Cara Menjalankan Backend API (Untuk UI Frontend)

> **Pemakaian harian:** cukup klik ganda `start_autopost.bat` di root proyek untuk menyalakan
> backend + frontend sekaligus dan membuka dashboard. Lihat [README utama](../README.md).

### Opsi 1 — Lewat Batch Script (Windows)
Klik ganda file `run_api.bat` di dalam folder `backend/`, atau jalankan dari terminal:

```powershell
.\run_api.bat
```

### Opsi 2 — Langsung lewat Uvicorn (PowerShell)

```powershell
cd backend
.\.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8000 --reload
```

Setelah berjalan:
- **Base URL API:** `http://127.0.0.1:8000`
- **Swagger / Dokumentasi Interaktif:** `http://127.0.0.1:8000/docs`
- **Health Check:** `http://127.0.0.1:8000/api/health`

### Auto-start Scheduler saat Server Menyala (Opsional)
Secara default, scheduler otomatis dalam keadaan **berhenti** saat server dimulai agar tidak langsung mem-posting tanpa kendali. Anda bisa menyalakannya lewat UI / endpoint `POST /api/scheduler/start`, atau mengaktifkan auto-start lewat environment variable:

```powershell
$env:AUTO_START_SCHEDULER="true"
.\.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8000
```

---

## Cara Menjalankan Mode CLI (Opsional)

Script CLI lama (`autopost.py`) tetap bisa digunakan seperti biasa dan berbagi file `jadwal.csv` serta `config.env` yang sama:

```powershell
# Cek koneksi token, akun IG, folder video/thumb, dan cloudflared
.\jalankan.bat --cek

# Jalankan sekali (posting semua jadwal yang sudah jatuh tempo)
.\jalankan.bat

# Jalankan loop terus-menerus sesuai INTERVAL_MENIT
.\jalankan.bat --loop
```

---

## Ringkasan Endpoint API

| Kategori | Method & Endpoint | Fungsi |
|---|---|---|
| **System** | `GET /api/health` | Cek status server |
| | `GET /api/system/check` | Diagnostik token, akun IG, folder media, dan `cloudflared` |
| **Schedules** | `GET /api/schedules` | Daftar jadwal & statistik (`?status=pending\|posted\|gagal&search=...`) |
| | `POST /api/schedules` | Tambah jadwal baru |
| | `PUT /api/schedules/{id}` | Edit jadwal |
| | `DELETE /api/schedules/{id}` | Hapus jadwal |
| | `POST /api/schedules/{id}/retry` | Reset jadwal ke `pending` agar bisa dicoba ulang |
| | `POST /api/schedules/{id}/post-now` | Posting 1 video tertentu sekarang juga |
| **Media** | `GET /api/media/videos` | Daftar file video di `VIDEO_DIR` (beserta deteksi `.txt` & cover) |
| | `GET /api/media/thumbs` | Daftar file thumbnail di `THUMB_DIR` |
| | `POST /api/media/videos/upload` | Upload video baru ke `VIDEO_DIR` |
| | `POST /api/media/thumbs/upload` | Upload thumbnail baru ke `THUMB_DIR` |
| | `GET /api/media/videos/{path}` | Stream / preview video |
| | `GET /api/media/thumbs/{path}` | Preview gambar thumbnail |
| **Scheduler** | `GET /api/scheduler/status` | Status live scheduler & proses posting aktif |
| | `POST /api/scheduler/start` | Mulai loop scheduler otomatis |
| | `POST /api/scheduler/stop` | Hentikan loop scheduler otomatis |
| | `POST /api/scheduler/run-now` | Cek & posting jadwal jatuh tempo sekarang |
| **Settings** | `GET /api/settings` | Baca konfigurasi (token tersensor) |
| | `PUT /api/settings` | Simpan perubahan ke `config.env` (dan `max_retries` ke database) |
| **Logs** | `GET /api/logs?limit=200&search=...` | Baca baris terakhir dari `autopost.log` (opsional: filter teks) |
| | `DELETE /api/logs` | Bersihkan isi `autopost.log` |

---

## Struktur Folder

```text
backend/
├── app/
│   ├── main.py             # Entrypoint FastAPI & konfigurasi CORS
│   ├── config.py           # Loader/saver dinamis untuk config.env
│   ├── schemas.py          # Skema request/response Pydantic
│   ├── routers/            # Definisi endpoint REST API
│   └── services/           # Logika bisnis (IG API, tunnel, jadwal, media, scheduler)
├── autopost.py             # Script CLI (tetap kompatibel)
├── config.env              # Konfigurasi aktif (jangan dibagikan/commit)
├── config.env.example      # Template konfigurasi
├── jadwal.csv              # Data jadwal posting
├── riwayat_posting.txt     # Catatan riwayat posting berhasil
├── autopost.log            # Log aktivitas posting
├── requirements.txt        # Daftar dependensi Python
├── run_api.bat             # Shortcut menjalankan server FastAPI
└── jalankan.bat            # Shortcut menjalankan mode CLI
```
