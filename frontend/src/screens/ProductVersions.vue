<script setup lang="ts">
import type { SequenceFile, VersionMinutes, VersionRow } from '@/lib/api'
import { IconArrowLeft, IconCircleCheck, IconDownload, IconMath, IconPencil, IconPhoto, IconScissors, IconVideo } from '@tabler/icons-vue'
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import StatusChip from '@/components/shared/StatusChip.vue'
import { api, ApiError, can } from '@/lib/api'
import { useSession } from '@/lib/session'
import { calculatorText, roundedUpForOrder, showExact, showMinutes } from '@/lib/steps'
import ExportLinks from '@/screens/ExportLinks.vue'
import MathView from '@/screens/MathView.vue'
import StepEditor from '@/screens/StepEditor.vue'
import StudyPanel from '@/screens/StudyPanel.vue'
import AnatomyPanel from '@/screens/AnatomyPanel.vue'
import TeardownPanel from '@/screens/TeardownPanel.vue'

// One product: its versions, newest first, and the one picked, read only, with its file to download. A saved version
// is never edited (SPEC AC1): the step editor opens on the version shown and saves the change as the next number,
// based on it, and the version just saved is shown. Its allowed minutes come from the backend, worked out from the
// stored basic minutes and allowances (SPEC AC4), and its math view is one tap away (SPEC S1). Its material list, from
// the calculator imports, shows under its steps. It exports as CSV, XLSX and PDF beside its file (ExportLinks). A
// draft is released from here, after a confirmation (SPEC D2): the front door then offers it, its steps unchanged. A
// step is timed by a Self-doc study from here too (StudyPanel, SPEC S4), whose approval saves the next version, and a
// sample's seams become draft steps by a table-mode teardown (TeardownPanel, SPEC S5), whose save does the same, as
// does the Anatomy reveal's parts map from product pictures (AnatomyPanel, SPEC S6).
const props = defineProps<{ productKey: string }>()
const emit = defineEmits<{ back: [] }>()

const { t, locale } = useI18n()

const versions = ref<VersionRow[]>([])
const shown = ref<SequenceFile | null>(null)
const minutesOf = ref<VersionMinutes | null>(null)
const mathOpen = ref(false)
const errors = ref<string[]>([])
const editing = ref(false)
// Who is using the app (App.vue reads it): a Reader opens and reviews; a Creator also edits and captures; a PowerUser
// also releases (SPEC D2). The backend refuses what a session may not do, whatever the page shows.
const session = useSession()
const mayEdit = computed(() => can(session.value, 'edit'))
const confirming = ref(false)
const releasing = ref(false)
const releasedNow = ref<number | null>(null)
const studyOpen = ref(false)
const teardownOpen = ref(false)
const anatomyOpen = ref(false)

const next = computed(() => (versions.value[0]?.version ?? 0) + 1)

// The same text the step editor shows for these minutes (showMinutes), so the two never disagree.
function minutes(value: number) {
  return showMinutes(value, locale.value)
}

function failed(error: unknown) {
  errors.value = error instanceof ApiError ? error.messages : [t('products.unreachable')]
}

// A step's figures from the backend, by id.
const figures = computed(() => new Map((minutesOf.value?.steps ?? []).map(step => [step.op_id, step])))
const bundleSteps = computed(() => (minutesOf.value?.steps ?? []).filter(step => step.time_basis === 'per_bundle'))
const exact = (value: string) => showExact(value, locale.value)

// Only a draft has the button, and only for a session that may release.
const canRelease = computed(() => shown.value?.sequence.status === 'draft' && can(session.value, 'release'))
// A newer version already released stays on the front door, which offers each product's newest release.
const newerRelease = computed(() => versions.value.find(row =>
  row.status === 'released' && row.version > (shown.value?.sequence.version ?? 0))?.version ?? null)

async function show(version: number) {
  try {
    const [file, answer] = await Promise.all([api.version(props.productKey, version), api.minutes(props.productKey, version)])
    shown.value = file
    minutesOf.value = answer
    errors.value = []
    confirming.value = false
    if (releasedNow.value !== version)
      releasedNow.value = null
  }
  catch (error) {
    failed(error)
  }
}

