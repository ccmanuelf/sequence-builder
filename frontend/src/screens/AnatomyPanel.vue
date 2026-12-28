<script setup lang="ts">
import type { Anatomy, AnatomyPart, Features, PartBox, PickOption } from '@/lib/api'
import type { PartForm } from '@/lib/anatomy'
import { IconCircleCheck, IconDeviceFloppy, IconPlus, IconSparkles, IconX } from '@tabler/icons-vue'
import { computed, nextTick, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import DiscardConfirm from '@/components/capture/DiscardConfirm.vue'
import { boxFromDrag, formOf, partsOf, percentOf, percentText, pickName, shrinkPicture, withPercent } from '@/lib/anatomy'
import { api, ApiError, can, DEFAULT_SETTINGS, keyFrom } from '@/lib/api'
import { loadSession, useSession } from '@/lib/session'
import { nameIn } from '@/lib/lists'
import { showExact } from '@/lib/steps'
import { sizeText } from '@/lib/study'

// The Anatomy reveal (SPEC S6, D8): product pictures or tech-pack pages, no sample. Started from a version's view, or
// from the products screen for a new product (no `version`). The planner uploads pictures (kept on this install; the
// demo maps parts by hand too, SPEC S6, D8), each drawn down to PICTURE_SIDE in the browser first (src/lib/anatomy.ts),
// draws each part as a box on one picture, names it, picks its phase and the library steps it
// takes. Where a PowerUser or an Admin switched the AI draft on and the claude executable is found, the AI draft comes
// first (SPEC D8): after the notice of what it sends is confirmed, it drafts parts for the user to review and edit here,
// and saves nothing by itself. The backend works out each part's figures (backend/app/anatomy.py); the save adds each
// pick as a draft step tagged estimated and freezes the map with its pictures.
const props = defineProps<{ productKey?: string, version?: number, next?: number }>()
const emit = defineEmits<{ saved: [key: string, version: number] }>()

const { t, locale } = useI18n()

const features = ref<Features | null>(null)
const session = useSession()
const maps = ref<Anatomy[]>([])
const current = ref<Anatomy | null>(null)
const forms = ref<PartForm[]>([])
const dirty = ref(false)
const shown = ref<number | null>(null)
const file = ref<File | null>(null)
const picks = ref<Record<number, string>>({})
const errors = ref<string[]>([])
const busy = ref(false)
const newName = ref('')
const savedNow = ref<number | null>(null)
const discardedNow = ref<number | null>(null)
const drafted = ref(false)
const noticeRead = ref(false)
const drag = ref<{ x: number, y: number, at: { x: number, y: number } } | null>(null)
const frame = ref<HTMLElement | null>(null)

const isNew = computed(() => props.version === undefined)
const newKey = computed(() => keyFrom(newName.value))
const open = computed(() => current.value?.status === 'open')
const maxSize = computed(() => sizeText(features.value?.max_picture_bytes ?? 0))
const exact = (text: string) => showExact(text, locale.value)
const ai = computed(() => features.value?.ai_draft ?? null)
// The AI draft runs only with the owner's switch on, outside the demo, with the claude executable found.
const aiReady = computed(() => ai.value !== null && ai.value.on && !ai.value.demo && ai.value.cli_found)
const byId = computed(() => new Map((current.value?.options ?? []).map(option => [option.id, option])))
const starterOptions = computed(() => (current.value?.options ?? []).filter(option => option.from === 'starter'))
const libraryGroups = computed(() => {
  const groups = new Map<string, PickOption[]>()
  for (const option of current.value?.options ?? []) {
    if (option.from === 'library')
      groups.set(option.system!, [...(groups.get(option.system!) ?? []), option])
  }
  return [...groups.entries()].map(([system, options]) => ({ system, library: options[0]!.library!, options }))
})
const canSave = computed(() => open.value && !dirty.value && current.value!.complete && can(session.value, 'save_anatomy'))
const saveWhy = computed(() => {
  if (!open.value || canSave.value || !current.value!.parts.length)
    return null
  if (dirty.value)
    return t('anatomy.saveParts')
  if (!can(session.value, 'save_anatomy'))
    return t('anatomy.saveOwner')
  return current.value!.missing.join(' ')
})
const saveLabel = computed(() => current.value?.version === null
  ? t('anatomy.saveNew', { name: current.value.product_name })
  : t('anatomy.save', { n: props.next }))
const stepsSaved = computed(() => (current.value?.parts ?? []).reduce((sum, part) => sum + (part.op_ids?.length ?? 0), 0))

function failed(error: unknown) {
  errors.value = error instanceof ApiError ? error.messages : [t('products.unreachable')]
}

async function run(work: () => Promise<void>) {
  if (busy.value)
    return
  busy.value = true
  errors.value = []
  try {
    await work()
  }
  catch (error) {
    failed(error)
  }
  finally {
    busy.value = false
  }
}

// Keeps the map the backend answered. `refresh` takes the editor's parts back to what is kept; otherwise unsaved edits
// stay as they are.
function keep(found: Anatomy, refresh = false) {
  const other = current.value?.id !== found.id
  current.value = found
  if (other || refresh || !dirty.value) {
    forms.value = found.parts.map(formOf)
    dirty.value = false
  }
  if (other || shown.value === null || !found.pictures.some(picture => picture.n === shown.value))
    shown.value = found.pictures[0]?.n ?? null
  const at = maps.value.findIndex(row => row.id === found.id)
  if (at === -1)
    maps.value = [found, ...maps.value]
  else
    maps.value.splice(at, 1, found)
}

const start = () => run(async () => {
  const key = isNew.value ? newKey.value : props.productKey!
  const body = isNew.value
    ? { product_name: newName.value.trim(), settings: { ...DEFAULT_SETTINGS } }
    : { version: props.version! }
  keep(await api.newAnatomy(key, body), true)
  savedNow.value = null
  discardedNow.value = null
  drafted.value = false
})

const upload = () => run(async () => {
  const picture = await shrinkPicture(file.value!, features.value!.max_picture_bytes)
  const found = await api.addPicture(current.value!.id, picture)
  keep(found)
  shown.value = found.pictures.at(-1)?.n ?? null
  file.value = null
})

const removePicture = (n: number) => run(async () => {
  keep(await api.removePicture(current.value!.id, n))
})

async function addPart(box: PartBox) {
  forms.value = [...forms.value, { name: '', phase: '', picture: shown.value!, box, picks: [], ai: false }]
  dirty.value = true
  await nextTick()
  document.getElementById(`part-name-${forms.value.length}`)?.focus()
}

// A drag on the shown picture marks a new part's box.
function point(event: PointerEvent) {
  const rect = frame.value!.getBoundingClientRect()
  return { x: event.clientX - rect.left, y: event.clientY - rect.top }
}
function dragStart(event: PointerEvent) {
  if (!open.value || busy.value)
    return
  const at = point(event)
  drag.value = { ...at, at }
  ;(event.currentTarget as Element).setPointerCapture?.(event.pointerId)
}
function dragMove(event: PointerEvent) {
  if (drag.value)
    drag.value = { ...drag.value, at: point(event) }
}
function dragEnd(event: PointerEvent) {
  if (!drag.value)
    return
  const rect = frame.value!.getBoundingClientRect()
  const box = boxFromDrag(drag.value, point(event), rect.width, rect.height)
  drag.value = null
  if (box)
    void addPart(box)
}
const dragBox = computed(() => {
  if (!drag.value || !frame.value)
    return null
  const rect = frame.value.getBoundingClientRect()
  return boxFromDrag(drag.value, drag.value.at, rect.width, rect.height)
})

function changed() {
  dirty.value = true
}

function setBox(index: number, field: keyof PartBox, text: string) {
  const box = withPercent(forms.value[index]!.box, field, text)
  if (box) {
    forms.value[index]!.box = box
    dirty.value = true
  }
}

function addPick(index: number) {
  const pick = picks.value[index]
  if (pick) {
    forms.value[index]!.picks = [...forms.value[index]!.picks, pick]
    dirty.value = true
  }
}

function removePick(index: number, at: number) {
  forms.value[index]!.picks = forms.value[index]!.picks.filter((_, i) => i !== at)
  dirty.value = true
}

function removePart(index: number) {
  forms.value = forms.value.filter((_, i) => i !== index)
  dirty.value = true
}

const saveParts = () => run(async () => {
  keep(await api.putParts(current.value!.id, partsOf(forms.value)), true)
})

const undoParts = () => {
  forms.value = current.value!.parts.map(formOf)
  dirty.value = false
}

const confirmNotice = () => run(async () => {
  const settings = await api.confirmAiNotice()
  features.value = { ...features.value!, ai_draft: { ...features.value!.ai_draft, notice_confirmed_at: settings.ai_notice_confirmed_at } }
})

// The AI draft's parts join the editor, unsaved, for the user to review: nothing is kept until "Save the parts".
const draft = () => run(async () => {
  const answer = await api.aiDraft(current.value!.id)
  keep(answer.anatomy)
  forms.value = [...forms.value, ...answer.draft.map(formOf)]
  dirty.value = true
  drafted.value = true
})

const save = () => run(async () => {
  const answer = await api.saveAnatomy(current.value!.id, locale.value.startsWith('es') ? 'es' : 'en')
  keep(answer.anatomy, true)
  savedNow.value = answer.version.sequence.version
  emit('saved', answer.version.sequence.key, answer.version.sequence.version)
})

const discard = () => run(async () => {
  const id = current.value!.id
  await api.discardAnatomy(id)
  maps.value = maps.value.filter(row => row.id !== id)
  current.value = null
  forms.value = []
  dirty.value = false
  discardedNow.value = id
})

function choose(row: Anatomy) {
  keep(row, true)
  discardedNow.value = null
  drafted.value = false
}

const title = (row: Anatomy) => row.version === null
  ? t('anatomy.titleNew', { n: row.id, name: row.product_name })
  : t('anatomy.title', { n: row.id, v: row.version })

// A part's field, named with its part, so each field on the page has a name of its own.
const fieldName = (key: string, n: number) => `${t(key)}, ${t('anatomy.partN', { n })}`

function pickLine(part: AnatomyPart, index: number) {
  const figure = part.figures.picks[index]!
  const name = pickName(byId.value.get(figure.id), figure.id, locale.value)
  return figure.from === 'starter'
    ? t('anatomy.starterLine', { name, smv: exact(figure.smv!), factor: exact(figure.allowance_factor!), basic: exact(figure.basic_min) })
    : t('anatomy.codeLine', { name, tmu: exact(figure.tmu!), per: exact(figure.minutes_per_tmu!), basic: exact(figure.basic_min) })
}

function totalLine(part: AnatomyPart) {
  const parts = part.figures.picks.map(figure => `(${exact(figure.basic_min)})`)
  return t('anatomy.totalLine', { n: part.n, parts: `(${parts.join(' + ')})`, basic: exact(part.figures.basic_min!) })
}

onMounted(() => run(async () => {
  const [found, listed] = await Promise.all([api.features(), isNew.value ? api.newProductAnatomies() : api.anatomies(props.productKey!)])
  features.value = found
  maps.value = listed
  try {
    await loadSession()
  }
  catch {
    // No session read, no save button; marking works as before.
  }
}))
</script>

<template>
  <section aria-labelledby="anatomy-heading" class="anatomy flex flex-col gap-4" data-testid="anatomy-panel">
    <h4 id="anatomy-heading" class="text-heading-compact">{{ t('anatomy.heading') }}</h4>
    <p class="note">{{ t('anatomy.lead') }}</p>
    <p v-if="errors.length" role="alert" class="text-destructive" data-testid="anatomy-errors">{{ errors.join(' ') }}</p>

    <template v-if="features">
      <div v-if="isNew" class="flex flex-wrap items-end gap-2">
        <label class="flex max-w-full min-w-0 flex-col gap-1">
          <span class="text-label">{{ t('anatomy.newName') }}</span>
          <input v-model="newName" class="field" autocomplete="off" data-testid="anatomy-name">
        </label>
        <button type="button" class="obtn" :disabled="busy || !newKey" data-testid="anatomy-start" @click="start">
          {{ t('anatomy.startNew') }}
        </button>
      </div>
      <div v-else>
        <button type="button" class="obtn" :disabled="busy" data-testid="anatomy-start" @click="start">
          {{ t('anatomy.start', { n: props.version }) }}
        </button>
      </div>
    </template>

    <p v-if="discardedNow !== null" role="status" data-testid="anatomy-discarded">{{ t('anatomy.discarded', { n: discardedNow }) }}</p>

    <div v-if="maps.length" class="relative overflow-x-auto">
      <table class="text-left" data-testid="anatomy-list">
        <caption class="mb-1 text-left text-label">{{ isNew ? t('anatomy.listNew') : t('anatomy.list') }}</caption>
        <thead>
          <tr>
            <th scope="col">{{ t('anatomy.number') }}</th>
            <th scope="col">{{ t('study.status') }}</th>
            <th scope="col"><span class="sr-only">{{ t('study.openColumn') }}</span></th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in maps" :key="row.id">
            <td>{{ title(row) }}</td>
            <td>{{ row.status === 'saved' ? t('anatomy.savedAs', { n: row.saved_version }) : t('study.openStatus') }}</td>
            <td>
              <button type="button" class="obtn" :aria-pressed="current?.id === row.id" :disabled="busy" @click="choose(row)">
                {{ t('anatomy.openMap', { n: row.id }) }}
              </button>
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <section v-if="current" :key="current.id" aria-labelledby="current-anatomy" class="flex flex-col gap-4" data-testid="current-anatomy">
      <h5 id="current-anatomy" class="text-heading-compact">{{ title(current) }}</h5>
      <p v-if="current.status === 'saved'" role="status" data-testid="anatomy-saved-status">
        {{ t('anatomy.savedStatus', { n: current.saved_version }) }}
      </p>

      <!-- Pictures: product pictures or tech-pack pages, PNG or JPEG, from this device. -->
      <div v-if="open && features?.picture_upload" class="flex flex-wrap items-end gap-2">
        <label class="flex flex-col gap-1">
          <span class="text-label">{{ t('anatomy.picture', { size: maxSize }) }}</span>
          <input
            type="file"
            :accept="(features?.picture_types ?? []).join(',')"
            data-testid="anatomy-file"
            @change="file = ($event.target as HTMLInputElement).files?.[0] ?? null"
          >
        </label>
        <button type="button" class="obtn" :disabled="busy || !file" data-testid="anatomy-upload" @click="upload">
          <IconPlus class="ic" aria-hidden="true" />{{ t('anatomy.upload') }}
        </button>
      </div>
      <div v-if="current.pictures.length" class="flex flex-wrap items-center gap-2" role="group" :aria-label="t('anatomy.pictures')">
        <template v-for="picture in current.pictures" :key="picture.n">
          <button type="button" class="obtn" :aria-pressed="shown === picture.n" :data-testid="`anatomy-show-${picture.n}`" @click="shown = picture.n">
            {{ t('anatomy.showPicture', { n: picture.n }) }}
          </button>
          <button v-if="open" type="button" class="obtn" :disabled="busy" @click="removePicture(picture.n)">
            <IconX class="ic" aria-hidden="true" />{{ t('anatomy.removePicture', { n: picture.n }) }}
          </button>
        </template>
      </div>

      <!-- The AI draft comes first wherever it is on (SPEC D8), before the manual marking hint; manual marking is always
           there. -->
      <section v-if="open && aiReady" aria-labelledby="anatomy-ai" class="ai-block flex flex-col gap-2" data-testid="anatomy-ai">
        <h6 id="anatomy-ai" class="font-semibold">{{ t('anatomy.aiHeading') }}</h6>
        <p data-testid="anatomy-ai-notice">{{ t('anatomy.aiNotice') }}</p>
        <template v-if="!ai!.notice_confirmed_at">
          <label class="flex items-center gap-2">
            <input v-model="noticeRead" type="checkbox" data-testid="anatomy-ai-read">
            <span>{{ t('anatomy.aiRead') }}</span>
          </label>
          <div>
            <button type="button" class="obtn" :disabled="busy || !noticeRead" data-testid="anatomy-ai-confirm" @click="confirmNotice">
              {{ t('anatomy.aiConfirm') }}
            </button>
          </div>
        </template>
        <div v-else>
          <button type="button" class="obtn" :disabled="busy || !current.pictures.length" data-testid="anatomy-ai-draft" @click="draft">
            <IconSparkles class="ic" aria-hidden="true" />{{ busy ? t('anatomy.aiRunning') : t('anatomy.aiDraft') }}
          </button>
        </div>
        <p v-if="drafted" role="status" data-testid="anatomy-ai-drafted">{{ t('anatomy.aiDrafted') }}</p>
      </section>
      <p v-else-if="open && ai?.on && !ai.demo && !ai.cli_found" class="note" data-testid="anatomy-ai-missing">{{ t('anatomy.aiMissing') }}</p>

      <!-- The shown picture, each part on it as a box; drag on it to mark a new part. -->
      <div v-if="shown !== null" class="flex flex-col gap-2">
        <p v-if="open" class="note">{{ t('anatomy.drawHint') }}</p>
        <div ref="frame" class="frame relative" data-testid="anatomy-frame">
          <img :src="api.pictureUrl(current.id, shown)" :alt="t('anatomy.pictureAlt', { n: shown })" class="picture" draggable="false">
          <div
            v-for="(form, index) in forms"
            v-show="form.picture === shown"
            :key="index"
            class="box absolute"
            :class="{ ai: form.ai }"
            :style="percentOf(form.box)"
            :data-testid="`anatomy-box-${index + 1}`"
          >
            <span class="tag">{{ index + 1 }}{{ form.name ? ` · ${form.name}` : '' }}</span>
          </div>
          <div v-if="dragBox" class="box drawing absolute" :style="percentOf(dragBox)" />
          <div
            v-if="open"
            class="absolute inset-0 draw"
            role="presentation"
            data-testid="anatomy-draw"
            @pointerdown.prevent="dragStart"
            @pointermove="dragMove"
            @pointerup="dragEnd"
            @pointercancel="drag = null"
          />
        </div>
        <div v-if="open">
          <button type="button" class="obtn" :disabled="busy" data-testid="anatomy-whole" @click="addPart({ x: 0, y: 0, w: 1, h: 1 })">
            <IconPlus class="ic" aria-hidden="true" />{{ t('anatomy.whole', { n: shown }) }}
          </button>
        </div>
      </div>

      <section
        v-for="(form, index) in forms"
        :key="index"
        :aria-labelledby="`part-${index + 1}`"
        class="part flex flex-col gap-3"
        :data-part="index + 1"
      >
        <h6 :id="`part-${index + 1}`" class="font-semibold">
          {{ t('anatomy.part', { n: index + 1, picture: form.picture }) }}<span v-if="form.ai"> · {{ t('anatomy.fromAi') }}</span>
        </h6>
        <div class="flex flex-wrap items-end gap-3">
          <label class="flex max-w-full min-w-0 flex-col gap-1">
            <span class="text-label">{{ t('anatomy.name') }}</span>
            <input :id="`part-name-${index + 1}`" v-model="form.name" :aria-label="fieldName('anatomy.name', index + 1)" class="field" autocomplete="off" :disabled="!open" @input="changed">
          </label>
          <label class="flex max-w-full min-w-0 flex-col gap-1">
            <span class="text-label">{{ t('anatomy.phase') }}</span>
            <select v-model="form.phase" :aria-label="fieldName('anatomy.phase', index + 1)" class="field" :disabled="!open" @change="changed">
              <option value="">{{ t('teardown.pick') }}</option>
              <option v-for="phase in current.phases" :key="phase.key" :value="phase.key">{{ nameIn(phase, locale) }}</option>
            </select>
          </label>
          <label class="flex max-w-full min-w-0 flex-col gap-1">
            <span class="text-label">{{ t('anatomy.onPicture') }}</span>
            <select v-model.number="form.picture" :aria-label="fieldName('anatomy.onPicture', index + 1)" class="field" :disabled="!open" @change="changed">
              <option v-for="picture in current.pictures" :key="picture.n" :value="picture.n">{{ t('anatomy.showPicture', { n: picture.n }) }}</option>
            </select>
          </label>
          <label v-for="field in (['x', 'y', 'w', 'h'] as const)" :key="field" class="flex max-w-full min-w-0 flex-col gap-1">
            <span class="text-label">{{ t(`anatomy.box.${field}`) }}</span>
            <input
              :value="percentText(form.box[field])"
              :aria-label="fieldName(`anatomy.box.${field}`, index + 1)"
              class="field short"
              inputmode="decimal"
              autocomplete="off"
              :disabled="!open"
              @change="setBox(index, field, ($event.target as HTMLInputElement).value)"
            >
          </label>
        </div>

        <!-- The library steps the part takes: starter steps, and codes of each newest loaded library. -->
        <div v-if="open" class="flex flex-wrap items-end gap-3">
          <label class="flex max-w-full min-w-0 flex-col gap-1">
            <span class="text-label">{{ t('anatomy.pickLabel') }}</span>
            <select v-model="picks[index]" :aria-label="fieldName('anatomy.pickLabel', index + 1)" class="field pick">
              <option :value="undefined">{{ t('teardown.pick') }}</option>
              <optgroup :label="t('anatomy.starterGroup')">
                <option v-for="option in starterOptions" :key="option.id" :value="option.id">{{ nameIn(option, locale) }} · {{ exact(String(option.smv)) }}</option>
              </optgroup>
              <optgroup v-for="group in libraryGroups" :key="group.system" :label="t('anatomy.libraryGroup', { system: group.system, name: group.library.name, version: group.library.version })">
                <option v-for="option in group.options" :key="option.id" :value="option.id">{{ option.key }} · {{ option.en }}</option>
              </optgroup>
            </select>
          </label>
          <button type="button" class="obtn" :disabled="busy || !picks[index]" @click="addPick(index)">
            <IconPlus class="ic" aria-hidden="true" />{{ t('anatomy.addPick', { n: index + 1 }) }}
          </button>
        </div>
        <ul v-if="form.picks.length" class="flex flex-col gap-1" :aria-label="t('anatomy.picksOf', { n: index + 1 })">
          <li v-for="(pick, at) in form.picks" :key="`${pick}-${at}`" class="flex flex-wrap items-center gap-2">
            <span>{{ pickName(byId.get(pick), pick, locale) }}</span>
            <button v-if="open" type="button" class="obtn" :disabled="busy" @click="removePick(index, at)">
              <IconX class="ic" aria-hidden="true" />{{ t('anatomy.removePick', { at: at + 1, n: index + 1 }) }}
            </button>
          </li>
        </ul>
        <div v-if="open">
          <button type="button" class="obtn" :disabled="busy" @click="removePart(index)">
            <IconX class="ic" aria-hidden="true" />{{ t('anatomy.removePart', { n: index + 1 }) }}
          </button>
        </div>

        <!-- The part's figures: the backend's, with every group bracketed, shown once the parts are saved. -->
        <template v-if="!dirty && current.parts[index]">
          <p v-for="message in current.parts[index]!.figures.errors" :key="message" role="alert" class="text-destructive">{{ message }}</p>
          <div v-if="current.parts[index]!.figures.basic_min !== null && current.parts[index]!.figures.picks.length" class="flex flex-col gap-1 math" :data-testid="`part-figures-${index + 1}`">
            <p v-for="(_, at) in current.parts[index]!.figures.picks" :key="at">{{ pickLine(current.parts[index]!, at) }}</p>
            <p class="font-semibold" :data-testid="`part-basic-${index + 1}`">{{ totalLine(current.parts[index]!) }}</p>
          </div>
          <p v-if="current.status === 'saved' && current.parts[index]!.op_ids" class="note">
            {{ t('anatomy.opIds', { ids: current.parts[index]!.op_ids!.join(', ') }) }}
          </p>
        </template>
      </section>

      <div v-if="open && (dirty || forms.length)" class="flex flex-wrap items-center gap-2">
        <button type="button" class="obtn" :disabled="busy || !dirty" data-testid="anatomy-save-parts" @click="saveParts">
          <IconDeviceFloppy class="ic" aria-hidden="true" />{{ t('anatomy.saveTheParts') }}
        </button>
        <button v-if="dirty" type="button" class="obtn" :disabled="busy" @click="undoParts">{{ t('anatomy.undoParts') }}</button>
        <p v-if="dirty" role="status" data-testid="anatomy-unsaved">{{ t('anatomy.unsaved') }}</p>
      </div>

      <div v-if="open && current.parts.length" class="flex flex-col gap-2">
        <button v-if="canSave" type="button" class="obtn self-start" :disabled="busy" data-testid="anatomy-save" @click="save">
          <IconCircleCheck class="ic" aria-hidden="true" />{{ saveLabel }}
        </button>
        <p v-else-if="saveWhy" role="status" data-testid="anatomy-save-why">{{ saveWhy }}</p>
      </div>

      <ul v-if="current.corrections.length" class="flex flex-col gap-1" data-testid="anatomy-corrections" :aria-label="t('anatomy.corrections')">
        <li v-for="row in current.corrections" :key="`${row.part}-${row.teardown_id}`">
          {{ t('anatomy.correction', { part: row.part, teardown: row.teardown_id, v: row.version }) }}
        </li>
      </ul>

      <!-- Discard: an open map removed with its pictures and parts, after one question. -->
      <DiscardConfirm
        v-if="open"
        prefix="anatomy"
        :busy="busy"
        :label="t('anatomy.discard')"
        :question="t('anatomy.discardConfirm', { n: current.id })"
        :yes="t('anatomy.discardYes', { n: current.id })"
        :no="t('study.discardNo')"
        @confirm="discard"
      />
      <p v-if="savedNow !== null && current.status === 'saved'" role="status" data-testid="anatomy-saved">
        {{ t('anatomy.saved', { n: savedNow, steps: stepsSaved, parts: current.parts.length }) }}
      </p>
    </section>
  </section>
</template>

<style scoped>
.anatomy { border: 1px solid var(--border); border-radius: var(--radius-md); padding: 16px; overflow-wrap: anywhere; }
.part { border-top: 1px solid var(--border); padding-top: 12px; }
.ai-block { border-left: 4px solid var(--muted-foreground); padding-left: 12px; }
th, td { padding: 6px 12px 6px 0; border-bottom: 1px solid var(--border); vertical-align: middle; }
th { font-weight: 600; color: var(--muted-foreground); }
.frame { display: inline-block; max-width: 100%; align-self: flex-start; overflow: hidden; touch-action: none; user-select: none; }
.picture { display: block; max-width: 100%; max-height: 70vh; height: auto; }
.box { border: 2px solid var(--primary); background: color-mix(in srgb, var(--primary) 12%, transparent); pointer-events: none; }
.box.ai { border-style: dashed; }
.box.drawing { border-style: dotted; }
.tag { position: absolute; top: 0; left: 0; max-width: 100%; overflow: hidden; text-overflow: ellipsis; background: var(--primary); color: var(--primary-foreground); font-size: 12px; padding: 0 4px; white-space: nowrap; }
.draw { cursor: crosshair; }
.math { font-variant-numeric: tabular-nums; }
.field { min-height: 44px; border: 1px solid var(--input); border-radius: var(--radius-md); background: var(--card); padding: 0 8px; max-width: 100%; }
.short { width: 6rem; }
.pick { max-width: 100%; }
.obtn:disabled { opacity: 0.55; cursor: not-allowed; }
</style>
