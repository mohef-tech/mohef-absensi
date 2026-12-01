# Entity Relationship Diagram (ERD) & Desain Skema Database — Aplikasi Absensi dan Jadwal Kerja (v1.0)

**Database Engine:** PostgreSQL 16+  
**Ekstensi Wajib:** `btree_gist` (untuk `ExcludeConstraint` non-overlap pada `period_locks`)  
**Source of Truth Bisnis:** `docs/PRD_Absensi_dan_Jadwal_Kerja_v1.0.md`

Dokumen ini mendefinisikan desain skema database PostgreSQL secara lengkap (18 tabel, meliputi seluruh entitas inti beserta tabel relasi `team_supervisors`) untuk arsitektur **Multi-Tenant SaaS** dengan isolasi data berbasis `company_id`.

---

## 1. Konvensi Global Skema

1. **Primary Key:** Seluruh tabel entitas menggunakan `UUID` sebagai primary key (`id`), kecuali tabel relasi `team_supervisors` yang menggunakan composite PK `(team_id, user_id)`.
2. **Zona Waktu (Timestamps):** Seluruh kolom waktu (`created_at`, `updated_at`, `start_at`, `end_at`, `clock_in_at`, `clock_out_at`, `expires_at`, dsb.) wajib bertipe `TIMESTAMPTZ` dan disimpan dalam **UTC**. Konversi tampilan dan perhitungan *grace period* / pergantian hari dilakukan berdasarkan `locations.timezone` (IANA: `Asia/Jakarta`, `Asia/Makassar`, `Asia/Jayapura`).
3. **Tanggal Kerja (`work_date`):** Bertipe `DATE` (tanpa komponen jam/timezone), merepresentasikan tanggal mulai shift dalam zona waktu lokasi kerja. Shift lintas tengah malam (misal 22:00–07:00) tetap terikat pada `work_date` tanggal mulai shift.
4. **JSONB:** Digunakan untuk konfigurasi tenant (`companies.settings`), multi-role (`users.roles`), metadata teknis & bendera anomali (`attendance_records.clock_in_meta`, `clock_out_meta`, `review_flags`, `attendance_corrections.technical_evidence`), payload notifikasi (`notifications.payload`), dan snapshot historis/audit (`schedule_histories`, `audit_logs`).
5. **Isolasi Multi-Tenant:** Setiap tabel operasional menyertakan `company_id NOT NULL`. Pengecualian `company_id NULLABLE` hanya berlaku pada:
   - `users` (khusus platform **Super Admin** dengan `is_super_admin = true`),
   - `audit_logs` (aksi level platform oleh Super Admin),
   - `notifications` (notifikasi sistem/platform jika diperlukan).
6. **Immutability & Soft-Deactivate:**
   - Karyawan tidak pernah di-*hard delete* (`users.is_active = false`, `users.deactivated_at` terisi).
   - `audit_logs` dan `schedule_histories` bersifat *append-only* (immutable, tanpa `updated_at`).
   - Mutasi tim/lokasi tidak merusak histori karena `schedules` dan `attendance_records` menyimpan *snapshot* `team_id` dan `location_id`.

---

## 2. Diagram Relasi (Mermaid ERD)