async function load(pick?: number) {
  try {
    versions.value = await api.versions(props.productKey)
    await show(pick ?? versions.value[0].version)
  }
  catch (error) {
    failed(error)
  }
}

async function saved(version: number) {
  editing.value = false
  await load(version)
}

async function release() {
  const version = shown.value?.sequence.version
  if (releasing.value || version === undefined)
    return
  releasing.value = true
  try {
    await api.release(props.productKey, version)
    releasedNow.value = version
    await load(version)
  }
  catch (error) {
    failed(error)
  }
  finally {
    releasing.value = false
    confirming.value = false
  }
}

// A study's approval saved the next version: it is shown, with the study panel still open on the approved study.
async function studySaved(version: number) {
  await load(version)
}

function startEditing() {
  confirming.value = false
  releasedNow.value = null
  editing.value = true
}

onMounted(() => load())
</script>

<template>
  <div class="shell-wrap flex flex-col gap-6 py-8">
    <div>
      <button type="button" class="obtn" @click="emit('back')">
        <IconArrowLeft class="ic" aria-hidden="true" />{{ t('products.back') }}
      </button>
    </div>
    <p v-if="errors.length" role="alert" class="text-destructive" data-testid="version-errors">{{ errors.join(' ') }}</p>

    <template v-if="shown">
      <h2 class="text-heading-3" data-testid="product-heading">{{ shown.sequence.product_name }}</h2>

      <section aria-labelledby="versions-heading">
        <h3 id="versions-heading" class="mb-2 text-heading-compact">{{ t('products.versions') }}</h3>
        <div class="seg flex-wrap" role="group" :aria-label="t('products.versions')">
          <button
            v-for="row in versions"
            :key="row.version"
            type="button"
            :aria-pressed="row.version === shown.sequence.version"
            :disabled="editing"
            @click="show(row.version)"
          >
            {{ t('products.versionN', { n: row.version }) }}
          </button>
        </div>
      </section>

      <section aria-labelledby="shown-heading" data-testid="shown-version">
        <h3 id="shown-heading" class="mb-1 text-heading-compact">
          {{ t('products.versionN', { n: shown.sequence.version }) }}
        </h3>
        <div class="mb-3 flex flex-wrap items-center gap-3">
          <StatusChip :tone="shown.sequence.status === 'released' ? 'success' : 'neutral'" :label="t(`products.statusWord.${shown.sequence.status}`)" />
          <span data-testid="based-on">{{ shown.sequence.based_on_version === null ? t('products.firstVersion') : t('products.basedOn', { n: shown.sequence.based_on_version }) }}</span>
          <span v-if="shown.sequence.note" data-testid="version-note">{{ shown.sequence.note }}</span>
        </div>
        <p v-if="minutesOf" class="mb-3" data-testid="allowances">
          {{ t('allowances.shown', { pf: exact(minutesOf.personal_fatigue_percent), md: exact(minutesOf.machine_delay_percent) }) }}
        </p>
        <div class="mb-3 flex flex-wrap gap-2">
          <button v-if="!editing && mayEdit" type="button" class="obtn" @click="startEditing">
            <IconPencil class="ic" aria-hidden="true" />{{ t('editor.open') }}
          </button>
          <button v-if="!editing && minutesOf" type="button" class="obtn" :aria-pressed="mathOpen" data-testid="math-button" @click="mathOpen = !mathOpen">
            <IconMath class="ic" aria-hidden="true" />{{ t('calc.seeTheMath') }}
          </button>
          <a class="obtn" :href="api.fileUrl(productKey, shown.sequence.version)" download>
            <IconDownload class="ic" aria-hidden="true" />{{ t('editor.download', { n: shown.sequence.version }) }}
          </a>
          <ExportLinks v-if="!editing" :product-key="productKey" :version="shown.sequence.version" />
          <button v-if="!editing && mayEdit" type="button" class="obtn" :aria-pressed="studyOpen" data-testid="study-button" @click="studyOpen = !studyOpen">
            <IconVideo class="ic" aria-hidden="true" />{{ t('study.open') }}
          </button>
          <button v-if="!editing && mayEdit" type="button" class="obtn" :aria-pressed="teardownOpen" data-testid="teardown-button" @click="teardownOpen = !teardownOpen">
            <IconScissors class="ic" aria-hidden="true" />{{ t('teardown.open') }}
          </button>
          <button v-if="!editing && mayEdit" type="button" class="obtn" :aria-pressed="anatomyOpen" data-testid="anatomy-button" @click="anatomyOpen = !anatomyOpen">
            <IconPhoto class="ic" aria-hidden="true" />{{ t('anatomy.open') }}
          </button>
          <button v-if="!editing && canRelease && !confirming" type="button" class="obtn" data-testid="release-button" @click="confirming = true">
            <IconCircleCheck class="ic" aria-hidden="true" />{{ t('products.release', { n: shown.sequence.version }) }}
          </button>
        </div>
        <!-- The release asks once, saying what the front door will show; a release can't be undone. -->
        <div v-if="!editing && canRelease && confirming" role="group" aria-labelledby="release-question" class="release mb-3" data-testid="release-confirm">
          <p id="release-question" class="mb-2">
            {{ newerRelease === null
              ? t('products.releaseConfirm', { n: shown.sequence.version })
              : t('products.releaseKeeps', { n: shown.sequence.version, m: newerRelease }) }}
          </p>
          <div class="flex flex-wrap gap-2">
            <button type="button" class="obtn" :disabled="releasing" data-testid="release-yes" @click="release">
              {{ t('products.releaseYes', { n: shown.sequence.version }) }}
            </button>
            <button type="button" class="obtn" :disabled="releasing" @click="confirming = false">
              {{ t('products.releaseNo') }}
            </button>
          </div>
        </div>
        <p v-if="releasedNow === shown.sequence.version && !editing" role="status" class="mb-3" data-testid="release-done">
          {{ newerRelease === null ? t('products.releasedNow', { n: shown.sequence.version }) : t('products.releasedKept', { n: shown.sequence.version, m: newerRelease }) }}
        </p>
        <StepEditor
          v-if="editing"
          :product-key="productKey"
          :opened="shown"
          :next="next"
          @saved="saved"
          @cancel="editing = false"
        />
        <template v-else>
        <div class="overflow-x-auto">
        <table class="w-full text-left" data-testid="step-table">
          <thead>
            <tr>
              <th scope="col" class="num">{{ t('products.step') }}</th>
              <th scope="col">{{ t('products.operation') }}</th>
              <th scope="col">{{ t('products.kind') }}</th>
              <th scope="col">{{ t('allowances.timeBasis') }}</th>
              <th scope="col" class="num">{{ t('products.basicMinutes') }}</th>
              <th scope="col" class="num">{{ t('allowances.machineRun') }}</th>
              <th scope="col" class="num">{{ t('allowances.allowed') }}</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="op in shown.operations" :key="op.op_id" :data-op="op.op_id">
              <td class="num">{{ op.step }}</td>
              <td>{{ op.operation }}</td>
              <td>{{ t(`products.kindWord.${op.kind}`) }}</td>
              <td>{{ t(`allowances.basisWord.${op.time_basis}`) }}</td>
              <td class="num">{{ minutes(op.basic_time_min) }}</td>
              <td class="num" data-col="machine-run">{{ typeof op.machine_run_min === 'number' ? minutes(op.machine_run_min) : '' }}</td>
              <td class="num" data-col="allowed">{{ figures.get(op.op_id) ? exact(figures.get(op.op_id)!.allowed_min) : '' }}</td>
            </tr>
          </tbody>
        </table>
        </div>
        <!-- The total per piece, with the steps whose time basis is per bundle apart: their minutes are not added in. -->
        <div v-if="minutesOf" class="mt-4 overflow-x-auto">
        <table class="text-left" data-testid="totals">
          <thead>
            <tr>
              <th scope="col"><span class="sr-only">{{ t('allowances.what') }}</span></th>
              <th scope="col" class="num">{{ t('products.basicMinutes') }}</th>
              <th scope="col" class="num">{{ t('allowances.allowed') }}</th>
            </tr>
          </thead>
          <tbody>
            <tr v-if="minutesOf.per_piece_total" data-total="per-piece">
              <th scope="row">{{ t('allowances.totalPerPiece') }}</th>
              <td class="num">{{ exact(minutesOf.per_piece_total.basic_min) }}</td>
              <td class="num">{{ exact(minutesOf.per_piece_total.allowed_min) }}</td>
            </tr>
            <tr v-for="step in bundleSteps" :key="step.op_id" :data-total="step.op_id">
              <th scope="row">{{ t('allowances.bundleStep', { id: step.op_id }) }}</th>
              <td class="num">{{ exact(step.basic_min) }}</td>
              <td class="num">{{ exact(step.allowed_min) }}</td>
            </tr>
          </tbody>
        </table>
        </div>
        <!-- The version's material list (SPEC S7): each line from a calculator import, with the step it belongs to. -->
        <section v-if="shown.materials?.length" aria-labelledby="materials-heading" class="mt-6" data-testid="material-list">
          <h4 id="materials-heading" class="mb-2 text-heading-compact">{{ t('materials.heading') }}</h4>
          <div class="relative overflow-x-auto">
            <table class="text-left">
              <thead>
                <tr>
                  <th scope="col">{{ t('materials.item') }}</th>
                  <th scope="col" class="num">{{ t('materials.perPiece') }}</th>
                  <th scope="col">{{ t('materials.unit') }}</th>
                  <th scope="col">{{ t('materials.step') }}</th>
                  <th scope="col">{{ t('materials.calculator') }}</th>
                  <th scope="col">{{ t('materials.source') }}</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="(line, i) in shown.materials" :key="i" :data-material="line.item">
                  <td>
                    {{ line.item }}
                    <span v-if="roundedUpForOrder(line)" class="block text-subtle-foreground" data-testid="rounded-up">{{ t('materials.roundedUp') }}</span>
                  </td>
                  <td class="num">{{ minutes(line.quantity_per_piece) }}</td>
                  <td>{{ line.unit }}</td>
                  <td>{{ line.op_id ?? t('materials.noStep') }}</td>
                  <td>{{ calculatorText(line.calculator) }}</td>
                  <td>{{ line.source }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </section>
        <MathView v-if="mathOpen && minutesOf" class="mt-6" :answer="minutesOf" :operations="shown.operations" />
        <StudyPanel
          v-if="studyOpen && mayEdit"
          class="mt-6"
          :product-key="productKey"
          :version="shown.sequence.version"
          :operations="shown.operations"
          :next="next"
          @saved="studySaved"
        />
        <TeardownPanel
          v-if="teardownOpen && mayEdit"
          class="mt-6"
          :product-key="productKey"
          :version="shown.sequence.version"
          :next="next"
          @saved="(_key, version) => studySaved(version)"
        />
        <AnatomyPanel
          v-if="anatomyOpen && mayEdit"
          class="mt-6"
          :product-key="productKey"
          :version="shown.sequence.version"
          :next="next"
          @saved="(_key, version) => studySaved(version)"
        />
        </template>
      </section>
    </template>
  </div>
</template>

<style scoped>
th, td { padding: 8px 12px 8px 0; border-bottom: 1px solid var(--border); vertical-align: middle; }
th { font-weight: 600; color: var(--muted-foreground); }
tbody th { color: var(--foreground); }
.obtn:disabled { opacity: 0.55; cursor: not-allowed; }
.release { border: 1px solid var(--border); border-radius: var(--radius-md); padding: 12px; overflow-wrap: anywhere; }
a.obtn { text-decoration: none; }
</style>
