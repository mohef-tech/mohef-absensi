# mohef-absensi — Sistem Absensi & Jadwal Kerja Multi-Tenant SaaS

Sistem absensi karyawan berbasis SaaS untuk perusahaan dengan banyak lokasi kerja: jadwal, clock-in/out berbasis lokasi, rekap kehadiran, dan ekspor laporan — dalam satu aplikasi.

## Masalah yang Diselesaikan

Absensi manual (kertas, chat, spreadsheet) sulit diverifikasi dan lambat direkap. mohef-absensi mencatat kehadiran langsung dari lokasi kerja, lengkap dengan aturan jadwal, toleransi keterlambatan, dan jejak audit — sehingga HR dan supervisor tidak lagi merekap manual.

## Fitur Utama (V1, sesuai PRD)

- **Multi-tenant:** setiap perusahaan terisolasi lewat `company_id`; satu deployment melayani banyak perusahaan.
- **Clock-in/out berbasis lokasi:** karyawan onsite diverifikasi radius jadwal kerja, dengan opsi selfie terkompresi.
- **Tercatat, bukan ditolak:** absen di luar radius, GPS buruk, atau tanpa jadwal tetap tercatat dengan bendera **Perlu Tinjauan SPV** — tidak ada data yang hilang diam-diam.
- **Jendela absen fleksibel:** default 1 jam sebelum masuk sampai 4 jam setelah pulang, dapat dikonfigurasi per perusahaan.
- **Terlambat & pulang cepat:** status otomatis dengan grace period.
- **Shift:** maksimal 1 shift per hari, termasuk shift lintas tengah malam; timezone mengikuti lokasi kerja.
- **Tukar shift:** satu paket, sesama tim, tanggal yang sama, dengan cek bentrok lintas hari.
- **Anti self-approval:** pengajuan tidak bisa disetujui sendiri; override Admin/HR tercatat di audit log.
- **Kunci periode & ekspor:** periode yang sudah dikunci tidak bisa diubah; ekspor `.xlsx` (2 sheet) dan `.csv`.
- **Notifikasi:** Web Push, In-App, dan Email sebagai fallback.

## Arsitektur

Decoupled monorepo — backend dan frontend hanya berkomunikasi lewat kontrak REST API:

- `backend/`: Python FastAPI + SQLAlchemy 2.0 + Alembic + PostgreSQL. Modul: `auth`, `company`, `schedules`, `attendance`, `requests`, plus `workers`.
- `frontend/`: React + TypeScript + Vite + PWA (dapat di-install sebagai aplikasi). Fitur: `auth`, `attendance`, `schedules`, `requests`, `admin`.
- Layanan pendukung lewat Docker Compose: PostgreSQL 16, MinIO (penyimpanan file selfie), Mailpit (pengujian email lokal).

Spesifikasi lengkap: `docs/PRD_Absensi_dan_Jadwal_Kerja_v1.0.md` dan `docs/ERD.md`. Status pengembangan terbaru: `docs/PROGRESS.md`.

## Menjalankan Secara Lokal

```bash
cp .env.example .env
docker compose up -d
```

Backend (dari folder `backend/`, memakai `uv`):

```bash
uv sync
uv run alembic upgrade head
uv run uvicorn app.main:app --reload
```

Frontend (dari folder `frontend/`):

```bash
npm install
npm run dev
```

Kredensial dan konfigurasi diatur lewat file `.env` masing-masing dan tidak ditulis di README ini.

## Untuk Siapa & Cara Memesan

Dibangun untuk perusahaan dan tim operasional yang butuh absensi yang bisa dipertanggungjawabkan di banyak lokasi. Sistem ini dikembangkan oleh Mohef Tech dan masih dalam pengembangan aktif — lihat `docs/PROGRESS.md` untuk status terbaru.

Butuh sistem absensi untuk perusahaan Anda, atau ingin mencoba mohef-absensi? Hubungi Mohef Tech lewat WhatsApp: [Hubungi Mohef Tech](https://wa.me/6282336744354).