```mermaid
erDiagram
    companies ||--o{ teams : "memiliki"
    companies ||--o{ locations : "memiliki"
    companies ||--o{ users : "memiliki"
    companies ||--o{ company_holidays : "mengatur"
    companies ||--o{ schedules : "memiliki"
    companies ||--o{ attendance_records : "mencatat"
    companies ||--o{ period_locks : "mengunci"
    companies ||--o{ attendance_corrections : "memiliki"
    companies ||--o{ shift_swaps : "memiliki"
    companies ||--o{ leave_records : "mencatat"
    companies ||--o{ notifications : "mengirim"
    companies ||--o{ audit_logs : "merekam"

    teams ||--o{ users : "anggota_saat_ini"
    teams ||--o{ team_supervisors : "diawasi_oleh"
    users ||--o{ team_supervisors : "mengawasi"

    locations ||--o{ users : "lokasi_default"
    locations ||--o{ schedules : "acuan_geofence_tz"
    locations ||--o{ attendance_records : "snapshot_lokasi"

    teams ||--o{ schedules : "snapshot_tim"
    teams ||--o{ attendance_records : "snapshot_tim"

    users ||--o{ user_sessions : "memiliki"
    users ||--o{ password_reset_tokens : "memiliki"
    users ||--o{ push_subscriptions : "mendaftarkan"
    users ||--o{ notifications : "menerima"
    users ||--o{ audit_logs : "pelaku_actor"

    users ||--o{ schedules : "dijadwalkan"
    schedules ||--o{ schedule_histories : "riwayat_ubah"
    users ||--o{ schedule_histories : "diubah_oleh"

    users ||--o{ attendance_records : "melakukan_absen"
    users ||--o{ attendance_records : "meninjau_reviewed_by"
    schedules ||--o{ attendance_records : "terkait_jadwal"

    users ||--o{ period_locks : "mengunci_locked_by"
    users ||--o{ period_locks : "membuka_unlocked_by"

    users ||--o{ attendance_corrections : "mengajukan"
    users ||--o{ attendance_corrections : "meninjau"
    attendance_records ||--o{ attendance_corrections : "dikoreksi"

    users ||--o{ shift_swaps : "requester"
    users ||--o{ shift_swaps : "target_user"
    users ||--o{ shift_swaps : "meninjau"
    schedules ||--o{ shift_swaps : "requester_schedule"
    schedules ||--o{ shift_swaps : "target_schedule"

    users ||--o{ leave_records : "karyawan"
    users ||--o{ leave_records : "dicatat_oleh"

    companies {
        uuid id PK
        varchar name
        boolean is_active
        jsonb settings
        timestamptz created_at
        timestamptz updated_at
    }

    teams {
        uuid id PK
        uuid company_id FK
        varchar name
        timestamptz created_at
        timestamptz updated_at
    }

    locations {
        uuid id PK
        uuid company_id FK
        varchar name
        double_precision latitude
        double_precision longitude
        integer radius_meters
        integer max_gps_accuracy_meters
        varchar timezone
        timestamptz created_at
        timestamptz updated_at
    }

    users {
        uuid id PK
        uuid company_id FK
        varchar employee_code
        varchar email
        varchar password_hash
        varchar full_name
        uuid team_id FK
        uuid default_location_id FK
        jsonb roles
        boolean is_super_admin
        boolean must_change_password
        boolean is_active
        timestamptz deactivated_at
        timestamptz created_at
        timestamptz updated_at
    }

    team_supervisors {
        uuid team_id PK,FK
        uuid user_id PK,FK
        timestamptz created_at
    }

    company_holidays {
        uuid id PK
        uuid company_id FK
        date holiday_date
        varchar name
        timestamptz created_at
        timestamptz updated_at
    }

    user_sessions {
        uuid id PK
        uuid user_id FK
        varchar refresh_token_hash UK
        timestamptz expires_at
        timestamptz revoked_at
        timestamptz created_at
        timestamptz updated_at
    }

    password_reset_tokens {
        uuid id PK
        uuid user_id FK
        varchar token_hash UK
        timestamptz expires_at
        timestamptz used_at
        timestamptz created_at
        timestamptz updated_at
    }

    notifications {
        uuid id PK
        uuid company_id FK
        uuid user_id FK
        varchar type
        varchar title
        text body
        jsonb payload
        boolean is_read
        timestamptz created_at
        timestamptz updated_at
    }

    push_subscriptions {
        uuid id PK
        uuid user_id FK
        text endpoint UK
        varchar p256dh
        varchar auth
        timestamptz created_at
        timestamptz updated_at
    }

    audit_logs {
        uuid id PK
        uuid company_id FK
        uuid actor_id FK
        varchar action
        varchar entity_type
        uuid entity_id
        jsonb old_values
        jsonb new_values
        text reason
        timestamptz created_at
    }

    schedules {
        uuid id PK
        uuid company_id FK
        uuid user_id FK
        uuid team_id FK
        uuid location_id FK
        date work_date
        timestamptz start_at
        timestamptz end_at
        varchar status
        timestamptz created_at
        timestamptz updated_at
    }

    schedule_histories {
        uuid id PK
        uuid schedule_id FK
        varchar change_source
        jsonb old_data
        jsonb new_data
        uuid changed_by FK
        text reason
        timestamptz created_at
    }

    attendance_records {
        uuid id PK
        uuid company_id FK
        uuid user_id FK
        uuid schedule_id FK
        uuid team_id FK
        uuid location_id FK
        date work_date
        timestamptz clock_in_at
        timestamptz clock_out_at
        jsonb clock_in_meta
        jsonb clock_out_meta
        varchar status
        varchar verification_status
        jsonb review_flags
        integer late_minutes
        integer early_leave_minutes
        uuid reviewed_by FK
        text review_note
        varchar idempotency_key
        timestamptz created_at
        timestamptz updated_at
    }

    period_locks {
        uuid id PK
        uuid company_id FK
        date start_date
        date end_date
        boolean is_locked
        uuid locked_by FK
        timestamptz locked_at
        uuid unlocked_by FK
        timestamptz unlocked_at
        text unlock_reason
        timestamptz created_at
        timestamptz updated_at
    }

    attendance_corrections {
        uuid id PK
        uuid company_id FK
        uuid user_id FK
        uuid attendance_record_id FK
        date work_date
        timestamptz proposed_clock_in_at
        timestamptz proposed_clock_out_at
        text reason
        jsonb technical_evidence
        varchar status
        uuid reviewed_by FK
        timestamptz reviewed_at
        text review_note
        timestamptz created_at
        timestamptz updated_at
    }

    shift_swaps {
        uuid id PK
        uuid company_id FK
        uuid requester_id FK
        uuid target_user_id FK
        date work_date
        uuid requester_schedule_id FK
        uuid target_schedule_id FK
        text reason
        varchar status
        timestamptz peer_responded_at
        uuid reviewed_by FK
        timestamptz reviewed_at
        text review_note
        timestamptz created_at
        timestamptz updated_at
    }

    leave_records {
        uuid id PK
        uuid company_id FK
        uuid user_id FK
        date work_date
        varchar leave_type
        text note
        uuid recorded_by FK
        timestamptz created_at
        timestamptz updated_at
    }
```

---

## 3. Spesifikasi Detail Tabel, Kolom, dan Constraints

### 3.1 Modul Organisasi & Tenant (`backend/app/modules/company/models.py`)

#### 1. `companies`
Menyimpan profil perusahaan (*tenant*) beserta pengaturan kebijakan absensi per perusahaan.

| Kolom | Tipe PostgreSQL | Null | Default | Keterangan |
|---|---|---|---|---|
| `id` | `UUID` | NOT NULL | `gen_random_uuid()` | Primary Key |
| `name` | `VARCHAR(255)` | NOT NULL | — | Nama perusahaan |
| `is_active` | `BOOLEAN` | NOT NULL | `true` | Status aktif tenant (dikontrol Super Admin) |
| `settings` | `JSONB` | NOT NULL | Lihat di bawah | Konfigurasi mandiri perusahaan |
| `created_at` | `TIMESTAMPTZ` | NOT NULL | `now()` | Waktu dibuat (UTC) |
| `updated_at` | `TIMESTAMPTZ` | NOT NULL | `now()` | Waktu terakhir diubah (UTC) |

Struktur default `settings` (`JSONB`):
```json
{
  "require_selfie": false,
  "grace_late_mins": 0,
  "grace_early_mins": 0,
  "clock_in_before_mins": 60,
  "clock_out_after_mins": 240,
  "correction_deadline_days": 7,
  "selfie_retention_months": 6
}
```

