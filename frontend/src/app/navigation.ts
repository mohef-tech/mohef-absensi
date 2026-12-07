import {
  Building2,
  CalendarClock,
  CalendarRange,
  ClipboardCheck,
  Clock3,
  FileCheck2,
  FileSpreadsheet,
  LayoutGrid,
  MapPin,
  Settings,
  UserCheck,
  UserCircle2,
  Users,
  type LucideIcon,
} from 'lucide-react'
import type { RoleCapabilities } from '../features/auth/types'

export type NavRouteId =
  | 'attendance'
  | 'schedules'
  | 'requests'
  | 'approvals'
  | 'team-schedules'
  | 'recaps'
  | 'leaves'
  | 'employees'
  | 'locations'
  | 'settings'
  | 'tenants'
  | 'profile'

export interface NavItem {
  id: NavRouteId
  label: string
  shortLabel: string
  group: 'Pribadi' | 'Tim' | 'Perusahaan' | 'Platform' | 'Akun'
  Icon: LucideIcon
}

export interface MobileTab {
  key: string
  label: string
  Icon: LucideIcon
  routeId?: NavRouteId
  matchRoutes: NavRouteId[]
  opensManageSheet?: boolean
}

export function getAuthorizedNavItems(caps: RoleCapabilities): NavItem[] {
  const items: NavItem[] = []

  const showPersonal = caps.isEmployee || (!caps.isSuperAdmin && !caps.isAdmin && !caps.isSupervisor)

  if (showPersonal) {
    items.push(
      {
        id: 'attendance',
        label: 'Absen Hari Ini',
        shortLabel: 'Absen',
        group: 'Pribadi',
        Icon: Clock3,
      },
      {
        id: 'schedules',
        label: 'Jadwal & Riwayat',
        shortLabel: 'Jadwal',
        group: 'Pribadi',
        Icon: CalendarClock,
      },
      {
        id: 'requests',
        label: 'Pengajuan Saya',
        shortLabel: 'Pengajuan',
        group: 'Pribadi',
        Icon: FileCheck2,
      },
    )
  }

  if (caps.isSupervisor) {
    items.push(
      {
        id: 'approvals',
        label: 'Tinjauan & Persetujuan',
        shortLabel: 'Persetujuan',
        group: 'Tim',
        Icon: ClipboardCheck,
      },
      {
        id: 'team-schedules',
        label: 'Jadwal Tim',
        shortLabel: 'Jadwal Tim',
        group: 'Tim',
        Icon: CalendarRange,
      },
    )
  }

  if (caps.isAdmin) {
    if (!caps.isSupervisor) {
      items.push({
        id: 'approvals',
        label: 'Persetujuan & Override',
        shortLabel: 'Persetujuan',
        group: 'Perusahaan',
        Icon: ClipboardCheck,
      })
    }
    items.push(
      {
        id: 'recaps',
        label: 'Rekap & Lock Periode',
        shortLabel: 'Rekap',
        group: 'Perusahaan',
        Icon: FileSpreadsheet,
      },
      {
        id: 'leaves',
        label: 'Izin, Sakit & Cuti',
        shortLabel: 'Izin/Cuti',
        group: 'Perusahaan',
        Icon: UserCheck,
      },
      {
        id: 'employees',
        label: 'Karyawan & Tim',
        shortLabel: 'Karyawan',
        group: 'Perusahaan',
        Icon: Users,
      },
      {
        id: 'locations',
        label: 'Lokasi & Hari Libur',
        shortLabel: 'Lokasi',
        group: 'Perusahaan',
        Icon: MapPin,
      },
      {
        id: 'settings',
        label: 'Pengaturan & Audit Log',
        shortLabel: 'Pengaturan',
        group: 'Perusahaan',
        Icon: Settings,
      },
    )
  }

  if (caps.isSuperAdmin) {
    items.push({
      id: 'tenants',
      label: 'Manajemen Perusahaan',
      shortLabel: 'Perusahaan',
      group: 'Platform',
      Icon: Building2,
    })
  }

  items.push({
    id: 'profile',
    label: 'Profil & Pengaturan',
    shortLabel: 'Profil',
    group: 'Akun',
    Icon: UserCircle2,
  })

  return items
}

