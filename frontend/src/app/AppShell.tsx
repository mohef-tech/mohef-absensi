import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { Bell, ChevronRight, LogOut, Menu, Smartphone, X } from 'lucide-react'
import { BrandMark } from '../components/ui/BrandMark'
import { BRAND_CONFIG } from '../config/brand'
import { useAuth } from '../features/auth/authContext'
import { readStorage, writeStorage } from '../lib/storage'
import {
  getAuthorizedNavItems,
  getMobileBottomTabs,
  type NavItem,
  type NavRouteId,
} from './navigation'

const IOS_INSTALL_DISMISSED_KEY = 'mohef.ios-install-dismissed'

function isIosNonStandalone(): boolean {
  if (typeof window === 'undefined' || typeof navigator === 'undefined') return false
  const ua = navigator.userAgent
  const isIos = /iPad|iPhone|iPod/.test(ua)
  const nav = navigator as Navigator & { standalone?: boolean }
  const isStandalone =
    window.matchMedia('(display-mode: standalone)').matches || nav.standalone === true
  return isIos && !isStandalone
}

interface AppShellProps {
  activeRoute: NavRouteId
  onSelectRoute: (route: NavRouteId) => void
  unreadNotifications?: number
  pendingApprovalsCount?: number
  children: ReactNode
}