#### 2. `teams`
Menyimpan daftar tim atau cabang milik perusahaan.

| Kolom | Tipe PostgreSQL | Null | Default | Keterangan |
|---|---|---|---|---|
| `id` | `UUID` | NOT NULL | `gen_random_uuid()` | Primary Key |
| `company_id` | `UUID` | NOT NULL | — | FK → `companies.id` (`ON DELETE RESTRICT`) |
| `name` | `VARCHAR(150)` | NOT NULL | — | Nama tim/cabang |
| `created_at` | `TIMESTAMPTZ` | NOT NULL | `now()` | UTC |
| `updated_at` | `TIMESTAMPTZ` | NOT NULL | `now()` | UTC |

Constraints & Indexes:
- `UNIQUE (company_id, name)` (`uq_teams_company_name`)
- `INDEX ix_teams_company_id (company_id)`

#### 3. `locations`
Menyimpan lokasi kerja *onsite*, koordinat geofence, batas akurasi GPS, dan zona waktu acuan.

| Kolom | Tipe PostgreSQL | Null | Default | Keterangan |
|---|---|---|---|---|
| `id` | `UUID` | NOT NULL | `gen_random_uuid()` | Primary Key |
| `company_id` | `UUID` | NOT NULL | — | FK → `companies.id` (`ON DELETE RESTRICT`) |
| `name` | `VARCHAR(150)` | NOT NULL | — | Nama lokasi kerja |
| `latitude` | `DOUBLE PRECISION` | NOT NULL | — | Garis lintang (-90 s/d 90) |
| `longitude` | `DOUBLE PRECISION` | NOT NULL | — | Garis bujur (-180 s/d 180) |
| `radius_meters` | `INTEGER` | NOT NULL | — | Radius geofence dalam meter (> 0) |
| `max_gps_accuracy_meters` | `INTEGER` | NOT NULL | `100` | Ambang batas akurasi GPS yang diterima dalam meter (> 0) |
| `timezone` | `VARCHAR(64)` | NOT NULL | `'Asia/Jakarta'` | IANA timezone (`Asia/Jakarta`, `Asia/Makassar`, `Asia/Jayapura`) |
| `created_at` | `TIMESTAMPTZ` | NOT NULL | `now()` | UTC |
| `updated_at` | `TIMESTAMPTZ` | NOT NULL | `now()` | UTC |

Constraints & Indexes:
- `UNIQUE (company_id, name)` (`uq_locations_company_name`)
- `CHECK (latitude >= -90 AND latitude <= 90)`
- `CHECK (longitude >= -180 AND longitude <= 180)`
- `CHECK (radius_meters > 0)`
- `CHECK (max_gps_accuracy_meters > 0)`
- `INDEX ix_locations_company_id (company_id)`

#### 4. `users`
Menyimpan seluruh pengguna (Karyawan, Supervisor, Admin/HR, dan Super Admin platform).

| Kolom | Tipe PostgreSQL | Null | Default | Keterangan |
|---|---|---|---|---|
| `id` | `UUID` | NOT NULL | `gen_random_uuid()` | Primary Key |
| `company_id` | `UUID` | NULL | `NULL` | FK → `companies.id` (`ON DELETE RESTRICT`); `NULL` khusus Super Admin |
| `employee_code` | `VARCHAR(64)` | NULL | `NULL` | ID karyawan internal perusahaan (`NULL` untuk Super Admin) |
| `email` | `VARCHAR(255)` | NOT NULL | — | Email login (disimpan *lowercase*) |
| `password_hash` | `VARCHAR(255)` | NOT NULL | — | Hash password (Argon2/Bcrypt) |
| `full_name` | `VARCHAR(255)` | NOT NULL | — | Nama lengkap |
| `team_id` | `UUID` | NULL | `NULL` | FK → `teams.id` (`ON DELETE SET NULL`); tim kerja karyawan saat ini |
| `default_location_id` | `UUID` | NULL | `NULL` | FK → `locations.id` (`ON DELETE SET NULL`); lokasi default saat membuat jadwal |
| `roles` | `JSONB` | NOT NULL | `'["employee"]'::jsonb` | Daftar peran multi-role: `employee`, `supervisor`, `admin` |
| `is_super_admin` | `BOOLEAN` | NOT NULL | `false` | Penanda peran Super Admin platform |
| `must_change_password` | `BOOLEAN` | NOT NULL | `false` | Paksa ganti password saat login berikutnya (reset darurat Admin) |
| `is_active` | `BOOLEAN` | NOT NULL | `true` | Status aktif (*soft-deactivate*) |
| `deactivated_at` | `TIMESTAMPTZ` | NULL | `NULL` | Waktu penonaktifan (UTC) |
| `created_at` | `TIMESTAMPTZ` | NOT NULL | `now()` | UTC |
| `updated_at` | `TIMESTAMPTZ` | NOT NULL | `now()` | UTC |

Constraints & Indexes:
- `UNIQUE (company_id, email)` (`uq_users_company_email`)
- `UNIQUE (company_id, employee_code)` (`uq_users_company_employee_code`)
- Partial Unique Index `uq_users_super_admin_email`: `UNIQUE (email) WHERE company_id IS NULL` (mencegah duplikasi email Super Admin karena `NULL` dianggap berbeda pada unique biasa)
- `CHECK ((is_super_admin = true AND company_id IS NULL) OR (is_super_admin = false AND company_id IS NOT NULL))` (`ck_users_super_admin_company`)
- `INDEX ix_users_company_team (company_id, team_id)`
- `INDEX ix_users_company_active (company_id, is_active)`

#### 5. `team_supervisors`
Tabel relasi *many-to-many* yang memisahkan tim kerja karyawan (`users.team_id`) dari daftar tim yang diawasi sebagai Supervisor (PRD §2.2).

