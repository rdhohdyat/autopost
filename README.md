# AutoPost Studio

Dashboard lokal untuk menjadwalkan dan memposting **Instagram Reels** secara otomatis.
Video hasil render di folder pantauan otomatis masuk antrean, lalu dijadwalkan lewat kalender
dan diposting oleh scheduler melalui Instagram Graph API + Cloudflare Quick Tunnel.

| Bagian | Teknologi | Lokasi |
|---|---|---|
| Backend API, scheduler, folder watcher | Python 3.10+, FastAPI, SQLite | [`backend/`](backend/README.md) |
| Dashboard | React 19, Vite, Tailwind, FullCalendar | `frontend/` |

---

## Menjalankan untuk Pemakaian Harian (1 klik)

Klik ganda **`start_autopost.bat`** di folder ini, atau dari terminal:

```powershell
.\start_autopost.bat
```

Launcher akan:

1. Membuat virtualenv backend dan menginstall dependensi Python **jika belum ada**.
2. Menginstall dependensi frontend (`pnpm install`) **jika belum ada**.
3. Membuka jendela **AutoPost Backend** (`http://127.0.0.1:8000`) dan **AutoPost Frontend** (`http://localhost:5173`).
   Jika salah satunya sudah berjalan, langkah itu dilewati.
4. Menunggu backend siap lalu membuka dashboard di browser.

Untuk mematikan, tutup kedua jendela tersebut.

> **Prasyarat:** Python 3.10+, Node.js + `pnpm`, dan `cloudflared` (untuk proses posting).
> Isi `backend/config.env` (salin dari `config.env.example`) atau atur langsung dari halaman
> **Pengaturan & Log** di dashboard.

---

## Halaman Dashboard

- **Kalender** — antrean video (drag ke tanggal), kalender bulan/minggu/hari, kontrol scheduler, statistik.
- **Folder Pantauan** — tambah/edit/hapus folder sumber video, **Cek Path**, scan subfolder,
  mode `Manual Inbox` / `Auto-Slot` beserta slot jam, toggle aktif, dan **Scan Sekarang**.
  Perubahan langsung dipakai watcher tanpa restart server.
- **Pengaturan & Log** — token & akun Instagram, label AI, lokasi `cloudflared`, interval cek
  jadwal, maksimal retry; panel **Diagnostik Sistem**; dan **Log Aktivitas** (`autopost.log`)
  dengan pencarian, auto-refresh, dan tombol bersihkan.

---

## Pengembangan

```powershell
# Backend (auto-reload)
.\backend\run_api.bat

# Frontend (dev server)
pnpm --dir frontend dev
```

### Pengujian

```powershell
# Tes backend (unit + API)
cd backend
.\.venv\Scripts\python.exe -m pytest -q

# Build produksi frontend (type-check + bundle)
pnpm --dir frontend build
```

### Checklist Uji End-to-End Manual

1. **Migrasi data lama** — jalankan backend dengan `jadwal.csv` lama; pastikan jadwal muncul di kalender.
2. **Folder pantauan** — render/copy video baru ke folder pantauan; setelah file stabil, video muncul
   di Antrean tanpa duplikat (copy/rename file yang sama tidak membuat entri baru).
3. **Kalender** — drag video dari Antrean ke kalender, geser tanggalnya, buka detail untuk edit caption
   dan preview video.
4. **Error handling** — posting dengan token salah (error permanen → `Gagal`) dan saat jaringan
   putus (error sementara → `Retry` sesuai batas maksimal retry). Matikan backend saat upload lalu
   nyalakan lagi; job yang macet dipulihkan otomatis.
5. **Pengaturan & Diagnostik** — semua cek di panel Diagnostik hijau sebelum menyalakan scheduler.

---

## Catatan

- Virtualenv (`backend/.venv`) menyimpan path absolut. Jika folder proyek **dipindah atau diganti
  nama**, hapus `backend/.venv` lalu jalankan ulang `start_autopost.bat` agar dibuat ulang.
- `backend/config.env` berisi token Instagram — jangan dibagikan atau di-commit.
