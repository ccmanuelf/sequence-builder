<script setup lang="ts">
import type { Features, HandlingPick, Teardown, TeardownSeam } from '@/lib/api'
import type { SeamForm } from '@/lib/teardown'
import { IconCircleCheck, IconDeviceFloppy, IconPlus, IconX } from '@tabler/icons-vue'
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import DiscardConfirm from '@/components/capture/DiscardConfirm.vue'
import VideoCapture from '@/components/capture/VideoCapture.vue'
import { api, ApiError, can, DEFAULT_SETTINGS, keyFrom, LENGTH_UNITS } from '@/lib/api'
import { loadSession, useSession } from '@/lib/session'
import { nameIn } from '@/lib/lists'
import { showExact } from '@/lib/steps'
import { captureStill } from '@/lib/still'
import { sizeText } from '@/lib/study'
import { detailsOf, formOf, GUIDES, seamsWithoutStill, STOPS, withSeamMark } from '@/lib/teardown'

// The table-mode teardown (SPEC S5, AC6): a sample on the table, recorded with the phone's own camera, each seam
// measured before it is unpicked. Started from a version's view, or from the products screen for a new product (no
// `version`). The video is uploaded (kept on this install only, off in demo mode, SPEC D1) and each seam is marked on
// playback, keeping one still, through the Self-doc study's own capture (components/capture). For each seam the user
// types its name, phase, measured length and unit (no default unit), its RPM, stitch density, guide and stop, and
// picks the handling it adds from the GSD library or the starter library. The backend works out each seam's draft
// basic time, the GSD sewing formula plus the handling (backend/app/teardowns.py); the page shows its figures. The
// save adds each seam as a sewing step tagged derived, followed by a step for each starter handling step it adds, to the
// next version, or saves a new product's version 1, and deletes the video; the seams and stills stay. Where the version
// carries a parts map (AnatomyPanel, SPEC S6), a seam may name the part it corrects: the save replaces that part's
// estimated steps with the seam's.
const props = defineProps<{ productKey?: string, version?: number, next?: number }>()
const emit = defineEmits<{ saved: [key: string, version: number] }>()

const { t, locale } = useI18n()

const features = ref<Features | null>(null)
const session = useSession()
const teardowns = ref<Teardown[]>([])
const current = ref<Teardown | null>(null)
const forms = ref<Record<number, SeamForm>>({})
const errors = ref<string[]>([])
const busy = ref(false)
const newName = ref('')
const savedNow = ref<number | null>(null)
const discardedNow = ref<number | null>(null)
const gsdPick = ref<Record<number, string>>({})
const starterPick = ref<Record<number, string>>({})
// Bumped each time a still is taken, so its picture is fetched again.
const taken = ref(0)

const isNew = computed(() => props.version === undefined)
const newKey = computed(() => keyFrom(newName.value))
const open = computed(() => current.value?.status === 'open')
const maxSize = computed(() => sizeText(features.value?.max_video_bytes ?? 0))
const exact = (text: string) => showExact(text, locale.value)
const noStill = computed(() => current.value ? seamsWithoutStill(current.value.seams.length, current.value.stills) : [])
const canSave = computed(() => open.value && current.value!.complete && can(session.value, 'save_teardown') && !noStill.value.length)
const saveWhy = computed(() => {
  if (!open.value || !current.value!.complete || canSave.value)
    return null
  if (!can(session.value, 'save_teardown'))
    return t('teardown.saveOwner')
  return t('teardown.saveStills', { seams: noStill.value.join(', ') })
})
// The draft steps a saved teardown gave: each seam's sewing step and one per starter step it adds as handling.
const savedSteps = computed(() => (current.value?.seams ?? []).reduce((sum, seam) => sum + 1 + (seam.figures?.starter.length ?? 0), 0))
const saveLabel = computed(() => current.value?.version === null
  ? t('teardown.saveNew', { name: current.value.product_name })
  : t('teardown.save', { n: props.next }))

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

