# Design Direction — Mohef Absensi (PWA V1)

Dokumen ini adalah acuan visual dan UX resmi untuk seluruh pengembangan Frontend PWA (`frontend/`). Semua komponen, halaman, dan gaya wajib mematuhi token serta aturan di dokumen ini.

---

## 1. Direction & Design Read

- **Product:** Aplikasi PWA absensi dan jadwal kerja *onsite* multi-tenant untuk karyawan cabang, supervisor tim, admin HR, dan super admin platform dengan verifikasi radius lokasi, tinjauan anomali, dan rekap siap *payroll*.
- **Character:** Kokoh, Operasional, Presisi Industri.
- **World:** Ruang kontrol dan kartu absen operasional (*Navy Tinta & Amber*): jangkar navigasi gelap Navy Tinta yang tegas, area kerja terang berkontras tinggi dengan garis batas presisi, dan aksen Amber hangat sebagai sinyal waktu serta perhatian.
- **Moments:**
  1. **Kartu Absen & Jam Server (Mobile Karyawan):** Fokus utama di atas layar menampilkan waktu server aktual (`IBM Plex Mono`, `tabular-nums`) berbingkai garis Amber tipis, zona waktu lokasi jadwal (`WIB`/`WITA`/`WIT`), status radius geofence nyata, dan satu tombol aksi primer (*Absen Masuk* / *Absen Pulang*).
  2. **Panel Bukti & Keputusan (Tinjauan SPV / Lock Periode HR):** Kartu verifikasi yang menyandingkan bukti teknis (jarak aktual meter, akurasi GPS, jenis anomali, foto selfie terkompresi) langsung bersama tombol keputusan (*Setujui* / *Tolak*), serta daftar penghambat (*blocker*) sebelum mengunci periode.
- **Signature:** **Bingkai Jam Server & Stempel Verifikasi Monospace:** kartu jam waktu server dibingkai garis Amber halus (`1px`) sebagai penanda hidupnya sistem waktu terpusat, sementara setiap entri absen, shift, dan *audit log* membawa stempel waktu monospace (`08:14:02 WIB · 24m`) berdampingan dengan penanda status geometris yang membedakan *Terverifikasi Lokasi*, *Disetujui Manual*, dan *Perlu Tinjauan SPV*.
- **Design Read:** `Reading this as: operational multi-role PWA (mobile timecard + desktop HR console) for onsite employees, supervisors, and HR admins, style Navy Ink & Amber industrial ledger, dial ENERGY 1 / RHYTHM 2 / MOTION 1.`
- **White-Label Readiness:** Nama bawaan adalah **Mohef Absensi** (monogram geometris `M` + teks tipografis sederhana). Seluruh merek, nama aplikasi, logo, dan token aksen (`--brand-anchor`, `--brand-accent`) dipusatkan pada lapisan konfigurasi/CSS token agar mudah disesuaikan per perusahaan di masa depan.

---

## 2. Sistem Warna (Light & Dark Mode Sejak V1)

Mendukung 3 pilihan preferensi pengguna di halaman Profil: **Ikuti Sistem**, **Terang (Default)**, dan **Gelap** (khusus membantu keterbacaan karyawan shift malam/lintas tengah malam). Seluruh warna disinkronkan dengan `<meta name="theme-color">` untuk status bar Safari iOS dan Chrome Android.

> **Aturan Wajib:** Komponen dilarang memakai warna Tailwind mentah (`bg-white`, `text-slate-900`, `bg-amber-600`). Semua komponen wajib memakai *semantic tokens* di bawah ini. Seluruh pasangan teks/latar terverifikasi memenuhi WCAG AA (>= 4.5:1 teks normal, >= 3:1 elemen non-teks/border).

### 2.1 Token Permukaan, Teks, & Jangkar Merek

