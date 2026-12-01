# Product Requirements Document (PRD) — Aplikasi Absensi dan Jadwal Kerja

**Versi:** 1.0 (Final — Siap Pengembangan)  
**Model Produk:** Multi-Tenant SaaS (PWA Mandiri)  
**Target Pengguna v1:** Perusahaan dengan karyawan *onsite* berbasis lokasi/cabang  
**Target Pengujian Perangkat:** Safari (iOS) dan Chrome (Android)  

---

## 1. Tujuan dan Cakupan Produk

### 1.1 Tujuan Utama
Membantu perusahaan mengetahui secara akurat **kapan karyawan dijadwalkan bekerja, apakah ia hadir sesuai waktu dan lokasi, serta alasan jika ia tidak hadir atau absensinya bermasalah**. Rekap kehadiran dapat dikunci per periode dan diekspor untuk kebutuhan HR maupun proses *payroll*.

### 1.2 Cakupan Versi 1 (In-Scope)
* Arsitektur **Multi-Tenant SaaS** dengan isolasi data per perusahaan (`company_id`/`tenant_id`).
* *Onboarding* perusahaan secara terkontrol melalui panel **Super Admin** (tanpa pendaftaran mandiri publik).
* Aplikasi berbasis **PWA** yang membutuhkan koneksi internet saat melakukan absensi.
* Khusus pekerja ***onsite*** dengan verifikasi radius lokasi (*geofencing*) berdasarkan jadwal kerja.
* Pengelolaan jadwal kerja (maksimal 1 shift per hari per karyawan, mendukung shift lintas tengah malam), kalender hari libur, absensi masuk/pulang, status terlambat & pulang cepat, tinjauan absen bermasalah, koreksi absensi, tukar shift mandiri antar rekan setim, pencatatan izin/sakit/cuti oleh Admin, *lock* periode, ekspor rekap `.xlsx` & `.csv`, notifikasi, dan *audit trail*.

### 1.3 Di Luar Cakupan Versi 1 (Out-of-Scope / Pengembangan Berikutnya)
* Pengajuan cuti mandiri oleh karyawan serta manajemen jatah/saldo cuti.
* Persetujuan bertingkat (*multi-level approval*).
* *Split shift* / *double shift* dalam satu tanggal kerja yang sama.
* Perhitungan jam istirahat dan pengajuan lembur (*overtime*).
* Pencarian pengganti untuk shift kosong (*open shift*).
* Mode absensi *offline* (*offline-first sync*).
* Pekerja *remote*/lapangan tanpa radius lokasi.
* Mekanisme *anti-cheat* tingkat lanjut (QR Code dinamis di lokasi, *face recognition*, *liveness detection*).
* Integrasi langsung (*API/webhook*) ke sistem HRIS atau *payroll* pihak ketiga.
* Pendaftaran tenant mandiri (*self-signup*) dan sistem *billing* otomatis.

---

## 2. Arsitektur Peran, Wewenang (RBAC), dan Struktur Organisasi

### 2.1 Daftar Peran dan Tanggung Jawab

| Peran | Level | Tanggung Jawab Utama |
|---|---|---|
| **Super Admin** | Platform | Membuat dan mengelola akun perusahaan (*tenant*), mengatur status aktif *tenant*, serta membuat akun Admin awal perusahaan. |
| **Admin / HR** | Perusahaan | Mengelola profil karyawan, tim/cabang, lokasi kerja, pengaturan perusahaan, kalender hari libur, dan hak akses. Mencatat izin, sakit, atau cuti yang disetujui. Melakukan *override* persetujuan jika diperlukan, mengunci/membuka periode rekap, serta mengekspor rekap. |
| **Supervisor (SPV)** | Tim / Cabang | Dapat membawahi **satu atau beberapa tim/cabang**. Mengatur jadwal tim yang diawasi, meninjau absensi berbendera *"Perlu Tinjauan SPV"*, serta menyetujui atau menolak pengajuan koreksi absensi dan tukar shift timnya. |
| **Karyawan** | Individu | Melihat jadwal dan riwayat kehadiran pribadi, melakukan absen masuk/pulang, mengajukan koreksi absensi, serta mengajukan atau menyetujui permintaan tukar shift. |