| Kolom | Tipe PostgreSQL | Null | Default | Keterangan |
|---|---|---|---|---|
| `team_id` | `UUID` | NOT NULL | — | Composite PK, FK → `teams.id` (`ON DELETE CASCADE`) |
| `user_id` | `UUID` | NOT NULL | — | Composite PK, FK → `users.id` (`ON DELETE CASCADE`) |
| `created_at` | `TIMESTAMPTZ` | NOT NULL | `now()` | UTC |

Constraints & Indexes:
- `PRIMARY KEY (team_id, user_id)`
- `INDEX ix_team_supervisors_user_id (user_id)`

#### 6. `company_holidays`
Menyimpan kalender hari libur nasional/perusahaan per tenant.

| Kolom | Tipe PostgreSQL | Null | Default | Keterangan |
|---|---|---|---|---|
| `id` | `UUID` | NOT NULL | `gen_random_uuid()` | Primary Key |
| `company_id` | `UUID` | NOT NULL | — | FK → `companies.id` (`ON DELETE CASCADE`) |
| `holiday_date` | `DATE` | NOT NULL | — | Tanggal hari libur |
| `name` | `VARCHAR(255)` | NOT NULL | — | Nama hari libur |
| `created_at` | `TIMESTAMPTZ` | NOT NULL | `now()` | UTC |
| `updated_at` | `TIMESTAMPTZ` | NOT NULL | `now()` | UTC |

Constraints & Indexes:
- `UNIQUE (company_id, holiday_date)` (`uq_company_holidays_company_date`)

---

### 3.2 Modul Autentikasi (`backend/app/modules/auth/models.py`)

#### 7. `user_sessions`
Menyimpan sesi refresh token aktif agar sesi dapat dicabut seketika saat logout, reset darurat, atau penonaktifan karyawan.

| Kolom | Tipe PostgreSQL | Null | Default | Keterangan |
|---|---|---|---|---|
| `id` | `UUID` | NOT NULL | `gen_random_uuid()` | Primary Key |
| `user_id` | `UUID` | NOT NULL | — | FK → `users.id` (`ON DELETE CASCADE`) |
| `refresh_token_hash` | `VARCHAR(255)` | NOT NULL | — | Hash SHA-256 dari refresh token |
| `expires_at` | `TIMESTAMPTZ` | NOT NULL | — | Waktu kedaluwarsa sesi (UTC) |
| `revoked_at` | `TIMESTAMPTZ` | NULL | `NULL` | Waktu pencabutan sesi (UTC) |
| `created_at` | `TIMESTAMPTZ` | NOT NULL | `now()` | UTC |
| `updated_at` | `TIMESTAMPTZ` | NOT NULL | `now()` | UTC |

Constraints & Indexes:
- `UNIQUE (refresh_token_hash)` (`uq_user_sessions_refresh_token_hash`)
- Partial Index `ix_user_sessions_active_user (user_id) WHERE revoked_at IS NULL`

#### 8. `password_reset_tokens`
Menyimpan token sekali pakai untuk lupa password mandiri dan tautan reset yang dipicu Admin.

| Kolom | Tipe PostgreSQL | Null | Default | Keterangan |
|---|---|---|---|---|
| `id` | `UUID` | NOT NULL | `gen_random_uuid()` | Primary Key |
| `user_id` | `UUID` | NOT NULL | — | FK → `users.id` (`ON DELETE CASCADE`) |
| `token_hash` | `VARCHAR(255)` | NOT NULL | — | Hash SHA-256 dari token reset |
| `expires_at` | `TIMESTAMPTZ` | NOT NULL | — | Waktu kedaluwarsa token (UTC) |
| `used_at` | `TIMESTAMPTZ` | NULL | `NULL` | Waktu token dipakai (UTC) |
| `created_at` | `TIMESTAMPTZ` | NOT NULL | `now()` | UTC |
| `updated_at` | `TIMESTAMPTZ` | NOT NULL | `now()` | UTC |

Constraints & Indexes:
- `UNIQUE (token_hash)` (`uq_password_reset_tokens_token_hash`)
- `INDEX ix_password_reset_tokens_user_id (user_id)`

---

### 3.3 Utilitas Lintas Modul (`backend/app/shared/models.py`)

#### 9. `notifications`
Menyimpan notifikasi In-App wajib pendamping (lonceng + badge + daftar tugas).

| Kolom | Tipe PostgreSQL | Null | Default | Keterangan |
|---|---|---|---|---|
| `id` | `UUID` | NOT NULL | `gen_random_uuid()` | Primary Key |
| `company_id` | `UUID` | NULL | `NULL` | FK → `companies.id` (`ON DELETE CASCADE`) |
| `user_id` | `UUID` | NOT NULL | — | FK → `users.id` (`ON DELETE CASCADE`) |
| `type` | `VARCHAR(64)` | NOT NULL | — | Jenis notifikasi (`attendance_flagged`, `correction_submitted`, `shift_swap_requested`, dll.) |
| `title` | `VARCHAR(255)` | NOT NULL | — | Judul ringkas |
| `body` | `TEXT` | NOT NULL | — | Isi pesan |
| `payload` | `JSONB` | NOT NULL | `'{}'::jsonb` | Metadata tautan & referensi entitas |
| `is_read` | `BOOLEAN` | NOT NULL | `false` | Status dibaca |
| `created_at` | `TIMESTAMPTZ` | NOT NULL | `now()` | UTC |
| `updated_at` | `TIMESTAMPTZ` | NOT NULL | `now()` | UTC |

Constraints & Indexes:
- `INDEX ix_notifications_user_read_created (user_id, is_read, created_at DESC)`
- `INDEX ix_notifications_company_user (company_id, user_id)`

#### 10. `push_subscriptions`
Menyimpan langganan Web Push (VAPID) perangkat PWA pengguna.