| Semantic Token | Light Mode | Dark Mode | Penggunaan |
|---|---|---|---|
| `--bg-page` | `#F1F5F9` | `#0B1120` | Latar utama halaman |
| `--bg-surface` | `#FFFFFF` | `#0F172A` | Kartu, panel utama, dialog, tabel |
| `--bg-raised` | `#F8FAFC` | `#1E293B` | Header tabel, area *input* non-aktif, area *read-only* |
| `--bg-anchor` | `#0F172A` | `#090E1A` | Sidebar desktop, header/brand bar gelap |
| `--text-on-anchor` | `#F8FAFC` | `#F8FAFC` | Teks & ikon di atas `--bg-anchor` |
| `--text-on-anchor-muted` | `#94A3B8` | `#94A3B8` | Label grup navigasi di atas `--bg-anchor` |
| `--border-default` | `#CBD5E1` | `#334155` | Garis batas kartu, input, pemisah tabel |
| `--border-subtle` | `rgba(15, 23, 42, 0.10)` | `rgba(248, 250, 252, 0.10)` | Garis baris tabel & pembagi internal |
| `--text-primary` | `#0F172A` | `#F8FAFC` | Judul, nama karyawan, angka utama, jam server |
| `--text-secondary` | `#475569` | `#CBD5E1` | Lokasi kerja, nama tim, detail alasan |
| `--text-muted` | `#526071` | `#94A3B8` | Label bantu, metadata sekunder (AA >= 5.0:1 di semua bg) |

### 2.2 Token Aksi & Aksen Sinyal (Navy Tinta & Amber)

| Semantic Token | Light Mode | Dark Mode | Penggunaan |
|---|---|---|---|
| `--action-primary-bg` | `#0F172A` | `#F8FAFC` | Tombol primer standar (Simpan, Login, Ekspor, Filter) |
| `--action-primary-hover` | `#1E293B` | `#E2E8F0` | State hover tombol primer standar |
| `--action-primary-text` | `#FFFFFF` | `#0F172A` | Teks di atas `--action-primary-bg` |
| `--accent-amber` | `#D97706` | `#F59E0B` | Border kartu Jam Server, indikator aktif di sidebar gelap, ikon aksen |
| `--accent-amber-cta-bg` | `#B45309` | `#F59E0B` | CTA momen utama (*Absen Masuk/Pulang*) & badge prioritas tinggi |
| `--accent-amber-cta-hover` | `#92400E` | `#D97706` | State hover CTA momen utama |
| `--accent-amber-cta-text` | `#FFFFFF` | `#0F172A` | Teks di atas `--accent-amber-cta-bg` (AA >= 5.3:1) |
| `--accent-amber-text` | `#B45309` | `#FBBF24` | Teks sorotan Amber di atas `--bg-surface` |
| `--focus-ring` | `#D97706` | `#F59E0B` | Outline `:focus-visible` (`2px solid`, `outline-offset: 2px`) |

### 2.3 Token Status Kehadiran & Verifikasi (Wajib Didampingi Teks/Ikon)

| Status PRD | Light (Text / Bg / Border) | Dark (Text / Bg / Border) |
|---|---|---|
| **Terverifikasi Lokasi / Tepat Waktu** | `#157347` / `#ECFDF3` / `#ABEFC6` | `#6EE7B7` / `rgba(16, 185, 129, 0.14)` / `rgba(52, 211, 153, 0.32)` |
| **Perlu Tinjauan SPV / Terlambat / Pulang Cepat / Pending** | `#92400E` / `#FFFBEB` / `#FCD34D` | `#FCD34D` / `rgba(245, 158, 11, 0.16)` / `rgba(245, 158, 11, 0.36)` |
| **Ditolak / Tidak Hadir / Di Luar Radius / Destruktif** | `#B42318` / `#FEF3F2` / `#FECDCA` | `#FDA29B` / `rgba(239, 68, 68, 0.16)` / `rgba(248, 113, 113, 0.36)` |
| **Disetujui Manual / Koreksi / Izin / Sakit / Cuti** | `#1D4ED8` / `#EFF6FF` / `#BFDBFE` | `#93C5FD` / `rgba(59, 130, 246, 0.16)` / `rgba(96, 165, 250, 0.36)` |
| **Terkunci (Read-Only) / Hari Libur / Tidak Dijadwalkan** | `#475569` / `#F1F5F9` / `#CBD5E1` | `#CBD5E1` / `#1E293B` / `#334155` |

