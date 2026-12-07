export type AppRole = 'employee' | 'supervisor' | 'admin'

export interface TeamSummary {
  id: string
  name: string
}

export interface CompanySummary {
  id: string
  name: string
  is_active: boolean
  settings: Record<string, unknown>
}

export interface UserSummary {
  id: string
  company_id: string | null
  employee_code: string | null
  email: string
  full_name: string
  team_id: string | null
  default_location_id: string | null
  roles: string[]
  is_super_admin: boolean
  must_change_password: boolean
  is_active: boolean
}

export interface AuthTokenResponse {
  access_token: string
  refresh_token: string
  token_type: string
  must_change_password: boolean
  user: UserSummary
}

export interface MeResponse {
  user: UserSummary
  company: CompanySummary | null
  team: TeamSummary | null
  supervised_teams: TeamSummary[]
}

export interface RoleCapabilities {
  isSuperAdmin: boolean
  isAdmin: boolean
  isSupervisor: boolean
  isEmployee: boolean
}

export function deriveRoleCapabilities(user: UserSummary | null): RoleCapabilities {
  if (!user) {
    return {
      isSuperAdmin: false,
      isAdmin: false,
      isSupervisor: false,
      isEmployee: false,
    }
  }
  const roles = new Set(user.roles)
  return {
    isSuperAdmin: user.is_super_admin,
    isAdmin: roles.has('admin'),
    isSupervisor: roles.has('supervisor'),
    isEmployee: roles.has('employee'),
  }
}