### 2.2 Aturan Wewenang dan Keamanan Akses
1. **Multi-Role:** Satu akun pengguna dapat memiliki lebih dari satu peran di dalam perusahaan (misalnya Karyawan + Supervisor, atau Karyawan + Admin).
2. **Pemisahan Tim Kerja vs Tim yang Diawasi:** Di tingkat database, tim tempat seorang pengguna bekerja dipisahkan dari daftar tim yang diawasinya sebagai SPV. Di tingkat antarmuka (UI), pemilih/filter tim hanya ditampilkan jika SPV membawahi lebih dari satu tim.
3. **Anti *Self-Approval*:** Sistem melarang keras pengguna menyetujui tinjauan absensi, pengajuan koreksi, maupun tukar shift milik dirinya sendiri, meskipun ia memiliki peran Supervisor atau Admin.
4. ***Override* Persetujuan oleh Admin/HR:** Apabila Supervisor sedang tidak tersedia (cuti/sakit/nonaktif) atau yang mengajukan adalah Supervisor itu sendiri, Admin/HR berwenang melakukan *override* (menyetujui/menolak) dengan catatan permanen di *Audit Log*.
5. **Batasan Data Karyawan:** Data profil dibatasi pada kebutuhan operasional, yaitu ID karyawan, nama, email, tim, lokasi kerja *default*, peran, dan status akun.

---

## 3. Pengaturan Perusahaan (*Tenant Configuration*)

Setiap perusahaan memiliki konfigurasi mandiri yang dapat diatur oleh Admin:
1. **Wajib Foto Selfie:** Aktif / Nonaktif (opsional per perusahaan).
2. **Toleransi Keterlambatan (*Grace Period*):** Dalam menit (misal *default* `0` atau `10` menit) untuk perhitungan status Terlambat dan Pulang Cepat.
3. **Jendela Absen Masuk (*Clock-in Window*):** Batas waktu paling awal sebelum jam mulai shift karyawan boleh menekan absen masuk (*default* **1 jam**, dapat diatur antara 15 menit s/d 3 jam).
4. **Jendela Absen Pulang (*Clock-out Window*):** Batas waktu paling lambat setelah jam selesai shift karyawan boleh menekan absen pulang (*default* **4 jam**, dapat diatur antara 1 jam s/d 6 jam).
5. **Batas Pengajuan Koreksi:** Maksimal jumlah hari ke belakang dari tanggal shift karyawan diperbolehkan mengajukan koreksi (*default* **7 hari**).
6. **Retensi Foto Selfie:** Masa simpan otomatis foto selfie di *object storage* sebelum dibersihkan secara berkala (*default* **6 bulan** atau **12 bulan**).

---

## 4. Spesifikasi Fitur dan Aturan Bisnis

### 4.1 Autentikasi dan Manajemen Akun
* **Metode Login:** **Email + Password**.
* **Lupa Password Mandiri (Jalur Utama):** Karyawan memicu permintaan reset password dari halaman login, lalu sistem mengirim tautan reset ke email terdaftar.
* **Bantuan Admin (Ganti Email / Reset Darurat):** Admin dapat langsung mengubah email atau membantu reset akun karyawan tanpa menunggu persetujuan SPV, dengan 3 pagar keamanan wajib:
  1. Admin wajib mengisi **alasan perubahan** dan aksi tercatat permanen di *Audit Log* (pelaku, waktu, nilai lama, nilai baru).
  2. Sistem mengirim **notifikasi otomatis** ke email lama, email baru, dan mencatatnya di log aktivitas.
  3. Admin tidak diperkenankan menetapkan *password* permanen untuk karyawan; Admin hanya memicu kirim ulang tautan reset atau membuat *temporary password* yang **wajib langsung diganti** saat login pertama (*force change password*), sekaligus mencabut seluruh sesi login lama karyawan tersebut.

### 4.2 Lokasi Kerja, Zona Waktu, dan Jadwal
* **Lokasi Kerja & Geofence:** Admin mendaftarkan lokasi kerja berupa nama lokasi, koordinat (*latitude*, *longitude*), radius absensi (meter), batas akurasi GPS yang diterima (meter), dan **zona waktu (*timezone*: WIB/WITA/WIT)**.
* **Acuan Lokasi & Zona Waktu (*Source of Truth*):** Lokasi kerja di profil karyawan hanya berfungsi sebagai nilai *default* saat membuat jadwal. Saat absensi berlangsung, **lokasi yang tertera pada jadwal hari tersebut** adalah satu-satunya acuan radius geofence dan zona waktu untuk menghitung keterlambatan, pulang cepat, serta batas pergantian hari.
* **Aturan Shift:**
  * Maksimal **1 shift per karyawan per tanggal kerja** pada v1.
  * **Shift lintas tengah malam** (misal 22:00–07:00) tetap dihitung sebagai satu shift yang terikat pada tanggal mulai shift.