| Kolom | Tipe PostgreSQL | Null | Default | Keterangan |
|---|---|---|---|---|
| `id` | `UUID` | NOT NULL | `gen_random_uuid()` | Primary Key |
| `user_id` | `UUID` | NOT NULL | — | FK → `users.id` (`ON DELETE CASCADE`) |
| `endpoint` | `TEXT` | NOT NULL | — | URL endpoint push service browser |
| `p256dh` | `VARCHAR(255)` | NOT NULL | — | Public key enkripsi klien |
| `auth` | `VARCHAR(255)` | NOT NULL | — | Auth secret klien |
| `created_at` | `TIMESTAMPTZ` | NOT NULL | `now()` | UTC |
| `updated_at` | `TIMESTAMPTZ` | NOT NULL | `now()` | UTC |

Constraints & Indexes:
- `UNIQUE (endpoint)` (`uq_push_subscriptions_endpoint`)
- `INDEX ix_push_subscriptions_user_id (user_id)`

#### 11. `audit_logs`
Jejak audit permanen (*immutable / append-only*) untuk seluruh peristiwa sensitif (PRD §5.2).

| Kolom | Tipe PostgreSQL | Null | Default | Keterangan |
|---|---|---|---|---|
| `id` | `UUID` | NOT NULL | `gen_random_uuid()` | Primary Key |
| `company_id` | `UUID` | NULL | `NULL` | FK → `companies.id` (`ON DELETE RESTRICT`); `NULL` untuk aksi level platform |
| `actor_id` | `UUID` | NULL | `NULL` | FK → `users.id` (`ON DELETE SET NULL`); `NULL` untuk aksi worker otomatis |
| `action` | `VARCHAR(100)` | NOT NULL | — | Kode aksi (`schedule.updated`, `correction.override_approved`, `period.unlocked`, dll.) |
| `entity_type` | `VARCHAR(64)` | NOT NULL | — | Nama entitas target (`schedule`, `attendance_record`, `period_lock`, `user`, dll.) |
| `entity_id` | `UUID` | NOT NULL | — | ID entitas target |
| `old_values` | `JSONB` | NULL | `NULL` | Nilai sebelum perubahan |
| `new_values` | `JSONB` | NULL | `NULL` | Nilai sesudah perubahan |
| `reason` | `TEXT` | NULL | `NULL` | Alasan wajib (ganti email, override, unlock periode, tolak pengajuan) |
| `created_at` | `TIMESTAMPTZ` | NOT NULL | `now()` | Waktu kejadian (UTC) |

Constraints & Indexes:
- `INDEX ix_audit_logs_company_created (company_id, created_at DESC)`
- `INDEX ix_audit_logs_entity (company_id, entity_type, entity_id)`
- `INDEX ix_audit_logs_actor (actor_id, created_at DESC)`

---

### 3.4 Modul Jadwal Kerja (`backend/app/modules/schedules/models.py`)

#### 12. `schedules`
Menyimpan jadwal shift harian karyawan dengan maksimal 1 shift aktif per tanggal kerja dan dukungan shift lintas tengah malam.

| Kolom | Tipe PostgreSQL | Null | Default | Keterangan |
|---|---|---|---|---|
| `id` | `UUID` | NOT NULL | `gen_random_uuid()` | Primary Key |
| `company_id` | `UUID` | NOT NULL | — | FK → `companies.id` (`ON DELETE RESTRICT`) |
| `user_id` | `UUID` | NOT NULL | — | FK → `users.id` (`ON DELETE RESTRICT`) |
| `team_id` | `UUID` | NOT NULL | — | FK → `teams.id` (`ON DELETE RESTRICT`); *snapshot* tim saat jadwal berlaku |
| `location_id` | `UUID` | NOT NULL | — | FK → `locations.id` (`ON DELETE RESTRICT`); *snapshot* & *source of truth* geofence + timezone |
| `work_date` | `DATE` | NOT NULL | — | Tanggal mulai shift dalam timezone lokasi |
| `start_at` | `TIMESTAMPTZ` | NOT NULL | — | Waktu mulai shift (UTC) |
| `end_at` | `TIMESTAMPTZ` | NOT NULL | — | Waktu selesai shift (UTC); `end_at > start_at` (termasuk lintas tengah malam) |
| `status` | `VARCHAR(32)` | NOT NULL | `'scheduled'` | `scheduled`, `cancelled` |
| `created_at` | `TIMESTAMPTZ` | NOT NULL | `now()` | UTC |
| `updated_at` | `TIMESTAMPTZ` | NOT NULL | `now()` | UTC |

Constraints & Indexes:
- **Partial Unique Index** `uq_schedules_active_user_work_date`: `UNIQUE (company_id, user_id, work_date) WHERE status = 'scheduled'`
- `CHECK (end_at > start_at)` (`ck_schedules_time_order`)
- `CHECK (status IN ('scheduled', 'cancelled'))` (`ck_schedules_status`)
- `INDEX ix_schedules_company_work_date (company_id, work_date)`
- `INDEX ix_schedules_company_team_date (company_id, team_id, work_date)`
- `INDEX ix_schedules_user_window (user_id, start_at, end_at)` (mendukung cek bentrok lintas hari pada tukar shift)

#### 13. `schedule_histories`
Menyimpan riwayat perubahan tiap jadwal secara *append-only* (edit manual, tukar shift, atau pembatalan karena penonaktifan).

| Kolom | Tipe PostgreSQL | Null | Default | Keterangan |
|---|---|---|---|---|
| `id` | `UUID` | NOT NULL | `gen_random_uuid()` | Primary Key |
| `schedule_id` | `UUID` | NOT NULL | — | FK → `schedules.id` (`ON DELETE CASCADE`) |
| `change_source` | `VARCHAR(32)` | NOT NULL | — | `manual_edit`, `shift_swap`, `user_deactivation`, `bulk_import` |
| `old_data` | `JSONB` | NULL | `NULL` | Snapshot sebelum perubahan |
| `new_data` | `JSONB` | NOT NULL | — | Snapshot sesudah perubahan |
| `changed_by` | `UUID` | NULL | `NULL` | FK → `users.id` (`ON DELETE SET NULL`) |
| `reason` | `TEXT` | NULL | `NULL` | Alasan perubahan |
| `created_at` | `TIMESTAMPTZ` | NOT NULL | `now()` | UTC |