// Keeps the teardown the backend answered, and a form for each seam: what is kept, or what the user typed there and
// has not saved yet. `refresh` takes every seam's form (true), or one seam's, back to what is kept.
function keep(found: Teardown, refresh: boolean | number = false) {
  if (current.value?.id !== found.id)
    forms.value = {}
  current.value = found
  const kept: Record<number, SeamForm> = {}
  for (const seam of found.seams)
    kept[seam.n] = refresh !== true && refresh !== seam.n && forms.value[seam.n] ? forms.value[seam.n]! : formOf(seam)
  forms.value = kept
  const at = teardowns.value.findIndex(row => row.id === found.id)
  if (at === -1)
    teardowns.value = [found, ...teardowns.value]
  else
    teardowns.value.splice(at, 1, found)
}

const start = () => run(async () => {
  const key = isNew.value ? newKey.value : props.productKey!
  const start = isNew.value
    ? { product_name: newName.value.trim(), settings: { ...DEFAULT_SETTINGS } }
    : { version: props.version! }
  keep(await api.newTeardown(key, start))
  savedNow.value = null
  discardedNow.value = null
})

const upload = (file: File) => run(async () => {
  keep(await api.uploadTeardownVideo(current.value!.id, file))
})

// A seam marked at the video's current time, with its still, taken from the frame shown and numbered as the seam is.
const mark = (element: HTMLVideoElement) => run(async () => {
  const found = current.value!
  if (!withSeamMark(found.seams.map(seam => seam.mark), element.currentTime)) {
    errors.value = [t('teardown.notAfter')]
    return
  }
  const still = await captureStill(element)
  const marked = await api.markSeam(found.id, element.currentTime)
  keep(await api.putSeamStill(found.id, marked.seams.length, still))
  taken.value += 1
})

const undo = () => run(async () => {
  keep(await api.undoSeam(current.value!.id))
})

const fill = (n: number) => run(async () => {
  keep(await api.fillSeam(current.value!.id, n, detailsOf(forms.value[n]!)), n)
})

function addHandling(n: number, pick: HandlingPick) {
  if (pick.key)
    forms.value[n]!.handling = [...forms.value[n]!.handling, pick]
}

function removeHandling(n: number, at: number) {
  forms.value[n]!.handling = forms.value[n]!.handling.filter((_, i) => i !== at)
}

function handlingName(pick: HandlingPick) {
  if (pick.from === 'gsd_library')
    return t('teardown.gsdCode', { code: pick.key })
  const step = current.value?.starter_steps.find(row => row.key === pick.key)
  return step ? t('teardown.starterStep', { name: nameIn(step, locale.value) }) : pick.key
}

const save = () => run(async () => {
  const answer = await api.saveTeardown(current.value!.id, locale.value.startsWith('es') ? 'es' : 'en')
  keep(answer.teardown, true)
  savedNow.value = answer.version.sequence.version
  emit('saved', answer.version.sequence.key, answer.version.sequence.version)
})

const discard = () => run(async () => {
  const id = current.value!.id
  await api.discardTeardown(id)
  teardowns.value = teardowns.value.filter(row => row.id !== id)
  current.value = null
  discardedNow.value = id
})

function choose(row: Teardown) {
  keep(row, true)
  discardedNow.value = null
}

// A seam's field, named with its seam, so each field on the page has a name of its own.
const fieldName = (key: string, n: number) => `${t(key)}, ${t('teardown.seamN', { n })}`

const title = (row: Teardown) => row.version === null
  ? t('teardown.titleNew', { n: row.id, name: row.product_name })
  : t('teardown.title', { n: row.id, v: row.version })

// The seam's basic minutes as a sum of its named parts: the GSD minutes, then each starter step's.
function totalLine(seam: TeardownSeam) {
  const figures = seam.figures!
  const parts = [figures.gsd_basic_min!, ...figures.starter.map(item => item.basic_min)].map(part => `(${exact(part)})`)
  return t('teardown.totalLine', { parts: `(${parts.join(' + ')})`, basic: exact(figures.basic_min!) })
}