* **Kalender Hari Libur Perusahaan:** Admin dapat mengelola daftar tanggal hari libur nasional/perusahaan.
  * Tanggal hari libur + tidak ada jadwal $\rightarrow$ status rekap **Hari Libur**.
  * Bukan hari libur + tidak ada jadwal $\rightarrow$ status rekap **Tidak Dijadwalkan**.
  * Tanggal hari libur + karyawan dijadwalkan masuk $\rightarrow$ jadwal berlaku normal, dan rekap menampilkan status kehadiran normal disertai keterangan bahwa tanggal tersebut adalah hari libur.
* **Perubahan Jadwal:** Setiap perubahan jadwal menyimpan nilai sebelum dan sesudah di *Audit Log*. Jika jadwal diubah pada tanggal yang sudah memiliki catatan absensi (selama periode belum dikunci), sistem **otomatis menghitung ulang** status Terlambat dan Pulang Cepat.

### 4.3 Absensi Terverifikasi, Penanganan Anomali, dan Anti-Fraud
* **Waktu Server & Idempotency:** Waktu masuk dan pulang selalu dicatat menggunakan **waktu server (UTC)**, bukan jam perangkat pengguna. Setiap aksi absen menyertakan *idempotency key* dari *frontend* agar ketukan ulang atau pengiriman ulang saat jaringan tidak stabil hanya menghasilkan satu catatan.
* **Pengambilan GPS di PWA:** *Frontend* wajib meminta koordinat baru dengan parameter `enableHighAccuracy: true` dan `maximumAge: 0` untuk menghindari penggunaan *cache* lokasi lama.
* **Foto Selfie (Jika Diaktifkan Perusahaan):** Pengambilan foto wajib langsung dari kamera depan (`capture="user"`, tanpa opsi unggah dari galeri). Foto wajib **dikompres otomatis di sisi browser** (target maksimal 200–300 KB, format JPEG/WebP) sebelum diunggah ke *object storage*.
* **Mitigasi *Fake GPS*:** Versi 1 tidak mengklaim pencegahan *Fake GPS* secara mutlak karena keterbatasan API browser PWA. Mitigasi dilakukan melalui bukti foto berlatar lokasi kerja (jika aktif) serta penyimpanan log anomali teknis (nilai akurasi, jarak aktual, dan perpindahan tidak wajar).
* **Jendela Waktu Absensi:**
  * **Absen Masuk:** Terbuka mulai dari *Jendela Absen Masuk* sebelum jam mulai shift hingga jam selesai shift berakhir. Karyawan yang masuk setelah jam mulai shift + *grace period* tetap dapat absen dan tercatat dengan status **Terlambat** beserta jumlah menit keterlambatannya.
  * **Absen Pulang:** Terbuka setelah absen masuk hingga batas *Jendela Absen Pulang* setelah jam selesai shift. Karyawan yang pulang sebelum jam selesai shift dikurangi *grace period* tercatat dengan status **Pulang Cepat** beserta jumlah menitnya.
  * **Melewati Batas *Cut-off*:** Setelah *Jendela Absen Pulang* berakhir, *background job* otomatis menandai shift sebagai **Belum Lengkap** (jika ada catatan masuk tanpa pulang) atau **Tidak Hadir** (jika tidak ada catatan masuk sama sekali).
* **Penanganan Absen Bermasalah & Tanpa Jadwal (Tidak Memblokir Keras):**
  * Apabila izin lokasi ditolak, akurasi GPS di bawah ambang batas, posisi berada di luar radius, **atau karyawan melakukan absen pada hari tanpa jadwal/hari libur**, sistem **tetap mengizinkan pencatatan absen** menggunakan waktu server, namun langsung memberi bendera **"Perlu Tinjauan SPV"**.
  * Layar menampilkan alasan kendala serta opsi **Coba Lagi** atau **Tetap Catat (Perlu Tinjauan SPV) / Ajukan Koreksi**.
  * Sistem secara otomatis melampirkan **bukti teknis** pada catatan tersebut: koordinat terakhir (jika tersedia), jarak aktual dari titik lokasi (meter), nilai akurasi GPS (meter), dan jenis anomali/error.