---

## 3. Tipografi, Spasi, Bentuk, & Gerak

- **Font Interface:** `Plus Jakarta Sans` (bobot `400`, `500`, `600`; hindari bobot `700-900`).
- **Font Angka, Jam, ID, Koordinat, & Audit:** `IBM Plex Mono` (bobot `400`, `500`, `600`) dengan `font-variant-numeric: tabular-nums`.
- **Skala & Keterbacaan:**
  - Gunakan *sentence case* untuk judul, tombol, tab, dan header tabel (hindari ALL CAPS berjarak lebar).
  - Ukuran teks `<input>`, `<select>`, dan `<textarea>` di mobile minimal `16px` untuk mencegah *auto-zoom* Safari iOS.
  - Dilarang menggunakan em-dash (`—`) atau en-dash (`–`) pada teks antarmuka; gunakan koma, titik, titik dua, atau tanda kurung.
- **Grid & Spasi:** Kelipatan `4px` (`4, 8, 12, 16, 20, 24, 32`). Jarak antar elemen dalam satu grup selalu lebih kecil dari jarak antar grup.
- **Radius Berjenjang:** Badge/tag `6px`, tombol & input `8px`, kartu `12px`, modal/sheet `16px`.
- **Ikonografi:** Hanya `lucide-react` (`16-18px`, `strokeWidth: 1.75`, `aria-hidden="true"` pada ikon dekoratif). Nol emoji di UI chrome.
- **Gerak (`MOTION 1`):** Hanya transisi `color`, `background-color`, `border-color`, `opacity`, dan `transform` dengan durasi `120-160ms` (interaksi) atau `220ms` (dialog/sheet) dan kurva `cubic-bezier(0.22, 1, 0.36, 1)`. Patuhi `prefers-reduced-motion: reduce`. Dilarang `transition-all`, *hover card bounce*, atau animasi *pulse* berulang pada elemen non-live.

---

## 4. Tata Letak & Navigasi Responsif (3 Breakpoint)

### 4.1 Mobile (`< 768px` — Safari iOS & Chrome Android)
- **Viewport:** Gunakan `min-h-dvh` (bukan `100vh`) dan hormati `env(safe-area-inset-top)` / `env(safe-area-inset-bottom)`.
- **Compact Sticky Top Bar (`56px`, latar `--bg-anchor`):** Monogram + judul halaman di kiri, tombol Lonceng Notifikasi In-App ber-badge di kanan. Khusus Safari iOS non-standalone, tampilkan *banner* dismissible singkat panduan *"Tambahkan ke Layar Utama"* untuk mengaktifkan Web Push.
- **Unified Bottom Navigation Bar (maksimal 4 tab, tap target >= `44x44px`):**
  - **Karyawan:** `Absen` | `Jadwal` | `Pengajuan` | `Profil`.
  - **Multi-Role (Karyawan + SPV):** Tetap 4 tab agar lapang di layar `375px`, dengan *segmented control* di bagian atas halaman:
    1. `Absen` (absensi pribadi hari ini + riwayat ringkas)
    2. `Jadwal` (*Jadwal Saya* | *Jadwal Tim*)
    3. `Persetujuan` (badge jumlah antrean; *Tugas SPV* | *Pengajuan Saya*)
    4. `Profil` (profil karyawan, pengaturan tema, status Web Push, ganti password, keluar)
  - **Admin / HR di Mobile:** `Absen` (jika juga Karyawan) | `Persetujuan` (termasuk *override*) | `Rekap` (kartu ringkas per karyawan) | `Kelola` (membuka *bottom sheet* menu perusahaan).
  - **Super Admin di Mobile:** `Perusahaan` | `Profil`.
- **Reflow Tabel:** Tabel data desktop (Rekap, Riwayat, Audit Log, Daftar Karyawan) berubah menjadi *stacked cards* di mobile agar nol scroll horizontal pada halaman utama.

