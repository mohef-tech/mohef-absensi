import { LogOut } from 'lucide-react'
import { EmptyState } from '../components/ui/StateBlocks'
import { StatusBadge } from '../components/ui/StatusBadge'
import { ThemeSelector } from '../components/ui/ThemeSelector'
import { useAuth } from '../features/auth/authContext'
import type { NavRouteId } from './navigation'

const ROUTE_STAGE_HINTS: Record<Exclude<NavRouteId, 'profile'>, { title: string; stage: string }> = {
  attendance: {
    title: 'Modul Absensi Harian & Verifikasi Lokasi',
    stage: 'Kartu jam server, geofence radius, dan kamera selfie disiapkan pada Tahap 4.3.',
  },
  schedules: {
    title: 'Jadwal Kerja & Riwayat Kehadiran',
    stage: 'Kalender jadwal kerja dan riwayat kehadiran pribadi disiapkan pada Tahap 4.3.',
  },
  requests: {
    title: 'Pengajuan Koreksi & Tukar Shift',
    stage: 'Alur pengajuan koreksi absensi dan tukar shift disiapkan pada Tahap 4.4.',
  },
  approvals: {
    title: 'Tinjauan Anomali & Persetujuan Tim',
    stage: 'Panel split-view bukti teknis, selfie, dan keputusan SPV/Override disiapkan pada Tahap 4.4.',
  },
  'team-schedules': {
    title: 'Pengelolaan Jadwal Tim',
    stage: 'Penjadwalan shift harian, lintas tengah malam, dan filter tim SPV disiapkan pada Tahap 4.4.',
  },
  recaps: {
    title: 'Rekap Kehadiran, Lock Periode & Ekspor',
    stage: 'Tabel rekap payroll, validasi blocker kunci periode, dan ekspor .xlsx/.csv disiapkan pada Tahap 4.5.',
  },
  leaves: {
    title: 'Pencatatan Izin, Sakit & Cuti',
    stage: 'Formulir pencatatan ketidakhadiran oleh Admin/HR disiapkan pada Tahap 4.5.',
  },
  employees: {
    title: 'Manajemen Karyawan & Tim',
    stage: 'CRUD profil karyawan, peran ganda, dan soft-deactivate disiapkan pada Tahap 4.5.',
  },
  locations: {
    title: 'Lokasi Kerja & Kalender Hari Libur',
    stage: 'Pengaturan geofence radius, timezone lokasi, dan hari libur disiapkan pada Tahap 4.5.',
  },
  settings: {
    title: 'Pengaturan Perusahaan & Audit Log',
    stage: 'Konfigurasi grace period, jendela absen, dan log audit permanen disiapkan pada Tahap 4.5.',
  },
  tenants: {
    title: 'Manajemen Perusahaan (Super Admin)',
    stage: 'Onboarding tenant dan kontrol status aktif perusahaan disiapkan pada Tahap 4.6.',
  },
}

export function WorkspaceStageView({ route }: { route: NavRouteId }) {
  const { profile, logout } = useAuth()

  if (route === 'profile') {
    const user = profile?.user
    return (
      <div className="space-y-5 max-w-3xl">
        <section className="bg-surface border border-border-default rounded-xl p-5 space-y-4">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <h2 className="text-base font-semibold text-ink">{user?.full_name ?? '-'}</h2>
              <p className="text-sm text-ink-secondary">{user?.email ?? '-'}</p>
            </div>
            <div className="flex flex-wrap gap-1.5">
              {user?.is_super_admin && <StatusBadge tone="info" label="Super Admin" />}
              {user?.roles.map((role) => (
                <StatusBadge key={role} tone="neutral" label={role} />
              ))}
            </div>
          </div>

          <dl className="grid grid-cols-1 sm:grid-cols-2 gap-3 pt-3 border-t border-border-subtle text-sm">
            <div>
              <dt className="text-xs text-ink-muted">Perusahaan</dt>
              <dd className="font-medium text-ink mt-0.5">
                {profile?.company?.name ?? 'Platform (Super Admin)'}
              </dd>
            </div>
            <div>
              <dt className="text-xs text-ink-muted">Kode Karyawan</dt>
              <dd className="font-mono text-ink mt-0.5">{user?.employee_code ?? '-'}</dd>
            </div>
            <div>
              <dt className="text-xs text-ink-muted">Tim Kerja</dt>
              <dd className="font-medium text-ink mt-0.5">{profile?.team?.name ?? '-'}</dd>
            </div>
            <div>
              <dt className="text-xs text-ink-muted">Tim Diawasi (SPV)</dt>
              <dd className="font-medium text-ink mt-0.5">
                {profile && profile.supervised_teams.length > 0
                  ? profile.supervised_teams.map((t) => t.name).join(', ')
                  : '-'}
              </dd>
            </div>
          </dl>
        </section>

        <section className="bg-surface border border-border-default rounded-xl p-5">
          <ThemeSelector />
        </section>

        <section className="bg-surface border border-border-default rounded-xl p-5 flex items-center justify-between gap-4">
          <div>
            <h2 className="text-sm font-medium text-ink">Sesi Akun</h2>
            <p className="text-xs text-ink-secondary mt-0.5">
              Akhiri sesi masuk Anda pada perangkat ini.
            </p>
          </div>
          <button
            type="button"
            onClick={() => void logout()}
            className="min-h-11 px-4 py-2 rounded-lg border border-status-danger-border bg-status-danger-bg text-status-danger-ink text-sm font-medium flex items-center gap-2 hover:opacity-90 ui-transition"
          >
            <LogOut className="w-4 h-4" aria-hidden="true" />
            <span>Keluar</span>
          </button>
        </section>
      </div>
    )
  }

  const hint = ROUTE_STAGE_HINTS[route]
  return <EmptyState title={hint.title} description={hint.stage} />
}