Constraints & Indexes:
- `INDEX ix_schedule_histories_schedule_created (schedule_id, created_at DESC)`

---

### 3.5 Modul Absensi & Kunci Periode (`backend/app/modules/attendance/models.py`)

#### 14. `attendance_records`
Menyimpan catatan kehadiran harian, bukti teknis geofence/selfie, status verifikasi, bendera tinjauan SPV, dan *idempotency key*.

| Kolom | Tipe PostgreSQL | Null | Default | Keterangan |
|---|---|---|---|---|
| `id` | `UUID` | NOT NULL | `gen_random_uuid()` | Primary Key |
| `company_id` | `UUID` | NOT NULL | — | FK → `companies.id` (`ON DELETE RESTRICT`) |
| `user_id` | `UUID` | NOT NULL | — | FK → `users.id` (`ON DELETE RESTRICT`) |
| `schedule_id` | `UUID` | NULL | `NULL` | FK → `schedules.id` (`ON DELETE SET NULL`); `NULL` jika absen tanpa jadwal/hari libur |
| `team_id` | `UUID` | NULL | `NULL` | FK → `teams.id` (`ON DELETE SET NULL`); *snapshot* tim saat kejadian |
| `location_id` | `UUID` | NULL | `NULL` | FK → `locations.id` (`ON DELETE SET NULL`); *snapshot* lokasi saat kejadian |
| `work_date` | `DATE` | NOT NULL | — | Tanggal kerja (timezone lokasi) |
| `clock_in_at` | `TIMESTAMPTZ` | NULL | `NULL` | Waktu masuk server (UTC) |
| `clock_out_at` | `TIMESTAMPTZ` | NULL | `NULL` | Waktu pulang server (UTC) |
| `clock_in_meta` | `JSONB` | NULL | `NULL` | Bukti teknis masuk: `lat`, `lng`, `accuracy_meters`, `distance_meters`, `selfie_key`, `gps_error` |
| `clock_out_meta` | `JSONB` | NULL | `NULL` | Bukti teknis pulang (struktur sama) |
| `status` | `VARCHAR(32)` | NOT NULL | — | `present`, `late`, `early_leave`, `late_and_early_leave`, `incomplete`, `absent`, `invalid_rejected` |
| `verification_status` | `VARCHAR(32)` | NOT NULL | — | `location_verified`, `needs_spv_review`, `manually_approved`, `rejected` |
| `review_flags` | `JSONB` | NOT NULL | `'[]'::jsonb` | Daftar anomali: `out_of_radius`, `low_gps_accuracy`, `gps_permission_denied`, `unscheduled`, `holiday_attendance`, `unusual_movement` |
| `late_minutes` | `INTEGER` | NOT NULL | `0` | Menit keterlambatan setelah *grace period* (`>= 0`) |
| `early_leave_minutes` | `INTEGER` | NOT NULL | `0` | Menit pulang cepat sebelum *grace period* (`>= 0`) |
| `reviewed_by` | `UUID` | NULL | `NULL` | FK → `users.id` (`ON DELETE SET NULL`); SPV atau Admin *override* |
| `review_note` | `TEXT` | NULL | `NULL` | Catatan keputusan tinjauan |
| `idempotency_key` | `VARCHAR(128)` | NULL | `NULL` | Kunci anti-duplikasi aksi absen dari PWA (`NULL` untuk record `absent` oleh worker) |
| `created_at` | `TIMESTAMPTZ` | NOT NULL | `now()` | UTC |
| `updated_at` | `TIMESTAMPTZ` | NOT NULL | `now()` | UTC |

Constraints & Indexes:
- `UNIQUE (company_id, idempotency_key)` (`uq_attendance_company_idempotency`)
- **Partial Unique Index** `uq_attendance_active_user_work_date`: `UNIQUE (company_id, user_id, work_date) WHERE status != 'invalid_rejected'`
- `CHECK (clock_out_at IS NULL OR clock_in_at IS NULL OR clock_out_at >= clock_in_at)` (`ck_attendance_clock_order`)
- `CHECK (late_minutes >= 0 AND early_leave_minutes >= 0)` (`ck_attendance_non_negative_minutes`)
- `CHECK (reviewed_by IS NULL OR reviewed_by != user_id)` (`ck_attendance_no_self_review` — proteksi Anti Self-Approval di level DB)
- `CHECK (status IN ('present', 'late', 'early_leave', 'late_and_early_leave', 'incomplete', 'absent', 'invalid_rejected'))`
- `CHECK (verification_status IN ('location_verified', 'needs_spv_review', 'manually_approved', 'rejected'))`
- `INDEX ix_attendance_company_work_date (company_id, work_date)`
- `INDEX ix_attendance_company_team_date (company_id, team_id, work_date)`
- Partial Index `ix_attendance_needs_review (company_id, work_date) WHERE verification_status = 'needs_spv_review'`

#### 15. `period_locks`
Menyimpan rentang periode rekap yang dikunci (*read-only*) beserta riwayat pembukaan kembali (*unlock*) oleh Admin.