### 4.2 Tablet (`768px - 1023px`)
- **Collapsible Navigation Rail (`72px` kiri, `--bg-anchor`):** Ikon navigasi tetap terlihat dengan tombol ekspansi menjadi drawer penuh. Menjaga lebar konten untuk kalender tim dan tabel rekap tetap lega tanpa lompatan ekstrem dari mobile ke desktop.

### 4.3 Desktop (`>= 1024px`)
- **Persistent Left Sidebar (`240px`, `--bg-anchor` `#0F172A`):** Monogram `M` beraksen Amber + nama perusahaan di atas; menu terkelompok otomatis berdasarkan peran aktif pengguna:
  - **Pribadi** (Karyawan): Absen Hari Ini, Jadwal & Riwayat, Pengajuan Saya.
  - **Tim** (SPV): Tinjauan & Persetujuan (badge antrean), Jadwal Tim.
  - **Perusahaan** (Admin/HR): Rekap & Lock Periode, Izin/Sakit/Cuti, Karyawan & Tim, Lokasi & Hari Libur, Pengaturan & Audit Log.
  - **Platform** (Super Admin): Manajemen Perusahaan (Tenant).
- **Workspace (`max-width: 1280px`):**
  - Halaman Tinjauan SPV memakai *split-view* (daftar antrean di kiri, detail bukti teknis + foto selfie + aksi di kanan).
  - Tabel Rekap & Audit Log memakai *sticky header*, baris filter ringkas di atas, dan tombol ekspor `.xlsx` (utama) + `.csv` (sekunder).

---

## 5. Pola UX Wajib Sesuai Aturan Bisnis PRD

1. **Alur Absen & Anomali Non-Blokir:** Kartu Absen menjalankan proses secara *inline*: ambil GPS (`enableHighAccuracy: true`, `maximumAge: 0`) -> kamera depan (`capture="user"`, kompresi klien <= 300 KB jika wajib selfie aktif) -> kirim dengan *idempotency key* dan tombol terkunci selama proses. Bila terjadi anomali (di luar radius, akurasi GPS buruk, izin lokasi ditolak, atau tanpa jadwal/hari libur), tampilkan panel peringatan teknis berisi jarak aktual, akurasi, dan jenis kendala bersama 2 tombol jelas: **Coba Lagi** (sekunder) dan **Tetap Catat (Perlu Tinjauan SPV)** (primer).
2. **Filter Tim SPV Kondisional:** Dropdown pemilih tim pada *Jadwal Tim* dan *Tugas SPV* **hanya ditampilkan apabila SPV membawahi lebih dari 1 tim**.
3. **Anti Self-Approval Visual:** Pada daftar tinjauan atau koreksi, item milik akun pengguna sendiri tidak menampilkan tombol *Setujui/Tolak* dan menampilkan keterangan jelas bahwa persetujuan harus diproses oleh Admin/HR.
4. **Override Admin/HR Transparan:** Aksi *override* persetujuan oleh Admin/HR selalu menyertakan penanda eksplisit *"Override Admin/HR"* dan mewajibkan kolom alasan yang tersimpan di *Audit Log*.
5. **Lock Periode Terpandu:** Saat memilih rentang tanggal untuk *Lock Period*, sistem menampilkan hasil pemeriksaan item *Pending*. Jika masih ada catatan *"Perlu Tinjauan SPV"* atau pengajuan *Pending*, tombol kunci dinonaktifkan dan daftar item penghambat ditampilkan agar bisa langsung diselesaikan. Setelah dikunci, seluruh tampilan pada periode tersebut menampilkan *banner* status terkunci (*read-only*) dan aksi *Unlock* mewajibkan isian alasan.
6. **Keadaan Data & Aksesibilitas:** Setiap tampilan data wajib memiliki *loading state*, *empty state* jujur, dan *error state* dengan penyebab serta aksi lanjutan. Semua kontrol interaktif memiliki `cursor: pointer`, label terlihat pada setiap input, `aria-label` pada tombol ikon, serta navigasi keyboard penuh (`Tab`, `Enter`/`Space`, `Escape`).