export function AppShell({
  activeRoute,
  onSelectRoute,
  unreadNotifications = 0,
  pendingApprovalsCount = 0,
  children,
}: AppShellProps) {
  const { profile, capabilities, logout } = useAuth()
  const tabletDrawerRef = useRef<HTMLDialogElement>(null)
  const manageSheetRef = useRef<HTMLDialogElement>(null)
  const [drawerOpen, setDrawerOpen] = useState(false)
  const [manageSheetOpen, setManageSheetOpen] = useState(false)
  const [showIosBanner, setShowIosBanner] = useState(
    () => isIosNonStandalone() && readStorage(IOS_INSTALL_DISMISSED_KEY) !== '1',
  )

  const navItems = useMemo(() => getAuthorizedNavItems(capabilities), [capabilities])
  const mobileTabs = useMemo(() => getMobileBottomTabs(capabilities), [capabilities])

  const activeItem = navItems.find((item) => item.id === activeRoute) ?? navItems[0]
  const companyName = profile?.company?.name ?? BRAND_CONFIG.appName

  const groupedNav = useMemo(() => {
    const groups: Array<{ group: NavItem['group']; items: NavItem[] }> = []
    for (const item of navItems) {
      const existing = groups.find((g) => g.group === item.group)
      if (existing) {
        existing.items.push(item)
      } else {
        groups.push({ group: item.group, items: [item] })
      }
    }
    return groups
  }, [navItems])

  const manageSheetItems = useMemo(
    () =>
      navItems.filter((item) =>
        ['schedules', 'team-schedules', 'leaves', 'employees', 'locations', 'settings', 'profile'].includes(
          item.id,
        ),
      ),
    [navItems],
  )

  useEffect(() => {
    const dialog = tabletDrawerRef.current
    if (!dialog) return
    if (drawerOpen && !dialog.open) {
      dialog.showModal()
    } else if (!drawerOpen && dialog.open) {
      dialog.close()
    }
  }, [drawerOpen])

  useEffect(() => {
    const dialog = manageSheetRef.current
    if (!dialog) return
    if (manageSheetOpen && !dialog.open) {
      dialog.showModal()
    } else if (!manageSheetOpen && dialog.open) {
      dialog.close()
    }
  }, [manageSheetOpen])

  function dismissIosBanner() {
    setShowIosBanner(false)
    writeStorage(IOS_INSTALL_DISMISSED_KEY, '1')
  }

  function handleNavigate(routeId: NavRouteId) {
    onSelectRoute(routeId)
    setDrawerOpen(false)
    setManageSheetOpen(false)
  }

  const showMobileScheduleSegment =
    capabilities.isSupervisor &&
    capabilities.isEmployee &&
    (activeRoute === 'schedules' || activeRoute === 'team-schedules')

  const showMobileApprovalSegment =
    (capabilities.isSupervisor || capabilities.isAdmin) &&
    capabilities.isEmployee &&
    (activeRoute === 'approvals' || activeRoute === 'requests')

  return (
    <div className="min-h-dvh bg-page text-ink flex flex-col md:flex-row">
      {/* Desktop Persistent Sidebar (>= 1024px) */}
      <aside
        aria-label="Navigasi utama"
        className="hidden lg:flex lg:w-60 lg:shrink-0 lg:flex-col bg-anchor text-on-anchor border-r border-border-default/20 sticky top-0 h-dvh"
      >
        <div className="px-4 py-4 border-b border-white/10 flex items-center gap-3">
          <BrandMark size={32} />
          <div className="min-w-0">
            <p className="text-sm font-semibold truncate">{companyName}</p>
            <p className="text-xs text-on-anchor-muted truncate">{profile?.user.full_name}</p>
          </div>
        </div>

        <nav className="flex-1 overflow-y-auto px-3 py-4 space-y-5">
          {groupedNav.map(({ group, items }) => (
            <div key={group}>
              <p className="px-2.5 mb-1.5 text-xs font-medium text-on-anchor-muted">{group}</p>
              <ul className="space-y-1">
                {items.map(({ id, label, Icon }) => {
                  const isActive = activeRoute === id
                  return (
                    <li key={id}>
                      <button
                        type="button"
                        onClick={() => handleNavigate(id)}
                        aria-current={isActive ? 'page' : undefined}
                        className={`w-full min-h-11 px-2.5 py-2 rounded-lg text-sm font-medium flex items-center justify-between gap-2 text-left ui-transition ${
                          isActive
                            ? 'bg-white/10 text-on-anchor border border-accent-amber/50'
                            : 'text-on-anchor-muted hover:text-on-anchor hover:bg-white/5 border border-transparent'
                        }`}
                      >
                        <span className="flex items-center gap-2.5 min-w-0">
                          <Icon
                            className={`w-4 h-4 shrink-0 ${
                              isActive ? 'text-accent-amber' : 'text-current'
                            }`}
                            aria-hidden="true"
                          />
                          <span className="truncate">{label}</span>
                        </span>
                        {id === 'approvals' && pendingApprovalsCount > 0 && (
                          <span className="font-mono text-xs bg-accent-amber-cta text-accent-amber-cta-ink rounded-[6px] px-1.5 py-0.5">
                            {pendingApprovalsCount}
                          </span>
                        )}
                      </button>
                    </li>
                  )
                })}
              </ul>
            </div>
          ))}
        </nav>

        <div className="p-3 border-t border-white/10">
          <button
            type="button"
            onClick={() => void logout()}
            className="w-full min-h-11 px-3 py-2 rounded-lg text-sm font-medium text-on-anchor-muted hover:text-on-anchor hover:bg-white/5 flex items-center gap-2.5 ui-transition"
          >
            <LogOut className="w-4 h-4 shrink-0" aria-hidden="true" />
            <span>Keluar</span>
          </button>
        </div>
      </aside>

      {/* Tablet Collapsible Navigation Rail (768px - 1023px) */}
      <aside
        aria-label="Rel navigasi tablet"
        className="hidden md:flex lg:hidden w-[72px] shrink-0 flex-col items-center bg-anchor text-on-anchor py-3 gap-2 sticky top-0 h-dvh"
      >
        <button
          type="button"
          onClick={() => setDrawerOpen(true)}
          aria-label="Buka menu navigasi"
          aria-expanded={drawerOpen}
          className="w-11 h-11 rounded-lg flex items-center justify-center text-on-anchor hover:bg-white/10 ui-transition"
        >
          <Menu className="w-5 h-5" aria-hidden="true" />
        </button>

        <div className="my-1">
          <BrandMark size={30} />
        </div>

        <nav className="flex-1 w-full px-2 overflow-y-auto flex flex-col items-center gap-1.5 pt-2">
          {navItems.map(({ id, label, Icon }) => {
            const isActive = activeRoute === id
            return (
              <button
                key={id}
                type="button"
                onClick={() => handleNavigate(id)}
                title={label}
                aria-label={label}
                aria-current={isActive ? 'page' : undefined}
                className={`relative w-11 h-11 rounded-lg flex items-center justify-center ui-transition ${
                  isActive
                    ? 'bg-white/10 text-accent-amber border border-accent-amber/50'
                    : 'text-on-anchor-muted hover:text-on-anchor hover:bg-white/5 border border-transparent'
                }`}
              >
                <Icon className="w-5 h-5" aria-hidden="true" />
                {id === 'approvals' && pendingApprovalsCount > 0 && (
                  <span className="absolute top-1 right-1 w-2 h-2 rounded-full bg-accent-amber" />
                )}
              </button>
            )
          })}
        </nav>

        <button
          type="button"
          onClick={() => void logout()}
          title="Keluar"
          aria-label="Keluar"
          className="w-11 h-11 rounded-lg flex items-center justify-center text-on-anchor-muted hover:text-on-anchor hover:bg-white/10 ui-transition"
        >
          <LogOut className="w-4 h-4" aria-hidden="true" />
        </button>
      </aside>

      {/* Main Column */}
      <div className="flex-1 min-w-0 flex flex-col">
        {/* Compact Sticky Top Bar (Mobile & Tablet/Desktop Utility) */}
        <header className="sticky top-0 z-20 h-14 bg-anchor text-on-anchor md:bg-surface md:text-ink border-b border-white/10 md:border-border-default px-4 lg:px-6 flex items-center justify-between gap-3 pt-[env(safe-area-inset-top)]">
          <div className="flex items-center gap-2.5 min-w-0">
            <div className="md:hidden">
              <BrandMark size={28} />
            </div>
            <div className="min-w-0">
              <h1 className="text-base font-semibold truncate">{activeItem?.label ?? companyName}</h1>
            </div>
          </div>

          <div className="flex items-center gap-2 shrink-0">
            <span className="hidden sm:inline-block text-xs text-on-anchor-muted md:text-ink-secondary font-mono">
              {companyName}
            </span>
            <button
              type="button"
              aria-label={
                unreadNotifications > 0
                  ? `Notifikasi (${unreadNotifications} belum dibaca)`
                  : 'Notifikasi'
              }
              onClick={() => handleNavigate('profile')}
              className="relative w-11 h-11 rounded-lg flex items-center justify-center text-on-anchor md:text-ink hover:bg-white/10 md:hover:bg-raised ui-transition"
            >
              <Bell className="w-5 h-5" aria-hidden="true" />
              {unreadNotifications > 0 && (
                <span className="absolute top-1.5 right-1.5 min-w-4 h-4 px-1 rounded-full bg-accent-amber-cta text-accent-amber-cta-ink font-mono text-[10px] leading-4 text-center">
                  {unreadNotifications > 99 ? '99+' : unreadNotifications}
                </span>
              )}
            </button>
          </div>
        </header>

        {/* Safari iOS Add-to-Home-Screen PWA Banner */}
        {showIosBanner && (
          <div className="bg-status-warn-bg border-b border-status-warn-border px-4 py-2.5 text-status-warn-ink flex items-center justify-between gap-3 text-xs">
            <div className="flex items-center gap-2 min-w-0">
              <Smartphone className="w-4 h-4 shrink-0" aria-hidden="true" />
              <span>
                Untuk menerima notifikasi di Safari iOS, ketuk tombol Bagikan lalu pilih{' '}
                <strong>Tambahkan ke Layar Utama</strong>.
              </span>
            </div>
            <button
              type="button"
              onClick={dismissIosBanner}
              aria-label="Tutup panduan pasang PWA"
              className="w-8 h-8 rounded-md flex items-center justify-center hover:bg-black/5 shrink-0"
            >
              <X className="w-4 h-4" aria-hidden="true" />
            </button>
          </div>
        )}

        {/* Mobile Segmented Control for Multi-Role */}
        {(showMobileScheduleSegment || showMobileApprovalSegment) && (
          <div className="md:hidden bg-surface border-b border-border-default px-4 py-2.5">
            {showMobileScheduleSegment && (
              <div
                role="tablist"
                aria-label="Ruang lingkup jadwal"
                className="grid grid-cols-2 gap-1 bg-raised p-1 rounded-lg border border-border-subtle"
              >
                <button
                  type="button"
                  role="tab"
                  aria-selected={activeRoute === 'schedules'}
                  onClick={() => handleNavigate('schedules')}
                  className={`min-h-10 rounded-md text-xs font-medium ui-transition ${
                    activeRoute === 'schedules'
                      ? 'bg-surface text-ink border border-border-default'
                      : 'text-ink-secondary'
                  }`}
                >
                  Jadwal Saya
                </button>
                <button
                  type="button"
                  role="tab"
                  aria-selected={activeRoute === 'team-schedules'}
                  onClick={() => handleNavigate('team-schedules')}
                  className={`min-h-10 rounded-md text-xs font-medium ui-transition ${
                    activeRoute === 'team-schedules'
                      ? 'bg-surface text-ink border border-border-default'
                      : 'text-ink-secondary'
                  }`}
                >
                  Jadwal Tim
                </button>
              </div>
            )}

            {showMobileApprovalSegment && (
              <div
                role="tablist"
                aria-label="Ruang lingkup persetujuan"
                className="grid grid-cols-2 gap-1 bg-raised p-1 rounded-lg border border-border-subtle"
              >
                <button
                  type="button"
                  role="tab"
                  aria-selected={activeRoute === 'approvals'}
                  onClick={() => handleNavigate('approvals')}
                  className={`min-h-10 rounded-md text-xs font-medium ui-transition ${
                    activeRoute === 'approvals'
                      ? 'bg-surface text-ink border border-border-default'
                      : 'text-ink-secondary'
                  }`}
                >
                  {capabilities.isAdmin && !capabilities.isSupervisor
                    ? 'Persetujuan'
                    : 'Tugas SPV'}
                </button>
                <button
                  type="button"
                  role="tab"
                  aria-selected={activeRoute === 'requests'}
                  onClick={() => handleNavigate('requests')}
                  className={`min-h-10 rounded-md text-xs font-medium ui-transition ${
                    activeRoute === 'requests'
                      ? 'bg-surface text-ink border border-border-default'
                      : 'text-ink-secondary'
                  }`}
                >
                  Pengajuan Saya
                </button>
              </div>
            )}
          </div>
        )}

        {/* Workspace Content */}
        <main className="flex-1 w-full max-w-[1280px] mx-auto px-4 py-5 lg:px-6 lg:py-6 pb-24 md:pb-8">
          {children}
        </main>
      </div>

      {/* Mobile Bottom Navigation Bar (< 768px) */}
      <nav
        aria-label="Navigasi bawah"
        className="md:hidden fixed bottom-0 inset-x-0 z-30 bg-surface border-t border-border-default pb-[env(safe-area-inset-bottom)]"
      >
        <ul
          className="grid"
          style={{ gridTemplateColumns: `repeat(${mobileTabs.length}, minmax(0, 1fr))` }}
        >
          {mobileTabs.map((tab) => {
            const isActive = tab.matchRoutes.includes(activeRoute)
            const Icon = tab.Icon
            return (
              <li key={tab.key}>
                <button
                  type="button"
                  onClick={() => {
                    if (tab.opensManageSheet) {
                      setManageSheetOpen(true)
                    } else if (tab.routeId) {
                      handleNavigate(tab.routeId)
                    }
                  }}
                  aria-current={isActive ? 'page' : undefined}
                  className={`w-full min-h-[56px] py-1.5 px-1 flex flex-col items-center justify-center gap-1 ui-transition ${
                    isActive ? 'text-accent-amber-ink' : 'text-ink-secondary hover:text-ink'
                  }`}
                >
                  <span className="relative">
                    <Icon className="w-5 h-5" aria-hidden="true" />
                    {tab.key === 'approvals' && pendingApprovalsCount > 0 && (
                      <span className="absolute -top-1 -right-2 min-w-4 h-4 px-1 rounded-full bg-accent-amber-cta text-accent-amber-cta-ink font-mono text-[10px] leading-4 text-center">
                        {pendingApprovalsCount}
                      </span>
                    )}
                  </span>
                  <span className="text-[11px] font-medium leading-none">{tab.label}</span>
                </button>
              </li>
            )
          })}
        </ul>
      </nav>

      {/* Tablet Expanded Navigation Drawer (<dialog>) */}
      <dialog
        ref={tabletDrawerRef}
        aria-label="Menu navigasi lengkap"
        className="app-modal-dialog"
        onCancel={(e) => {
          e.preventDefault()
          setDrawerOpen(false)
        }}
        onClick={(e) => {
          if (e.target === tabletDrawerRef.current) {
            setDrawerOpen(false)
          }
        }}
      >
        <div className="w-72 h-full bg-anchor text-on-anchor flex flex-col border-r border-white/10">
          <div className="px-4 py-4 border-b border-white/10 flex items-center justify-between gap-2">
            <div className="flex items-center gap-2.5 min-w-0">
              <BrandMark size={30} />
              <div className="min-w-0">
                <p className="text-sm font-semibold truncate">{companyName}</p>
                <p className="text-xs text-on-anchor-muted truncate">{profile?.user.full_name}</p>
              </div>
            </div>
            <button
              type="button"
              onClick={() => setDrawerOpen(false)}
              aria-label="Tutup menu navigasi"
              className="w-11 h-11 rounded-lg flex items-center justify-center text-on-anchor-muted hover:text-on-anchor hover:bg-white/10"
            >
              <X className="w-5 h-5" aria-hidden="true" />
            </button>
          </div>

          <nav className="flex-1 overflow-y-auto p-3 space-y-5">
            {groupedNav.map(({ group, items }) => (
              <div key={group}>
                <p className="px-2.5 mb-1.5 text-xs font-medium text-on-anchor-muted">{group}</p>
                <ul className="space-y-1">
                  {items.map(({ id, label, Icon }) => {
                    const isActive = activeRoute === id
                    return (
                      <li key={id}>
                        <button
                          type="button"
                          onClick={() => handleNavigate(id)}
                          aria-current={isActive ? 'page' : undefined}
                          className={`w-full min-h-11 px-3 py-2 rounded-lg text-sm font-medium flex items-center gap-2.5 text-left ui-transition ${
                            isActive
                              ? 'bg-white/10 text-on-anchor border border-accent-amber/50'
                              : 'text-on-anchor-muted hover:text-on-anchor hover:bg-white/5 border border-transparent'
                          }`}
                        >
                          <Icon
                            className={`w-4 h-4 shrink-0 ${
                              isActive ? 'text-accent-amber' : 'text-current'
                            }`}
                            aria-hidden="true"
                          />
                          <span className="truncate">{label}</span>
                        </button>
                      </li>
                    )
                  })}
                </ul>
              </div>
            ))}
          </nav>
        </div>
      </dialog>

      {/* Mobile Admin Manage Bottom Sheet (<dialog>) */}
      <dialog
        ref={manageSheetRef}
        aria-label="Menu pengelolaan perusahaan"
        className="app-modal-dialog"
        onCancel={(e) => {
          e.preventDefault()
          setManageSheetOpen(false)
        }}
        onClick={(e) => {
          if (e.target === manageSheetRef.current) {
            setManageSheetOpen(false)
          }
        }}
      >
        <div className="h-full flex flex-col justify-end pointer-events-none">
          <div className="pointer-events-auto bg-surface text-ink border-t border-border-default rounded-t-2xl p-4 pb-[calc(1rem+env(safe-area-inset-bottom))] max-h-[80dvh] overflow-y-auto">
            <div className="flex items-center justify-between gap-2 pb-3 mb-3 border-b border-border-subtle">
              <h2 className="text-base font-semibold">Menu Kelola & Akun</h2>
              <button
                type="button"
                onClick={() => setManageSheetOpen(false)}
                aria-label="Tutup menu kelola"
                className="w-11 h-11 rounded-lg flex items-center justify-center text-ink-secondary hover:bg-raised"
              >
                <X className="w-5 h-5" aria-hidden="true" />
              </button>
            </div>
            <ul className="space-y-1.5">
              {manageSheetItems.map(({ id, label, Icon }) => {
                const isActive = activeRoute === id
                return (
                  <li key={id}>
                    <button
                      type="button"
                      onClick={() => handleNavigate(id)}
                      className={`w-full min-h-11 px-3 py-2.5 rounded-lg border text-sm font-medium flex items-center justify-between gap-3 ui-transition ${
                        isActive
                          ? 'bg-raised border-accent-amber text-ink'
                          : 'bg-surface border-border-default text-ink hover:bg-raised'
                      }`}
                    >
                      <span className="flex items-center gap-2.5">
                        <Icon className="w-4 h-4 text-ink-secondary" aria-hidden="true" />
                        <span>{label}</span>
                      </span>
                      <ChevronRight className="w-4 h-4 text-ink-muted" aria-hidden="true" />
                    </button>
                  </li>
                )
              })}
            </ul>
          </div>
        </div>
      </dialog>
    </div>
  )
}
