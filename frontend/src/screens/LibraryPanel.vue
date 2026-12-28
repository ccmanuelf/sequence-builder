<script setup lang="ts">
import type { LibraryRow } from '@/lib/api'
import { IconUpload } from '@tabler/icons-vue'
import { onMounted, ref, useId } from 'vue'
import { useI18n } from 'vue-i18n'
import { api, ApiError } from '@/lib/api'
import { useCan } from '@/lib/session'

// The time-system libraries: load a library file and see the ones loaded (SPEC S3). The app ships no time-system
// table, so the user loads one. The file goes to the backend as it is, and the backend checks it and stores it, never
// changed; a step's codes are looked up in the newest library loaded for its system, the one marked in use.
const emit = defineEmits<{ loaded: [] }>()

const { t } = useI18n()
const inputId = useId()

const rows = ref<LibraryRow[]>([])
const listed = ref(false)
const message = ref('')
const errors = ref<{ heading: string, messages: string[] } | null>(null)
const loading = ref(false)
// Loading a library sets what everyone's codes are looked up in: a PowerUser's or an Admin's (backend/app/access.py).
const mayLoad = useCan('change_settings')

async function list() {
  try {
    rows.value = await api.libraries()
    listed.value = true
  }
  catch (error) {
    errors.value = { heading: t('libraries.unreachable'), messages: error instanceof ApiError ? error.messages : [] }
  }
}

async function load(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  if (!file || loading.value)
    return
  loading.value = true
  message.value = ''
  errors.value = null
  try {
    const { row, created } = await api.loadLibrary(file)
    message.value = t(created ? 'libraries.loaded' : 'libraries.same', { name: row.name, version: row.version })
    await list()
    emit('loaded')
  }
  catch (error) {
    errors.value = error instanceof ApiError
      ? { heading: t('libraries.refused'), messages: error.messages }
      : { heading: t('libraries.unreachable'), messages: [] }
  }
  finally {
    loading.value = false
    // The same file can be picked again, for instance after it was fixed.
    input.value = ''
  }
}

onMounted(list)
</script>

<template>
  <section aria-labelledby="libraries-heading" class="flex min-w-0 max-w-3xl flex-col gap-3" data-testid="libraries">
    <div>
      <h4 id="libraries-heading" class="mb-1 text-heading-compact">{{ t('libraries.heading') }}</h4>
      <p class="text-subtle-foreground">{{ t('libraries.help') }}</p>
    </div>
    <div v-if="mayLoad">
      <label :for="inputId" class="obtn" :aria-disabled="loading">
        <IconUpload class="ic" aria-hidden="true" />{{ t('libraries.load') }}
      </label>
      <input :id="inputId" type="file" accept="application/json,.json" class="sr-only" :disabled="loading" data-testid="library-file" @change="load">
    </div>
    <div role="status" data-testid="library-message">{{ message }}</div>
    <div role="alert" data-testid="library-errors">
      <template v-if="errors">
        <p class="font-semibold text-destructive">{{ errors.heading }}</p>
        <ul class="list-disc ps-5 text-destructive">
          <li v-for="text in errors.messages" :key="text">{{ text }}</li>
        </ul>
      </template>
    </div>
    <p v-if="listed && !rows.length" data-testid="no-library">{{ t('libraries.none') }}</p>
    <!-- On a narrow screen the list scrolls inside its own box, so it does not widen the page. -->
    <div v-if="rows.length" class="overflow-x-auto">
      <table class="text-left" data-testid="library-list">
        <thead>
          <tr>
            <th scope="col">{{ t('libraries.name') }}</th>
            <th scope="col">{{ t('libraries.version') }}</th>
            <th scope="col">{{ t('libraries.system') }}</th>
            <th scope="col" class="num">{{ t('libraries.codeCount') }}</th>
            <th scope="col">{{ t('libraries.source') }}</th>
            <th scope="col">{{ t('libraries.use') }}</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in rows" :key="JSON.stringify([row.name, row.version])">
            <td>{{ row.name }}</td>
            <td>{{ row.version }}</td>
            <td>{{ row.system }}</td>
            <td class="num">{{ row.code_count }}</td>
            <td>{{ row.source }}</td>
            <td>{{ row.in_use ? t('libraries.inUse') : t('libraries.older') }}</td>
          </tr>
        </tbody>
      </table>
    </div>
  </section>
</template>

<style scoped>
th, td { padding: 6px 16px 6px 0; border-bottom: 1px solid var(--border); vertical-align: top; }
th { font-weight: 600; color: var(--muted-foreground); }
label.obtn { cursor: pointer; }
label.obtn[aria-disabled="true"] { opacity: 0.55; cursor: not-allowed; }
/* The hidden file input keeps the keyboard: its label shows where focus is. */
label:has(+ input:focus-visible) { outline: 2px solid var(--ring); outline-offset: 2px; }
</style>