| Kolom | Tipe PostgreSQL | Null | Default | Keterangan |
|---|---|---|---|---|
| `id` | `UUID` | NOT NULL | `gen_random_uuid()` | Primary Key |
| `company_id` | `UUID` | NOT NULL | — | FK → `companies.id` (`ON DELETE RESTRICT`) |
| `start_date` | `DATE` | NOT NULL | — | Tanggal awal periode (inklusif) |
| `end_date` | `DATE` | NOT NULL | — | Tanggal akhir periode (inklusif) |
| `is_locked` | `BOOLEAN` | NOT NULL | `true` | Status kunci aktif |
| `locked_by` | `UUID` | NOT NULL | — | FK → `users.id` (`ON DELETE RESTRICT`) |
| `locked_at` | `TIMESTAMPTZ` | NOT NULL | `now()` | Waktu penguncian (UTC) |
| `unlocked_by` | `UUID` | NULL | `NULL` | FK → `users.id` (`ON DELETE SET NULL`) |
| `unlocked_at` | `TIMESTAMPTZ` | NULL | `NULL` | Waktu pembukaan kunci (UTC) |
| `unlock_reason` | `TEXT` | NULL | `NULL` | Alasan wajib pembukaan kembali |
| `created_at` | `TIMESTAMPTZ` | NOT NULL | `now()` | UTC |
| `updated_at` | `TIMESTAMPTZ` | NOT NULL | `now()` | UTC |

Constraints & Indexes:
- `CHECK (end_date >= start_date)` (`ck_period_locks_date_order`)
- `CHECK (is_locked = true OR (unlocked_by IS NOT NULL AND unlocked_at IS NOT NULL AND unlock_reason IS NOT NULL))` (`ck_period_locks_unlock_audit`)
- **PostgreSQL `ExcludeConstraint` (GiST + `btree_gist`)** `excl_period_locks_no_overlap`:
  ```sql
  EXCLUDE USING gist (
      company_id WITH =,
      daterange(start_date, end_date, '[]') WITH &&
  ) WHERE (is_locked = true)
  ```
- `INDEX ix_period_locks_company_locked (company_id, is_locked, start_date, end_date)`

---

### 3.6 Modul Pengajuan & Pencatatan Ketidakhadiran (`backend/app/modules/requests/models.py`)

#### 16. `attendance_corrections`
Menyimpan pengajuan koreksi jam masuk/pulang oleh karyawan (misal lupa absen atau kendala teknis).

| Kolom | Tipe PostgreSQL | Null | Default | Keterangan |
|---|---|---|---|---|
| `id` | `UUID` | NOT NULL | `gen_random_uuid()` | Primary Key |
| `company_id` | `UUID` | NOT NULL | — | FK → `companies.id` (`ON DELETE RESTRICT`) |
| `user_id` | `UUID` | NOT NULL | — | FK → `users.id` (`ON DELETE RESTRICT`) |
| `attendance_record_id` | `UUID` | NULL | `NULL` | FK → `attendance_records.id` (`ON DELETE SET NULL`); `NULL` jika belum ada catatan |
| `work_date` | `DATE` | NOT NULL | — | Tanggal kerja yang dikoreksi |
| `proposed_clock_in_at` | `TIMESTAMPTZ` | NULL | `NULL` | Usulan waktu masuk (UTC) |
| `proposed_clock_out_at` | `TIMESTAMPTZ` | NULL | `NULL` | Usulan waktu pulang (UTC) |
| `reason` | `TEXT` | NOT NULL | — | Alasan pengajuan koreksi |
| `technical_evidence` | `JSONB` | NULL | `NULL` | Bukti teknis opsional dari PWA |
| `status` | `VARCHAR(32)` | NOT NULL | `'pending'` | `pending`, `approved`, `rejected`, `cancelled` |
| `reviewed_by` | `UUID` | NULL | `NULL` | FK → `users.id` (`ON DELETE SET NULL`) |
| `reviewed_at` | `TIMESTAMPTZ` | NULL | `NULL` | Waktu keputusan (UTC) |
| `review_note` | `TEXT` | NULL | `NULL` | Catatan keputusan SPV/Admin |
| `created_at` | `TIMESTAMPTZ` | NOT NULL | `now()` | UTC |
| `updated_at` | `TIMESTAMPTZ` | NOT NULL | `now()` | UTC |

Constraints & Indexes:
- **Partial Unique Index** `uq_corrections_pending_user_work_date`: `UNIQUE (company_id, user_id, work_date) WHERE status = 'pending'` (1 koreksi pending per hari; tetap mengizinkan pengajuan ulang jika ditolak/dibatalkan)
- `CHECK (proposed_clock_in_at IS NOT NULL OR proposed_clock_out_at IS NOT NULL)` (`ck_corrections_has_proposal`)
- `CHECK (proposed_clock_in_at IS NULL OR proposed_clock_out_at IS NULL OR proposed_clock_out_at > proposed_clock_in_at)` (`ck_corrections_time_order`)
- `CHECK (reviewed_by IS NULL OR reviewed_by != user_id)` (`ck_corrections_no_self_review`)
- `CHECK (status IN ('pending', 'approved', 'rejected', 'cancelled'))`
- `INDEX ix_corrections_company_status_date (company_id, status, work_date)`
- `INDEX ix_corrections_user_date (user_id, work_date)`

#### 17. `shift_swaps`
Menyimpan permintaan tukar shift satu paket (jam + lokasi) antara dua rekan dalam tim yang sama pada tanggal kerja yang sama (PRD §4.5).

