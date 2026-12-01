# Progress Pengembangan — Aplikasi Absensi dan Jadwal Kerja (v1.0)

## 2026-12-01 — Inisialisasi Environment

- **Frontend (`frontend/`):** Selesai diinisialisasi menggunakan Vite + React + TypeScript dengan mempertahankan struktur modular (`src/app`, `src/components`, `src/features`, `src/lib`, `public/icons`). Terpasang Tailwind CSS v4 (`@tailwindcss/vite`), `lucide-react`, `vite-plugin-pwa` (`injectManifest` -> `src/sw.ts`), `workbox-window`, dan `workbox-precaching`. Verifikasi `npm run build` dan `npm run lint` berhasil tanpa error.
- **Backend (`backend/`):** Selesai diinisialisasi menggunakan `uv` (Python 3.12) dengan mempertahankan struktur modular `app/` (`core`, `modules/{auth,company,schedules,attendance,requests}`, `shared`, `workers`) dan `tests/`. Terpasang seluruh dependensi inti v1 (`fastapi[standard]`, `sqlalchemy[asyncio]`, `asyncpg`, `alembic`, `pydantic-settings`, `pyjwt`, `pwdlib[argon2]`, `boto3`, `openpyxl`, `pywebpush`, `apscheduler`) serta dev dependencies (`pytest`, `httpx`). Alembic diinisialisasi dengan template `async`.
- **Root & Infrastruktur Lokal:** Selesai membuat `.gitignore`, `.env.example`, dan `docker-compose.yml` (PostgreSQL `16-alpine`, MinIO + init bucket `absensi-selfies`, dan Mailpit).