### 4.4 Tinjauan Absensi dan Koreksi Absensi
* **Tinjauan Absen Bermasalah ("Perlu Tinjauan SPV"):**
  * SPV melihat daftar absen berbendera *"Perlu Tinjauan SPV"* beserta bukti teknis dan foto selfie (jika ada).
  * Jika SPV **Menyetujui**, absen dihitung hadir dengan status verifikasi **Disetujui Manual**.
  * Jika SPV **Menolak**, catatan absen ditandai **Ditolak / Tidak Sah** (tidak dihitung hadir di rekap), namun seluruh data dan keputusan tetap tersimpan utuh di riwayat audit.
* **Pengajuan Koreksi Manual (Misal Lupa Absen):**
  * Karyawan mengisi jam masuk/pulang yang diusulkan serta alasan koreksi dalam batas maksimal hari pengajuan yang diatur perusahaan (dan selama periode belum dikunci).
  * SPV meninjau untuk menyetujui atau menolak dengan catatan alasan.
  * Rekap secara tegas membedakan absensi **Terverifikasi Lokasi** dengan **Koreksi / Disetujui Manual**.
* **Pembatalan dan Pengajuan Ulang:**
  * Pengaju dapat membatalkan (*cancel*) pengajuan selama statusnya masih *Pending* (belum diputuskan SPV).
  * Jika pengajuan ditolak, karyawan diperbolehkan membuat pengajuan baru; riwayat pengajuan lama yang ditolak tidak ditimpa dan tetap tersimpan di audit.

### 4.5 Tukar Shift
* **Alur Operasional:** Karyawan A mencari sendiri rekan pengganti (Karyawan B) yang bersedia $\rightarrow$ A mengajukan tukar shift ke B melalui sistem $\rightarrow$ B menyetujui $\rightarrow$ SPV memutuskan menyetujui atau menolak.
* **Aturan Pengaman Sistem:**
  1. **Satu Paket Jadwal:** Pertukaran memindahkan paket penuh berupa **jam shift dan lokasi kerja** secara bersamaan.
  2. **Batasan v1:** Hanya diperbolehkan antara dua karyawan dalam **tim yang sama** pada **tanggal kerja yang sama** yang keduanya sudah memiliki jadwal.
  3. **Validasi Kondisi Terkini & Bentrok Lintas Hari:** Sebelum pertukaran diterapkan saat SPV menyetujui, sistem memvalidasi ulang bahwa kedua jadwal awal belum berubah dan tidak menimbulkan **irisan jam kerja aktual** (termasuk bentrok dengan shift malam dari tanggal sebelumnya atau shift keesokan harinya).
  4. **Kedaluwarsa Otomatis (*Auto-Expire*):** Pengajuan tukar shift otomatis berstatus **Expired** apabila hingga jam mulai shift yang paling awal tiba—atau salah satu pihak sudah terlanjur melakukan *clock-in*—belum mendapat persetujuan penuh dari rekan dan SPV.
  5. **Pembatalan:** Pengaju dapat membatalkan permintaan tukar shift selama belum diputuskan SPV.

### 4.6 Siklus Hidup Karyawan dan Perubahan Data di Tengah Periode
* **Penonaktifan Karyawan (*Resign*):**
  * Menggunakan mekanisme ***soft-deactivate*** (dilarang menghapus permanen / *hard delete* agar riwayat kehadiran dan *payroll* tetap utuh).
  * Saat dinonaktifkan, sistem otomatis: (1) mencabut seluruh sesi login aktif, (2) membatalkan seluruh jadwal masa depan mulai tanggal efektif nonaktif, dan (3) membatalkan seluruh pengajuan koreksi maupun tukar shift milik karyawan tersebut yang masih *Pending*.
* **Mutasi Tim atau Lokasi:**
  * Setiap entri jadwal dan catatan absensi wajib menyimpan ***snapshot* `team_id` dan `location_id` pada saat kejadian**. Mutasi profil karyawan di tengah bulan tidak mengubah riwayat tim/cabang pada laporan tanggal-tanggal sebelumnya.
* **Pencatatan Izin, Sakit, atau Cuti oleh Admin:**
  * Pencatatan Izin, Sakit, atau Cuti untuk tanggal tertentu otomatis menimpa status **Tidak Hadir** atau **Belum Lengkap** (termasuk untuk input susulan, selama periode belum dikunci).
  * Apabila pada tanggal tersebut karyawan sudah sempat melakukan *clock-in* (misal sakit di tengah shift), sistem tetap menyimpan catatan jam *clock-in* di riwayat sambil menampilkan status utama **Izin / Sakit / Cuti** beserta penanda khusus bahwa karyawan sempat hadir.

