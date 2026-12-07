import { useMemo, useState } from 'react'
import { ErrorState, LoadingState } from './components/ui/StateBlocks'
import { AppShell } from './app/AppShell'
import {
  getAuthorizedNavItems,
  getDefaultRoute,
  type NavRouteId,
} from './app/navigation'
import { WorkspaceStageView } from './app/WorkspaceStageView'
import { AuthProvider } from './features/auth/AuthProvider'
import { useAuth } from './features/auth/authContext'
import { LoginView } from './features/auth/LoginView'

function AuthenticatedWorkspace({
  profile,
  capabilities,
}: {
  profile: NonNullable<ReturnType<typeof useAuth>['profile']>
  capabilities: ReturnType<typeof useAuth>['capabilities']
}) {
  const authorizedItems = useMemo(() => getAuthorizedNavItems(capabilities), [capabilities])
  const defaultRoute = useMemo(() => getDefaultRoute(capabilities), [capabilities])
  const [selectedRoute, setSelectedRoute] = useState<NavRouteId | null>(null)

  const activeRoute = useMemo(() => {
    if (selectedRoute && authorizedItems.some((item) => item.id === selectedRoute)) {
      return selectedRoute
    }
    return defaultRoute
  }, [selectedRoute, authorizedItems, defaultRoute])

  return (
    <AppShell key={profile.user.id} activeRoute={activeRoute} onSelectRoute={setSelectedRoute}>
      <WorkspaceStageView route={activeRoute} />
    </AppShell>
  )
}

function AuthenticatedApp() {
  const { status, profile, capabilities, error, refreshProfile, logout } = useAuth()

  if (status === 'loading') {
    if (error) {
      return (
        <div className="min-h-dvh bg-page flex items-center justify-center p-4">
          <div className="w-full max-w-md space-y-3">
            <ErrorState message={error} onRetry={() => void refreshProfile()} />
            <button
              type="button"
              onClick={() => void logout()}
              className="min-h-11 px-4 py-2 rounded-lg border border-border-default bg-surface text-sm font-medium text-ink"
            >
              Kembali ke Halaman Login
            </button>
          </div>
        </div>
      )
    }
    return (
      <div className="min-h-dvh bg-page flex items-center justify-center p-4">
        <div className="w-full max-w-sm">
          <LoadingState message="Memeriksa sesi login..." />
        </div>
      </div>
    )
  }

  if (status === 'unauthenticated' || !profile) {
    return <LoginView />
  }

  return (
    <AuthenticatedWorkspace
      key={profile.user.id}
      profile={profile}
      capabilities={capabilities}
    />
  )
}

export function App() {
  return (
    <AuthProvider>
      <AuthenticatedApp />
    </AuthProvider>
  )
}

export default App
