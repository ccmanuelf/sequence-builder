import type { MayAction, Session } from '@/lib/api'
import { computed, ref } from 'vue'
import { api, can } from '@/lib/api'

// Who is using the app (GET /api/session), shared by every screen: read by the app when it opens (App.vue) and again
// after a sign-in, a sign-out or a change of mode, so each screen hides the controls its session may not use. Before
// it is read, no control that changes anything is offered.
const current = ref<Session | null>(null)

export function useSession() {
  return current
}

export function setSession(session: Session | null) {
  current.value = session
}

export async function loadSession() {
  current.value = await api.session()
  return current.value
}

export function useCan(action: MayAction) {
  return computed(() => can(current.value, action))
}
