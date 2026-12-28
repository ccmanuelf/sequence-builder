<script setup lang="ts">
import type { ListEntry, ListName, ListVersion, ListVersionBase, StarterStep, Study } from '@/lib/api'
import { IconArrowBackUp, IconDeviceFloppy, IconPlus, IconTrash } from '@tabler/icons-vue'
import { computed, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import Field from '@/components/shared/Field.vue'
import { Input } from '@/components/ui/input'
import { useBuiltinLists } from '@/composables/useBuiltinLists'
import { api, ApiError, ENTRY_LISTS, KINDS, STARTER } from '@/lib/api'
import { addEntry, addStarter, editStarter, entryList, nameIn, phaseEntries, removeEntry, renameEntry, starterOrigin } from '@/lib/lists'
import { useCan } from '@/lib/session'
import { plainNumber, showExact } from '@/lib/steps'

// The built-in lists and the starter step library (SPEC › Expectations, D4, D5): view any saved version of a list,
// and change the newest, saved as the list's next version. The backend checks the change and refuses a blank or
// repeated name, a name over 200 characters and a starter SMV that is blank or not above 0, naming the entry. An
// older version is never changed, and a saved sequence keeps the names it was saved with. A starter step's figure is
// its SMV; a step added to a version keeps it as its allowed minutes, its basic minutes worked back from it.
const { t, locale } = useI18n()
const { lists, failed, load } = useBuiltinLists()

const NAMES: ListName[] = [...ENTRY_LISTS, STARTER]
const name = ref<ListName>(NAMES[0]!)
const versions = ref<ListVersionBase[]>([])
const shownVersion = ref<number | null>(null)
const older = ref<ListVersion | null>(null)
// The newest version's content as changed here, not yet saved.
const entries = ref<ListEntry[]>([])
const steps = ref<StarterStep[]>([])
const message = ref('')
const errors = ref<{ heading: string, messages: string[] } | null>(null)
const saving = ref(false)

const newest = computed(() => lists.value?.find(list => list.name === name.value) ?? null)
const isNewest = computed(() => newest.value !== null && shownVersion.value === newest.value.version)
// The lists are values others use: a PowerUser or an Admin edits them; everyone else reads them (backend/app/access.py).
const mayChange = useCan('change_settings')
const editable = computed(() => isNewest.value && mayChange.value)
const shown = computed<ListVersion | null>(() => (isNewest.value ? newest.value : older.value))
const rowCount = computed(() => {
  if (isNewest.value)
    return name.value === STARTER ? steps.value.length : entries.value.length
  const version = shown.value
  return version === null ? 0 : version.name === STARTER ? version.content.steps.length : version.content.entries.length
})
const studies = computed<Study[]>(() => (shown.value && 'studies' in shown.value ? shown.value.studies : []))

function reset() {
  const version = newest.value
  entries.value = version && version.name !== STARTER ? version.content.entries.map(entry => ({ ...entry })) : []
  steps.value = version && version.name === STARTER ? version.content.steps.map(step => ({ ...step })) : []
}

async function listVersions() {
  try {
    versions.value = await api.listVersions(name.value)
  }
  catch (error) {
    errors.value = { heading: t('lists.unreachable'), messages: error instanceof ApiError ? error.messages : [] }
  }
}

// Picking another list shows its newest version, ready to change.
watch([name, newest], () => {
  shownVersion.value = newest.value?.version ?? null
  older.value = null
  reset()
  void listVersions()
}, { immediate: true })

async function show(version: number) {
  shownVersion.value = version
  older.value = null
  if (isNewest.value)
    return
  try {
    older.value = await api.listVersion(name.value, version)
  }
  catch (error) {
    errors.value = { heading: t('lists.unreachable'), messages: error instanceof ApiError ? error.messages : [] }
  }
}

const savedAt = (at: string) => at.replace('T', ' ').replace('Z', ' UTC')

// The entry being added.
const draft = ref({ en: '', es: '', phase: '', machineType: '', kind: '', minutes: '' })
const phaseOptions = computed(() => phaseEntries(lists.value))
const machineTypes = computed(() => entryList(lists.value, 'machine_types'))
const phaseShown = (key: string) => {
  const entry = phaseOptions.value.find(phase => phase.key === key)
  return entry ? nameIn(entry, locale.value) : key
}
const machineShown = (key: string | null) => {
  if (key === null)
    return t('lists.machineWord.none')
  const entry = machineTypes.value.find(machine => machine.key === key)
  return entry ? nameIn(entry, locale.value) : key
}
const studyName = (key: string | null) => {
  const study = studies.value.find(item => item.key === key)
  return study ? study.citation.slice(0, study.citation.indexOf(')') + 1) : ''
}
const timeFrom = (step: StarterStep) => {
  const origin = starterOrigin(step)
  return origin === 'study'
    ? t('lists.fromStudy', { study: studyName(step.study) })
    : origin === 'changed'
      ? t('lists.changed', { n: showExact(plainNumber(step.published_smv!), locale.value) })
      : t('lists.addedSmv')
}
// A study step's phase and kind are the app's estimates; a step added on this install has the ones picked for it.
const estimated = (step: StarterStep, shown: string) => (step.study === null ? shown : t('lists.estimated', { value: shown }))
const minutesText = (value: number | string) => (typeof value === 'number' ? showExact(plainNumber(value), locale.value) : value)

function add() {
  if (name.value === STARTER)
    steps.value = addStarter(steps.value, draft.value)
  else
    entries.value = addEntry(entries.value, draft.value.en, draft.value.es)
  draft.value = { en: '', es: '', phase: '', machineType: '', kind: '', minutes: '' }
}

function rename(key: string, language: 'en' | 'es', text: string) {
  if (name.value === STARTER)
    steps.value = editStarter(steps.value, key, { [language]: text })
  else
    entries.value = renameEntry(entries.value, key, { [language]: text })
}

const textOf = (event: Event) => (event.target as HTMLInputElement).value

function retime(key: string, text: string) {
  steps.value = editStarter(steps.value, key, { minutes: text })
}

function remove(key: string) {
  if (name.value === STARTER)
    steps.value = removeEntry(steps.value, key)
  else
    entries.value = removeEntry(entries.value, key)
}

async function save() {
  const version = newest.value
  if (!version || saving.value)
    return
  saving.value = true
  message.value = ''
  errors.value = null
  try {
    const content = name.value === STARTER ? { steps: steps.value } : { entries: entries.value }
    const saved = await api.saveList(name.value, content, version.version)
    message.value = t('lists.saved', { list: t(`lists.names.${name.value}`), n: saved.version })
    await load()
  }
  catch (error) {
    errors.value = error instanceof ApiError
      ? { heading: t('lists.refused', { n: version.version + 1 }), messages: error.messages }
      : { heading: t('lists.notSent'), messages: [] }
  }
  finally {
    saving.value = false
  }
}

onMounted(() => {
  if (!lists.value)
    void load()
})
</script>

<template>
  <section aria-labelledby="lists-heading" class="flex min-w-0 max-w-3xl flex-col gap-3" data-testid="lists-panel">
    <div>
      <h4 id="lists-heading" class="mb-1 text-heading-compact">{{ t('lists.heading') }}</h4>
      <p class="text-subtle-foreground">{{ t('lists.help') }}</p>
    </div>
    <p v-if="failed" role="alert" class="text-destructive">{{ t('lists.unreachable') }} {{ failed.join(' ') }}</p>
    <!-- Each picker is cut to the panel's width on a narrow screen, so its longest option (a version's date and time)
         never widens the page. -->
    <div class="flex flex-wrap gap-4">
      <Field v-slot="{ id }" :label="t('lists.list')" class="min-w-0 max-w-full">
        <select :id="id" v-model="name" class="pick w-full" data-testid="list-pick">
          <option v-for="item in NAMES" :key="item" :value="item">{{ t(`lists.names.${item}`) }}</option>
        </select>
      </Field>
      <Field v-slot="{ id }" :label="t('lists.shown')" class="min-w-0 max-w-full">
        <select :id="id" class="pick w-full" :value="shownVersion ?? ''" data-testid="list-version" @change="show(Number(($event.target as HTMLSelectElement).value))">
          <option v-for="row in versions" :key="row.version" :value="row.version">
            {{ t(row.version === newest?.version ? 'lists.newestOption' : 'lists.versionOption', { n: row.version, at: savedAt(row.saved_at) }) }}
          </option>
        </select>
      </Field>
    </div>
    <p v-if="!isNewest && shown" data-testid="list-older">{{ t('lists.older') }}</p>

    <div role="status" data-testid="list-message">{{ message }}</div>
    <div role="alert" data-testid="list-errors">
      <template v-if="errors">
        <p class="font-semibold text-destructive">{{ errors.heading }}</p>
        <ul class="list-disc ps-5 text-destructive">
          <li v-for="text in errors.messages" :key="text">{{ text }}</li>
        </ul>
      </template>
    </div>

    <ul v-if="studies.length" class="flex flex-col gap-1" data-testid="list-studies" :aria-label="t('lists.studies')">
      <li v-for="study in studies" :key="study.key">
        {{ t('lists.studyLine', { citation: study.citation, steps: study.steps, operations: study.operations, sum: showExact(study.published_sum, locale), printed: showExact(study.printed_total, locale), retrieved: study.retrieved }) }}
        <a :href="study.url" class="break-all underline" rel="noopener noreferrer" target="_blank">{{ study.url }}</a>
      </li>
    </ul>
    <p v-if="name === 'starter_steps'">{{ t('lists.smvRule') }} {{ t('lists.measured') }}</p>

    <!-- On a narrow screen the table scrolls inside its own box, so it does not widen the page. The box is relative so
         that the hidden "Remove" header, which is positioned absolutely, is clipped by it too. -->
    <div v-if="shown" class="relative overflow-x-auto" data-testid="list-table-box">
      <p v-if="rowCount === 0">{{ t('lists.none') }}</p>
      <table v-else class="text-left" data-testid="list-table">
        <thead>
          <tr>
            <th scope="col">{{ t('lists.english') }}</th>
            <th scope="col">{{ t('lists.spanish') }}</th>
            <template v-if="name === 'starter_steps'">
              <th scope="col" class="num">{{ t('lists.minutes') }}</th>
              <th scope="col">{{ t('lists.timeFrom') }}</th>
              <th scope="col">{{ t('lists.phase') }}</th>
              <th scope="col">{{ t('lists.machineType') }}</th>
              <th scope="col">{{ t('lists.machineFrom') }}</th>
              <th scope="col">{{ t('lists.kind') }}</th>
            </template>
            <th v-if="editable" scope="col"><span class="sr-only">{{ t('lists.remove') }}</span></th>
          </tr>
        </thead>
        <tbody v-if="editable && name === 'starter_steps'">
          <tr v-for="item in steps" :key="item.key" :data-key="item.key">
            <td><input class="cell" :aria-label="`${t('lists.english')}: ${item.en}`" :value="item.en" @change="rename(item.key, 'en', textOf($event))"></td>
            <td><input class="cell" :aria-label="`${t('lists.spanish')}: ${item.es}`" :value="item.es" @change="rename(item.key, 'es', textOf($event))"></td>
            <td class="num"><input class="cell num" inputmode="decimal" :aria-label="`${t('lists.minutes')}: ${nameIn(item, locale)}`" :value="minutesText(item.smv)" @change="retime(item.key, textOf($event))"></td>
            <td>{{ timeFrom(item) }}</td>
            <td>{{ estimated(item, phaseShown(item.phase)) }}</td>
            <td>{{ machineShown(item.machine_type) }}</td>
            <td>{{ t(`lists.machineWord.${item.machine_type_from ?? 'none'}`) }}</td>
            <td>{{ estimated(item, t(`products.kindWord.${item.kind}`)) }}</td>
            <td>
              <button type="button" class="obtn" :aria-label="t('lists.removeNamed', { name: nameIn(item, locale) })" @click="remove(item.key)">
                <IconTrash class="ic" aria-hidden="true" />{{ t('lists.remove') }}
              </button>
            </td>
          </tr>
        </tbody>
        <tbody v-else-if="editable">
          <tr v-for="item in entries" :key="item.key" :data-key="item.key">
            <td><input class="cell" :aria-label="`${t('lists.english')}: ${item.en}`" :value="item.en" @change="rename(item.key, 'en', textOf($event))"></td>
            <td><input class="cell" :aria-label="`${t('lists.spanish')}: ${item.es}`" :value="item.es" @change="rename(item.key, 'es', textOf($event))"></td>
            <td>
              <button type="button" class="obtn" :aria-label="t('lists.removeNamed', { name: nameIn(item, locale) })" @click="remove(item.key)">
                <IconTrash class="ic" aria-hidden="true" />{{ t('lists.remove') }}
              </button>
            </td>
          </tr>
        </tbody>
        <tbody v-else-if="shown.name === 'starter_steps'">
          <tr v-for="item in shown.content.steps" :key="item.key">
            <td>{{ item.en }}</td>
            <td>{{ item.es }}</td>
            <td class="num">{{ minutesText(item.smv) }}</td>
            <td>{{ timeFrom(item) }}</td>
            <td>{{ estimated(item, phaseShown(item.phase)) }}</td>
            <td>{{ machineShown(item.machine_type) }}</td>
            <td>{{ t(`lists.machineWord.${item.machine_type_from ?? 'none'}`) }}</td>
            <td>{{ estimated(item, t(`products.kindWord.${item.kind}`)) }}</td>
          </tr>
        </tbody>
        <tbody v-else>
          <tr v-for="item in shown.content.entries" :key="item.key">
            <td>{{ item.en }}</td>
            <td>{{ item.es }}</td>
          </tr>
        </tbody>
      </table>
    </div>

    <!-- Not a form: Enter in a box adds nothing, and the editor's own form stays the page's one form to submit. -->
    <div v-if="editable" class="flex flex-col gap-3" role="group" :aria-label="t('lists.addHeading')" data-testid="list-add">
      <p class="font-semibold">{{ t('lists.addHeading') }}</p>
      <div class="grid gap-3 sm:grid-cols-2">
        <Field v-slot="{ id }" :label="t('lists.english')">
          <Input :id="id" v-model="draft.en" autocomplete="off" />
        </Field>
        <Field v-slot="{ id }" :label="t('lists.spanish')">
          <Input :id="id" v-model="draft.es" autocomplete="off" />
        </Field>
        <template v-if="name === 'starter_steps'">
          <Field v-slot="{ id }" :label="t('lists.phase')">
            <select :id="id" v-model="draft.phase" class="pick">
              <option value="" disabled>{{ t('products.pickPhase') }}</option>
              <option v-for="phase in phaseOptions" :key="phase.key" :value="phase.key">{{ nameIn(phase, locale) }}</option>
            </select>
          </Field>
          <Field v-slot="{ id }" :label="t('lists.machineType')">
            <select :id="id" v-model="draft.machineType" class="pick">
              <option value="">{{ t('lists.noMachine') }}</option>
              <option v-for="machine in machineTypes" :key="machine.key" :value="machine.key">{{ nameIn(machine, locale) }}</option>
            </select>
          </Field>
          <Field v-slot="{ id }" :label="t('lists.kind')">
            <select :id="id" v-model="draft.kind" class="pick">
              <option value="" disabled>{{ t('editor.pickKind') }}</option>
              <option v-for="kind in KINDS" :key="kind" :value="kind">{{ t(`products.kindWord.${kind}`) }}</option>
            </select>
          </Field>
          <Field v-slot="{ id }" :label="t('lists.minutes')">
            <Input :id="id" v-model="draft.minutes" inputmode="decimal" autocomplete="off" />
          </Field>
        </template>
      </div>
      <div>
        <button type="button" class="obtn" @click="add">
          <IconPlus class="ic" aria-hidden="true" />{{ t('lists.add') }}
        </button>
      </div>
    </div>

    <div v-if="editable && newest" class="flex flex-wrap gap-2">
      <!-- Its name says which list it saves, so it is never taken for the step editor's own save; a long name wraps. -->
      <button type="button" class="obtn wraps" :disabled="saving" data-testid="list-save" @click="save">
        <IconDeviceFloppy class="ic" aria-hidden="true" />{{ t(`lists.save.${name}`, { n: newest.version + 1 }) }}
      </button>
      <button type="button" class="obtn" @click="reset">
        <IconArrowBackUp class="ic" aria-hidden="true" />{{ t('lists.reset') }}
      </button>
    </div>
  </section>
</template>

<style scoped>
th, td { padding: 6px 12px 6px 0; border-bottom: 1px solid var(--border); vertical-align: top; }
th { font-weight: 600; color: var(--muted-foreground); }
.pick { min-height: 44px; border: 1px solid var(--input); border-radius: var(--radius-md); background: var(--card); color: var(--foreground); padding: 0 12px; max-width: 100%; }
.cell { min-height: 36px; width: 14rem; max-width: 60vw; border: 1px solid var(--input); border-radius: var(--radius-sm); background: var(--card); color: var(--foreground); padding: 0 8px; }
.cell.num { width: 6rem; text-align: right; }
.obtn:disabled { opacity: 0.55; cursor: not-allowed; }
.obtn.wraps { white-space: normal; text-align: start; padding-block: 8px; }
</style>