| Kolom | Tipe PostgreSQL | Null | Default | Keterangan |
|---|---|---|---|---|
| `id` | `UUID` | NOT NULL | `gen_random_uuid()` | Primary Key |
| `company_id` | `UUID` | NOT NULL | — | FK → `companies.id` (`ON DELETE RESTRICT`) |
| `requester_id` | `UUID` | NOT NULL | — | FK → `users.id` (`ON DELETE RESTRICT`); pengaju (Karyawan A) |
| `target_user_id` | `UUID` | NOT NULL | — | FK → `users.id` (`ON DELETE RESTRICT`); rekan pengganti (Karyawan B) |
| `work_date` | `DATE` | NOT NULL | — | Tanggal kerja yang sama bagi keduanya |
| `requester_schedule_id` | `UUID` | NOT NULL | — | FK → `schedules.id` (`ON DELETE RESTRICT`) |
| `target_schedule_id` | `UUID` | NOT NULL | — | FK → `schedules.id` (`ON DELETE RESTRICT`) |
| `reason` | `TEXT` | NOT NULL | — | Alasan tukar shift |
| `status` | `VARCHAR(32)` | NOT NULL | `'pending_peer'` | `pending_peer`, `pending_spv`, `approved`, `rejected_by_peer`, `rejected_by_spv`, `cancelled`, `expired` |
| `peer_responded_at` | `TIMESTAMPTZ` | NULL | `NULL` | Waktu respons rekan pengganti (UTC) |
| `reviewed_by` | `UUID` | NULL | `NULL` | FK → `users.id` (`ON DELETE SET NULL`) |
| `reviewed_at` | `TIMESTAMPTZ` | NULL | `NULL` | Waktu keputusan SPV/Admin (UTC) |
| `review_note` | `TEXT` | NULL | `NULL` | Catatan keputusan |
| `created_at` | `TIMESTAMPTZ` | NOT NULL | `now()` | UTC |
| `updated_at` | `TIMESTAMPTZ` | NOT NULL | `now()` | UTC |

Constraints & Indexes:
- `CHECK (requester_id != target_user_id)` (`ck_shift_swaps_distinct_users`)
- `CHECK (requester_schedule_id != target_schedule_id)` (`ck_shift_swaps_distinct_schedules`)
- `CHECK (reviewed_by IS NULL OR (reviewed_by != requester_id AND reviewed_by != target_user_id))` (`ck_shift_swaps_no_self_review`)
- `CHECK (status IN ('pending_peer', 'pending_spv', 'approved', 'rejected_by_peer', 'rejected_by_spv', 'cancelled', 'expired'))`
- `INDEX ix_shift_swaps_company_status_date (company_id, status, work_date)`
- `INDEX ix_shift_swaps_requester (requester_id, status)`
- `INDEX ix_shift_swaps_target (target_user_id, status)`

#### 18. `leave_records`
Menyimpan pencatatan Izin, Sakit, atau Cuti yang diinput oleh Admin/HR (menimpa status Tidak Hadir / Belum Lengkap di rekap, tanpa menghapus catatan `clock_in_at` jika karyawan sempat hadir — PRD §4.6).

| Kolom | Tipe PostgreSQL | Null | Default | Keterangan |
|---|---|---|---|---|
| `id` | `UUID` | NOT NULL | `gen_random_uuid()` | Primary Key |
| `company_id` | `UUID` | NOT NULL | — | FK → `companies.id` (`ON DELETE RESTRICT`) |
| `user_id` | `UUID` | NOT NULL | — | FK → `users.id` (`ON DELETE RESTRICT`) |
| `work_date` | `DATE` | NOT NULL | — | Tanggal izin/sakit/cuti |
| `leave_type` | `VARCHAR(32)` | NOT NULL | — | `permission` (Izin), `sick` (Sakit), `annual_leave` (Cuti) |
| `note` | `TEXT` | NULL | `NULL` | Keterangan tambahan Admin |
| `recorded_by` | `UUID` | NOT NULL | — | FK → `users.id` (`ON DELETE RESTRICT`); Admin/HR pencatat |
| `created_at` | `TIMESTAMPTZ` | NOT NULL | `now()` | UTC |
| `updated_at` | `TIMESTAMPTZ` | NOT NULL | `now()` | UTC |

Constraints & Indexes:
- `UNIQUE (company_id, user_id, work_date)` (`uq_leave_records_company_user_date`)
- `CHECK (leave_type IN ('permission', 'sick', 'annual_leave'))` (`ck_leave_records_type`)
- `INDEX ix_leave_records_company_date (company_id, work_date)`

---

## 4. Pemetaan Aturan Bisnis PRD ke Mekanisme Database

| Aturan Bisnis (PRD v1.0) | Penegakan di Skema Database |
|---|---|
| Isolasi Multi-Tenant SaaS (§1.2) | Kolom `company_id` pada seluruh tabel operasional + indeks komposit diawali `company_id`. |
| Pemisahan Tim Kerja vs Tim Diawasi SPV (§2.2) | `users.team_id` terpisah dari tabel relasi `team_supervisors (team_id, user_id)`. |
| Anti *Self-Approval* (§2.2) | `CHECK (reviewed_by IS NULL OR reviewed_by != user_id)` pada `attendance_records` & `attendance_corrections`, serta `reviewed_by != requester_id AND reviewed_by != target_user_id` pada `shift_swaps` (dilengkapi validasi layanan API). |
| Maksimal 1 Shift Aktif per Hari & Lintas Tengah Malam (§4.2) | Partial unique index `schedules (company_id, user_id, work_date) WHERE status = 'scheduled'` + `start_at`/`end_at` bertipe `TIMESTAMPTZ` dengan `end_at > start_at`. |
| Idempotency & Penolakan Absen Tanpa Menghapus Riwayat (§4.3–4.4) | `UNIQUE (company_id, idempotency_key)` + partial unique index `attendance_records (company_id, user_id, work_date) WHERE status != 'invalid_rejected'`. |
| *Snapshot* Tim & Lokasi (§4.6) | Kolom `team_id` dan `location_id` tersimpan langsung pada `schedules` dan `attendance_records`. |
| Kunci Periode Anti-Tumpang-Tindih & Alasan Unlock (§4.7) | `ExcludeConstraint` GiST pada `(company_id, daterange(start_date, end_date, '[]')) WHERE is_locked = true` + `CHECK` kelengkapan `unlock_reason`. |
| *Audit Trail* Permanen (§5.2) | Tabel `audit_logs` *append-only* dengan `old_values`/`new_values` (`JSONB`) dan `reason`. |
