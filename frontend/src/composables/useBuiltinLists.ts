import type { ListVersion } from '@/lib/api'
import { ref } from 'vue'
import { api, ApiError } from '@/lib/api'

// The newest version of each built-in list and of the starter library, shared by every screen that offers them: the
// new product form, the step editor's pickers and the lists panel. A save in the panel loads them again, so every
// picker offers the version just saved.
const lists = ref<ListVersion[] | null>(null)
const failed = ref<string[] | null>(null)

async function load() {
  try {
    lists.value = await api.lists()
    failed.value = null
  }
  catch (error) {
    failed.value = error instanceof ApiError ? error.messages : []
  }
}

export function useBuiltinLists() {
  return { lists, failed, load }
}