### 4.7 Rekap Kehadiran, *Lock* Periode, dan Ekspor
* **Status Kehadiran yang Dibedakan di Rekap:** Hadir (Tepat Waktu / Terlambat / Pulang Cepat), Absensi Belum Lengkap, Tidak Hadir, Ditolak / Tidak Sah, Izin, Sakit, Cuti, Hari Libur, dan Tidak Dijadwalkan.
* **Status Verifikasi:** Terverifikasi Lokasi, Disetujui Manual (Tinjauan/Koreksi), dan Perlu Tinjauan SPV.
* **Perhitungan Durasi Kerja v1:** Menampilkan jadwal berlaku, waktu aktual masuk/pulang, **durasi kerja kotor** (*clock-out* dikurangi *clock-in* tanpa potongan jam istirahat), total menit terlambat, dan total menit pulang cepat.
* **Kunci Periode (*Lock Period*):**
  * Admin dapat memilih rentang tanggal bebas (misal 21–20 atau 26–25) untuk mengunci periode.
  * **Validasi Ketat:** Sistem **memblokir** aksi kunci periode apabila masih terdapat catatan *"Perlu Tinjauan SPV"* atau pengajuan koreksi/tukar shift berstatus *Pending* pada rentang tanggal tersebut, lalu menampilkan daftar item yang harus diselesaikan terlebih dahulu.
  * Setelah dikunci, seluruh jadwal, absensi, koreksi, dan pencatatan izin/sakit/cuti pada rentang tersebut menjadi ***read-only***.
  * Pembukaan kembali (*unlock*) hanya dapat dilakukan oleh Admin dengan **wajib mengisi alasan** dan tercatat di *Audit Log*.
* **Format Ekspor:** Admin dapat memfilter rekap berdasarkan periode, tim/cabang, dan karyawan, lalu mengekspornya dalam format:
  * **Excel (`.xlsx`) — Format Utama (2 Sheet):**
    * *Sheet 1 (Ringkasan per Karyawan):* Total hari terjadwal, hadir, total menit terlambat, total menit pulang cepat, sakit, izin, cuti, belum lengkap, tidak hadir, serta total durasi kerja kotor.
    * *Sheet 2 (Detail Harian):* Rincian per karyawan per tanggal meliputi *snapshot* tim/lokasi, jadwal, jam masuk/pulang, durasi kotor, menit telat/pulang cepat, status kehadiran, status verifikasi, dan catatan khusus (misal hari libur / sempat hadir).
  * **CSV (`.csv`) — Format Alternatif** untuk kebutuhan impor ke perangkat lunak eksternal.

---

## 5. Notifikasi dan *Audit Trail*

### 5.1 Strategi Notifikasi
* **Web Push Notification:** Aktif sejak v1 untuk pemberitahuan *real-time* (dilengkapi panduan singkat *"Add to Home Screen"* bagi pengguna Safari iOS).
* **In-App Notification (Wajib Pendamping):** Ikon lonceng dengan *badge* penghitung dan halaman daftar tugas (*action items*) di dalam aplikasi agar tidak ada pengajuan yang terlewat jika izin *push* ditolak.
* **Email *Fallback*:** Dikirim otomatis untuk kejadian kritis, yaitu reset/perubahan email & password, ajakan tukar shift ke rekan, serta keputusan persetujuan/penolakan pengajuan.

### 5.2 *Audit Trail* (*Immutable*)
Setiap peristiwa sensitif wajib dicatat secara permanen (tidak dapat diubah/dihapus) dengan informasi minimal: `tenant_id`, pelaku (`actor_id`), waktu (UTC), jenis aksi, entitas target, nilai sebelum & sesudah, serta alasan (jika berlaku). Cakupan audit meliputi:
* Perubahan jadwal kerja.
* Keputusan tinjauan absensi bermasalah, koreksi absensi, dan tukar shift.
* Aksi *override* persetujuan oleh Admin/HR.
* Pencatatan atau perubahan Izin/Sakit/Cuti.
* Perubahan email, reset akun oleh Admin, dan penonaktifan karyawan.
* Penguncian (*lock*) dan pembukaan kembali (*unlock*) periode rekap.

---

## 6. Spesifikasi Arsitektur dan *Tech Stack*