export function getDefaultRoute(caps: RoleCapabilities): NavRouteId {
  if (caps.isSuperAdmin && !caps.isEmployee && !caps.isAdmin && !caps.isSupervisor) {
    return 'tenants'
  }
  if (caps.isEmployee) {
    return 'attendance'
  }
  if (caps.isSupervisor) {
    return 'approvals'
  }
  if (caps.isAdmin) {
    return 'recaps'
  }
  return 'attendance'
}

export function getMobileBottomTabs(caps: RoleCapabilities): MobileTab[] {
  if (caps.isSuperAdmin && !caps.isEmployee && !caps.isAdmin && !caps.isSupervisor) {
    return [
      {
        key: 'tenants',
        label: 'Perusahaan',
        Icon: Building2,
        routeId: 'tenants',
        matchRoutes: ['tenants'],
      },
      {
        key: 'profile',
        label: 'Profil',
        Icon: UserCircle2,
        routeId: 'profile',
        matchRoutes: ['profile'],
      },
    ]
  }

  if (caps.isAdmin) {
    const tabs: MobileTab[] = []
    if (caps.isEmployee) {
      tabs.push({
        key: 'attendance',
        label: 'Absen',
        Icon: Clock3,
        routeId: 'attendance',
        matchRoutes: ['attendance'],
      })
    }
    tabs.push(
      {
        key: 'approvals',
        label: 'Persetujuan',
        Icon: ClipboardCheck,
        routeId: 'approvals',
        matchRoutes: ['approvals', 'requests'],
      },
      {
        key: 'recaps',
        label: 'Rekap',
        Icon: FileSpreadsheet,
        routeId: 'recaps',
        matchRoutes: ['recaps'],
      },
      {
        key: 'manage',
        label: 'Kelola',
        Icon: LayoutGrid,
        opensManageSheet: true,
        matchRoutes: ['schedules', 'team-schedules', 'leaves', 'employees', 'locations', 'settings', 'profile'],
      },
    )
    if (!caps.isEmployee) {
      // Admin non-karyawan: 4 tab tetap rapi dengan Profil langsung atau di Kelola
      tabs.splice(2, 0, {
        key: 'employees',
        label: 'Karyawan',
        Icon: Users,
        routeId: 'employees',
        matchRoutes: ['employees'],
      })
      const manageTab = tabs[3]
      if (manageTab) {
        manageTab.matchRoutes = ['leaves', 'locations', 'settings', 'team-schedules', 'profile']
      }
    }
    return tabs
  }

  if (caps.isSupervisor) {
    if (caps.isEmployee) {
      return [
        {
          key: 'attendance',
          label: 'Absen',
          Icon: Clock3,
          routeId: 'attendance',
          matchRoutes: ['attendance'],
        },
        {
          key: 'schedules',
          label: 'Jadwal',
          Icon: CalendarClock,
          routeId: 'schedules',
          matchRoutes: ['schedules', 'team-schedules'],
        },
        {
          key: 'approvals',
          label: 'Persetujuan',
          Icon: ClipboardCheck,
          routeId: 'approvals',
          matchRoutes: ['approvals', 'requests'],
        },
        {
          key: 'profile',
          label: 'Profil',
          Icon: UserCircle2,
          routeId: 'profile',
          matchRoutes: ['profile'],
        },
      ]
    }
    return [
      {
        key: 'approvals',
        label: 'Persetujuan',
        Icon: ClipboardCheck,
        routeId: 'approvals',
        matchRoutes: ['approvals'],
      },
      {
        key: 'team-schedules',
        label: 'Jadwal Tim',
        Icon: CalendarRange,
        routeId: 'team-schedules',
        matchRoutes: ['team-schedules'],
      },
      {
        key: 'profile',
        label: 'Profil',
        Icon: UserCircle2,
        routeId: 'profile',
        matchRoutes: ['profile'],
      },
    ]
  }

  return [
    {
      key: 'attendance',
      label: 'Absen',
      Icon: Clock3,
      routeId: 'attendance',
      matchRoutes: ['attendance'],
    },
    {
      key: 'schedules',
      label: 'Jadwal',
      Icon: CalendarClock,
      routeId: 'schedules',
      matchRoutes: ['schedules'],
    },
    {
      key: 'requests',
      label: 'Pengajuan',
      Icon: FileCheck2,
      routeId: 'requests',
      matchRoutes: ['requests'],
    },
    {
      key: 'profile',
      label: 'Profil',
      Icon: UserCircle2,
      routeId: 'profile',
      matchRoutes: ['profile'],
    },
  ]
}
