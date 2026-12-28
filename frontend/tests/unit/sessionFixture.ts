import type { MayAction, Role, Session } from '@/lib/api'
import { MAY_ACTIONS } from '@/lib/api'

// Sessions as GET /api/session answers them (backend/app/main.py, session_answer), made up for the page's tests; what
// each role may do comes from the backend's permission table (backend/app/access.py), copied here per role.
const MAY: Record<Role, MayAction[]> = {
  reader: [],
  creator: ['edit', 'approve_study', 'save_teardown', 'save_anatomy'],
  poweruser: ['edit', 'release', 'load_samples', 'approve_study', 'save_teardown', 'save_anatomy', 'change_settings'],
  admin: [...MAY_ACTIONS],
}

export function sessionAs(role: Role, mode: Session['mode'] = 'team', name: string | null = role): Session {
  return {
    mode,
    signed_in: true,
    role,
    name: mode === 'solo' ? null : name,
    engineer_role: false,
    demo: false,
    may: Object.fromEntries(MAY_ACTIONS.map(action => [action, MAY[role].includes(action)])) as Session['may'],
  }
}

export const SOLO = sessionAs('admin', 'solo')

export const SIGNED_OUT: Session = {
  mode: 'team',
  signed_in: false,
  role: null,
  name: null,
  engineer_role: false,
  demo: false,
  may: Object.fromEntries(MAY_ACTIONS.map(action => [action, false])) as Session['may'],
}