| Lapisan | Teknologi Terpilih | Catatan Implementasi Kunci |
|---|---|---|
| **Frontend (PWA)** | **React + TypeScript + Vite** | Menggunakan `vite-plugin-pwa` untuk Service Worker & Web Push; kompresi foto selfie di sisi klien sebelum unggah; pengiriman *idempotency key* pada aksi absen. |
| **Backend API** | **Python (FastAPI)** | Validasi skema dengan Pydantic; dokumentasi otomatis OpenAPI/Swagger; pemrosesan ekspor `.xlsx` & `.csv`; *middleware* isolasi `tenant_id` di setiap *request*. |
| **Database** | **PostgreSQL** | Penyimpanan seluruh waktu dalam `TIMESTAMPTZ` (UTC); transaksi *atomic* untuk tukar shift & *lock* periode; query SQL/PostGIS untuk perhitungan radius geofence dan agregasi rekap. |
| **Object Storage** | **Cloudflare R2 / AWS S3** | Penyimpanan foto selfie terkompresi dengan kebijakan *lifecycle*/retensi pembersihan otomatis. |
| **Background Worker** | **Cron / Scheduled Worker** | Peka terhadap *timezone* masing-masing lokasi untuk menandai status **Belum Lengkap** / **Tidak Hadir** lewat *cut-off*, menandai tukar shift **Expired**, serta membersihkan foto melewati masa retensi. |

---

## 7. Kriteria Penerimaan Utama (*Acceptance Criteria*)

1. **Isolasi Multi-Tenant & RBAC:** Data antar perusahaan terisolasi penuh. Supervisor yang membawahi 2 tim hanya dapat mengakses kedua tim tersebut. Pengguna dengan peran ganda (Karyawan + SPV) tidak dapat menyetujui koreksi atau tinjauan absensinya sendiri, dan Admin dapat melakukan *override* yang tercatat di *Audit Log*.
2. **Verifikasi Lokasi, Selfie, & Idempotency:** Absensi dari dalam radius dengan akurasi memenuhi syarat tersimpan dengan waktu server (UTC) berstatus **Terverifikasi Lokasi**. Jika wajib selfie aktif, foto terkompresi tersimpan di *object storage*. Ketukan berulang hanya menghasilkan 1 catatan absensi.
3. **Absensi Bermasalah & Tanpa Jadwal:** Absensi di luar radius, GPS tidak akurat, izin lokasi ditolak, atau di hari tanpa jadwal tetap tercatat dengan bendera **Perlu Tinjauan SPV** lengkap dengan bukti teknisnya. Jika SPV menolak, status berubah menjadi **Ditolak / Tidak Sah** dan tidak dihitung hadir di rekap.
4. **Shift Lintas Tengah Malam, Toleransi, & *Cut-off*:** Absen pulang setelah tengah malam terikat pada tanggal mulai shift yang benar. Status Terlambat dan Pulang Cepat dihitung berdasarkan *timezone* lokasi jadwal dan *grace period* perusahaan. Lewat jendela *cut-off* pulang, *worker* otomatis menandai **Belum Lengkap** atau **Tidak Hadir**.
5. **Tukar Shift & *Auto-Expire*:** A dan B dalam tim yang sama bertukar jadwal (jam + lokasi) pada tanggal yang sama setelah B dan SPV menyetujui. Sistem menolak persetujuan jika jadwal awal berubah atau menimbulkan bentrok jam lintas hari. Jika jam mulai shift paling awal tiba atau salah satu sudah *clock-in* sebelum disetujui penuh, pengajuan otomatis berstatus **Expired**.
6. **Siklus Hidup Karyawan & *Snapshot*:** Karyawan yang dinonaktifkan kehilangan sesi login, jadwal masa depannya dibatalkan, dan tiket *pending* dibatalkan tanpa menghapus riwayat masa lalu. Mutasi tim/lokasi di tengah bulan tidak mengubah tim/lokasi pada rekap tanggal sebelumnya.
7. **Izin/Sakit/Cuti, *Lock* Periode, & Ekspor:** Input Sakit/Izin/Cuti oleh Admin menimpa status Tidak Hadir/Belum Lengkap (dan mempertahankan catatan *clock-in* jika sempat hadir). Sistem memblokir *Lock Period* jika masih ada item *Pending* di rentang tersebut. Setelah terkunci, data menjadi *read-only*, dan ekspor `.xlsx` menghasilkan 2 sheet (Ringkasan & Detail Harian) yang konsisten dengan rekap di layar.