onMounted(() => run(async () => {
  const [found, listed] = await Promise.all([api.features(), isNew.value ? api.newProductTeardowns() : api.teardowns(props.productKey!)])
  features.value = found
  teardowns.value = listed
  try {
    await loadSession()
  }
  catch {
    // No session read, no save button; marking works as before.
  }
}))
</script>

<template>
  <section aria-labelledby="teardown-heading" class="teardown flex flex-col gap-4" data-testid="teardown-panel">
    <h4 id="teardown-heading" class="text-heading-compact">{{ t('teardown.heading') }}</h4>
    <p class="note">{{ t('teardown.lead') }}</p>
    <p v-if="errors.length" role="alert" class="text-destructive" data-testid="teardown-errors">{{ errors.join(' ') }}</p>

    <template v-if="features">
      <p v-if="!features.video_upload" data-testid="teardown-off">{{ t('teardown.off') }}</p>
      <div v-else-if="isNew" class="flex flex-wrap items-end gap-2">
        <label class="flex max-w-full min-w-0 flex-col gap-1">
          <span class="text-label">{{ t('teardown.newName') }}</span>
          <input v-model="newName" class="field" autocomplete="off" data-testid="teardown-name">
        </label>
        <button type="button" class="obtn" :disabled="busy || !newKey" data-testid="teardown-start" @click="start">
          {{ t('teardown.startNew') }}
        </button>
      </div>
      <div v-else>
        <button type="button" class="obtn" :disabled="busy" data-testid="teardown-start" @click="start">
          {{ t('teardown.start', { n: props.version }) }}
        </button>
      </div>
    </template>

    <p v-if="discardedNow !== null" role="status" data-testid="teardown-discarded">{{ t('teardown.discarded', { n: discardedNow }) }}</p>

    <div v-if="teardowns.length" class="relative overflow-x-auto">
      <table class="text-left" data-testid="teardown-list">
        <caption class="mb-1 text-left text-label">{{ isNew ? t('teardown.listNew') : t('teardown.list') }}</caption>
        <thead>
          <tr>
            <th scope="col">{{ t('teardown.number') }}</th>
            <th scope="col">{{ t('study.status') }}</th>
            <th scope="col"><span class="sr-only">{{ t('study.openColumn') }}</span></th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in teardowns" :key="row.id">
            <td>{{ title(row) }}</td>
            <td>{{ row.status === 'saved' ? t('teardown.savedAs', { n: row.saved_version }) : t('study.openStatus') }}</td>
            <td>
              <button type="button" class="obtn" :aria-pressed="current?.id === row.id" :disabled="busy" @click="choose(row)">
                {{ t('teardown.openTeardown', { n: row.id }) }}
              </button>
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <section v-if="current" :key="current.id" aria-labelledby="current-teardown" class="flex flex-col gap-4" data-testid="current-teardown">
      <h5 id="current-teardown" class="text-heading-compact">{{ title(current) }}</h5>
      <p v-if="current.status === 'saved'" role="status" data-testid="teardown-saved-status">
        {{ t('teardown.savedStatus', { n: current.saved_version }) }}
      </p>

      <VideoCapture
        prefix="teardown"
        :open="open"
        :has-video="current.video"
        :upload-on="features?.video_upload === true"
        :types="features?.video_types ?? []"
        :max-size="maxSize"
        :src="api.teardownVideoUrl(current.id)"
        :busy="busy"
        :can-mark="true"
        :can-undo="current.seams.length > 0"
        :mark-label="t('teardown.mark')"
        :undo-label="t('teardown.undo')"
        :player-label="t('teardown.player')"
        :status="t('teardown.marks', { n: current.seams.length })"
        @upload="upload"
        @mark="mark"
        @undo="undo"
      />

      <section
        v-for="seam in current.seams"
        :key="seam.n"
        :aria-labelledby="`seam-${seam.n}`"
        class="seam flex flex-col gap-3"
        :data-seam="seam.n"
      >
        <h6 :id="`seam-${seam.n}`" class="font-semibold">{{ t('teardown.seam', { n: seam.n, at: exact(String(seam.mark)) }) }}</h6>
        <img v-if="current.stills.includes(seam.n)" class="still" :src="api.seamStillUrl(current.id, seam.n, taken)" :alt="t('teardown.stillOf', { n: seam.n })">
        <div v-if="forms[seam.n]" class="flex flex-wrap items-end gap-3">
          <label class="flex max-w-full min-w-0 flex-col gap-1">
            <span class="text-label">{{ t('teardown.operation') }}</span>
            <input :aria-label="fieldName('teardown.operation', seam.n)" v-model="forms[seam.n]!.operation" class="field" autocomplete="off" :disabled="!open">
          </label>
          <label class="flex max-w-full min-w-0 flex-col gap-1">
            <span class="text-label">{{ t('teardown.phase') }}</span>
            <select :aria-label="fieldName('teardown.phase', seam.n)" v-model="forms[seam.n]!.phase" class="field" :disabled="!open">
              <option value="">{{ t('teardown.pick') }}</option>
              <option v-for="phase in current.phases" :key="phase.key" :value="phase.key">{{ nameIn(phase, locale) }}</option>
            </select>
          </label>
          <label class="flex max-w-full min-w-0 flex-col gap-1">
            <span class="text-label">{{ t('teardown.length') }}</span>
            <input :aria-label="fieldName('teardown.length', seam.n)" v-model="forms[seam.n]!.length" class="field short" inputmode="decimal" autocomplete="off" :disabled="!open">
          </label>
          <label class="flex max-w-full min-w-0 flex-col gap-1">
            <span class="text-label">{{ t('teardown.unit') }}</span>
            <select :aria-label="fieldName('teardown.unit', seam.n)" v-model="forms[seam.n]!.unit" class="field" :disabled="!open">
              <option value="">{{ t('teardown.pick') }}</option>
              <option v-for="unit in LENGTH_UNITS" :key="unit" :value="unit">{{ t(`teardown.unitWord.${unit}`) }}</option>
            </select>
          </label>
          <label class="flex max-w-full min-w-0 flex-col gap-1">
            <span class="text-label">{{ t('editor.rpm') }}</span>
            <input :aria-label="fieldName('editor.rpm', seam.n)" v-model="forms[seam.n]!.rpm" class="field short" inputmode="decimal" autocomplete="off" :disabled="!open">
          </label>
          <label class="flex max-w-full min-w-0 flex-col gap-1">
            <span class="text-label">{{ t('teardown.density') }}</span>
            <input :aria-label="fieldName('teardown.density', seam.n)" v-model="forms[seam.n]!.density" class="field short" inputmode="decimal" autocomplete="off" :disabled="!open">
          </label>
          <label class="flex max-w-full min-w-0 flex-col gap-1">
            <span class="text-label">{{ t('teardown.guide') }}</span>
            <select :aria-label="fieldName('teardown.guide', seam.n)" v-model="forms[seam.n]!.guide" class="field" :disabled="!open">
              <option value="">{{ t('teardown.pick') }}</option>
              <option v-for="letter in GUIDES" :key="letter" :value="letter">{{ t(`teardown.guideWord.${letter}`) }}</option>
            </select>
          </label>
          <label v-if="current.parts_map" class="flex max-w-full min-w-0 flex-col gap-1">
            <span class="text-label">{{ t('teardown.part', { n: current.parts_map.anatomy_id }) }}</span>
            <select :aria-label="fieldName('teardown.partShort', seam.n)" v-model="forms[seam.n]!.part" class="field" :disabled="!open">
              <option value="">{{ t('teardown.noPart') }}</option>
              <option v-for="part in current.parts_map.parts" :key="part.n" :value="String(part.n)">{{ t('teardown.partOption', { n: part.n, name: part.name }) }}</option>
            </select>
          </label>
          <label class="flex max-w-full min-w-0 flex-col gap-1">
            <span class="text-label">{{ t('teardown.stop') }}</span>
            <select :aria-label="fieldName('teardown.stop', seam.n)" v-model="forms[seam.n]!.stop" class="field" :disabled="!open">
              <option value="">{{ t('teardown.pick') }}</option>
              <option v-for="letter in STOPS" :key="letter" :value="letter">{{ t(`teardown.stopWord.${letter}`) }}</option>
            </select>
          </label>
        </div>

        <!-- The handling the seam adds: GSD library codes and starter steps, picked from their lists. -->
        <div v-if="forms[seam.n] && open" class="flex flex-wrap items-end gap-3">
          <label class="flex max-w-full min-w-0 flex-col gap-1">
            <span class="text-label">{{ t('teardown.gsdHandling') }}</span>
            <select :aria-label="fieldName('teardown.gsdHandling', seam.n)" v-model="gsdPick[seam.n]" class="field" :disabled="!current.gsd_library">
              <option value="">{{ current.gsd_library ? t('teardown.pick') : t('teardown.noLibrary') }}</option>
              <option v-for="entry in current.gsd_library?.codes ?? []" :key="entry.code" :value="entry.code">{{ entry.code }} · {{ entry.description }}</option>
            </select>
          </label>
          <button type="button" class="obtn" :disabled="busy || !gsdPick[seam.n]" @click="addHandling(seam.n, { from: 'gsd_library', key: gsdPick[seam.n]! })">
            <IconPlus class="ic" aria-hidden="true" />{{ t('teardown.addGsd', { n: seam.n }) }}
          </button>
          <label class="flex max-w-full min-w-0 flex-col gap-1">
            <span class="text-label">{{ t('teardown.starterHandling') }}</span>
            <select :aria-label="fieldName('teardown.starterHandling', seam.n)" v-model="starterPick[seam.n]" class="field">
              <option value="">{{ t('teardown.pick') }}</option>
              <option v-for="step in current.starter_steps" :key="step.key" :value="step.key">{{ nameIn(step, locale) }} · {{ exact(String(step.smv)) }}</option>
            </select>
          </label>
          <button type="button" class="obtn" :disabled="busy || !starterPick[seam.n]" @click="addHandling(seam.n, { from: 'starter', key: starterPick[seam.n]! })">
            <IconPlus class="ic" aria-hidden="true" />{{ t('teardown.addStarter', { n: seam.n }) }}
          </button>
        </div>
        <ul v-if="forms[seam.n]?.handling.length" class="flex flex-col gap-1" :aria-label="t('teardown.handlingOf', { n: seam.n })">
          <li v-for="(pick, at) in forms[seam.n]!.handling" :key="`${pick.from}-${pick.key}-${at}`" class="flex flex-wrap items-center gap-2">
            <span>{{ handlingName(pick) }}</span>
            <button v-if="open" type="button" class="obtn" :disabled="busy" @click="removeHandling(seam.n, at)">
              <IconX class="ic" aria-hidden="true" />{{ t('teardown.remove', { at: at + 1, name: handlingName(pick), n: seam.n }) }}
            </button>
          </li>
        </ul>
        <div v-if="open">
          <button type="button" class="obtn" :disabled="busy" :data-testid="`seam-save-${seam.n}`" @click="fill(seam.n)">
            <IconDeviceFloppy class="ic" aria-hidden="true" />{{ t('teardown.fill', { n: seam.n }) }}
          </button>
        </div>

        <!-- The seam's figures: the backend's, with every group bracketed. -->
        <template v-if="seam.figures">
          <p v-for="message in seam.figures.errors" :key="message" role="alert" class="text-destructive">{{ message }}</p>
          <div v-if="seam.figures.gsd" class="flex flex-col gap-1 math" :data-testid="`seam-figures-${seam.n}`">
            <p>{{ t('teardown.codesLine', { codes: seam.figures.codes }) }}</p>
            <template v-for="burst in seam.figures.gsd.bursts ?? []" :key="burst.code">
              <p>{{ t('teardown.mstLine', { density: exact(burst.stitches_per_length), rpm: exact(burst.rpm), mst: exact(burst.mst) }) }}</p>
              <p>{{ t('teardown.sewingLine', { mst: exact(burst.mst), length: exact(burst.length), guide: exact(burst.guide_factor), speed: exact(burst.speed.factor), sewing: exact(burst.sewing_term) }) }}</p>
              <p>{{ t('teardown.tmuLine', { sewing: exact(burst.sewing_term), start: exact(burst.start_stop_tmu), stop: exact(burst.stop_tmu), tmu: exact(burst.tmu) }) }}</p>
            </template>
            <p v-for="code in seam.figures.gsd.codes" :key="code.code">{{ t('teardown.codeLine', { code: code.code, tmu: exact(code.tmu) }) }}</p>
            <p>{{ t('teardown.gsdLine', { tmu: exact(seam.figures.gsd.tmu_sum), per: exact(seam.figures.gsd.minutes_per_tmu), basic: exact(seam.figures.gsd_basic_min!) }) }}</p>
            <p v-for="item in seam.figures.starter" :key="item.key">
              {{ t('teardown.starterLine', { name: nameIn(item, locale), smv: exact(item.smv), factor: exact(item.allowance_factor), basic: exact(item.basic_min) }) }}
            </p>
            <p class="font-semibold" :data-testid="`seam-basic-${seam.n}`">{{ totalLine(seam) }}</p>
          </div>
        </template>
      </section>

      <div v-if="open && current.seams.length" class="flex flex-col gap-2">
        <button v-if="canSave" type="button" class="obtn self-start" :disabled="busy" data-testid="teardown-save" @click="save">
          <IconCircleCheck class="ic" aria-hidden="true" />{{ saveLabel }}
        </button>
        <p v-else-if="saveWhy" role="status" data-testid="teardown-save-why">{{ saveWhy }}</p>
        <p v-else role="status" data-testid="teardown-save-why">{{ t('teardown.fillFirst') }}</p>
      </div>

      <!-- Discard: an open teardown removed with its video, seams and stills, after one question. -->
      <DiscardConfirm
        v-if="open"
        prefix="teardown"
        :busy="busy"
        :label="t('teardown.discard')"
        :question="t('teardown.discardConfirm', { n: current.id })"
        :yes="t('teardown.discardYes', { n: current.id })"
        :no="t('study.discardNo')"
        @confirm="discard"
      />
      <p v-if="savedNow !== null && current.status === 'saved'" role="status" data-testid="teardown-saved">
        {{ t('teardown.saved', { n: savedNow, steps: savedSteps, seams: current.seams.length }) }}
      </p>
    </section>
  </section>
</template>

<style scoped>
.teardown { border: 1px solid var(--border); border-radius: var(--radius-md); padding: 16px; overflow-wrap: anywhere; }
.seam { border-top: 1px solid var(--border); padding-top: 12px; }
th, td { padding: 6px 12px 6px 0; border-bottom: 1px solid var(--border); vertical-align: middle; }
th { font-weight: 600; color: var(--muted-foreground); }
.still { width: 160px; height: auto; border-radius: 4px; }
.math { font-variant-numeric: tabular-nums; }
.field { min-height: 44px; border: 1px solid var(--input); border-radius: var(--radius-md); background: var(--card); padding: 0 8px; max-width: 100%; }
.short { width: 8rem; }
.obtn:disabled { opacity: 0.55; cursor: not-allowed; }
</style>
