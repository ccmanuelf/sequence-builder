<script setup lang="ts">
import type { ColDef } from 'ag-grid-community'
import type { SequenceFile } from '@/lib/api'
import type { SelectEditorParams, SelectGroup } from '@/lib/selectEditor'
import type { StepRow } from '@/lib/steps'
import { IconArrowDown, IconArrowUp, IconDeviceFloppy, IconPlus, IconTrash, IconX } from '@tabler/icons-vue'
import { computed, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import DataGrid from '@/components/shared/DataGrid.vue'
import Field from '@/components/shared/Field.vue'
import { Input } from '@/components/ui/input'
import { editableColumn, numberColumn } from '@/design-system/grid-theme.js'
import { api, ApiError, KINDS, LENGTH_UNITS, PACE_LEVELS, PHASE_LISTS, SPEED_TERMS, TIME_BASES } from '@/lib/api'
import { SelectEditor } from '@/lib/selectEditor'
import { addStep, allowanceText, ambiguousSteps, buildContent, EDITOR_METHODS, isAmbiguous, isCoded, isGsd, isModapts, minutesCell, moveStep, removeStep, setCodesAnswer, setField, sewingOf, showExact, toRows, usedIds } from '@/lib/steps'
import LibraryPanel from '@/screens/LibraryPanel.vue'

// The steps of the version opened, in the starter's grid: add, change, reorder and remove them, then save the whole
// sequence as the next version, based on the version opened. The version opened is never changed (SPEC AC1). The
// backend's reader checks what is saved, and a refusal is shown here in its words, which name the step (SPEC S8).
// The version's two allowances and its pace level are changed here too, and saved with the steps as the next version:
// in solo mode the one user is Admin, who may change them. A step timed by a time system (SPEC S3) carries its codes;
// the backend works out their TMU and basic minutes, here as they are typed and again when the version is saved. A GSD
// step also carries its RPM, stitch density and length unit, and its sewing codes take the speed term picked beside the
// pace level (SPEC › Expectations), saved with the steps. A BasicMOST step's codes are one row of parameter letters and
// index values; a MODAPTS step's are MODAPTS codes, and its TMU cell shows their MODs.
const props = defineProps<{ productKey: string, opened: SequenceFile, next: number }>()
const emit = defineEmits<{ saved: [version: number], cancel: [] }>()

const { t, te, locale } = useI18n()

const rows = ref<StepRow[]>(toRows(props.opened.operations))
// Every id in the version opened and every id given out since, so no id is given twice while the editor is open.
const used = usedIds(props.opened.operations)
const selected = ref<string | null>(null)
const note = ref('')
const allowances = ref(allowanceText(props.opened.settings))
const paceLevel = ref(String(props.opened.settings.pace_level ?? PACE_LEVELS[0]))
const speedTerm = ref(String(props.opened.settings.speed_term ?? SPEED_TERMS[0]))
// The backend's refusal of a coded step's codes, by step: the step then shows no minutes.
const codeErrors = ref<Record<string, string[]>>({})
const saving = ref(false)
// A refusal: the heading says who refused (this page or the backend's file check), then each message.
const errors = ref<{ heading: string, messages: string[] } | null>(null)

// A phase's name: the sequence's own, where it lists the phase, else the built-in list's.
function phaseName(key: string) {
  return props.opened.phases.find(phase => phase.key === key)?.name
    ?? (te(`phase.${key}`) ? t(`phase.${key}`) : key)
}

function phaseGroups(): SelectGroup[] {
  const builtIn = new Set<string>(PHASE_LISTS.flatMap(list => [...list.phases]))
  const own = props.opened.phases.filter(phase => !builtIn.has(phase.key))
  return [
    ...(own.length ? [{ label: t('editor.thisSequence'), options: own.map(phase => ({ value: phase.key, label: phase.name })) }] : []),
    ...PHASE_LISTS.map(list => ({
      label: t(`phase.domain.${list.domain}`),
      options: list.phases.map(key => ({ value: key, label: phaseName(key) })),
    })),
  ]
}

// A step's codes, worked out by the backend at the pace level picked. Each step's latest request wins, so an answer
// that comes back after the codes changed again is dropped.
const asked = new Map<string, number>()
async function evaluate(opId: string) {
  const ticket = (asked.get(opId) ?? 0) + 1
  asked.set(opId, ticket)
  const row = rows.value.find(r => r.op_id === opId)
  const { [opId]: _dropped, ...others } = codeErrors.value
  if (!row || !isCoded(row.method)) {
    codeErrors.value = others
    return
  }
  try {
    const answer = await api.evaluateCodes(row.method, row.codes, paceLevel.value, speedTerm.value,
      isGsd(row.method) ? sewingOf(row) : null)
    if (asked.get(opId) === ticket) {
      rows.value = setCodesAnswer(rows.value, opId, answer)
      const { [opId]: _cleared, ...rest } = codeErrors.value
      codeErrors.value = rest
    }
  }
  catch (error) {
    if (asked.get(opId) === ticket) {
      rows.value = setCodesAnswer(rows.value, opId, null)
      codeErrors.value = { ...codeErrors.value, [opId]: error instanceof ApiError ? error.messages : [t('editor.codesUnreachable')] }
    }
  }
}

function evaluateAll() {
  for (const row of rows.value) {
    if (isCoded(row.method))
      void evaluate(row.op_id)
  }
}

watch([paceLevel, speedTerm], evaluateAll)
onMounted(evaluateAll)

// The steps whose codes were refused, in the order shown.
const refusedCodes = computed(() => rows.value.filter(row => codeErrors.value[row.op_id])
  .flatMap(row => codeErrors.value[row.op_id]!.map(message => `${row.op_id}: ${message}`)))

const methodWord = (method: unknown) => (typeof method !== 'string' || method === ''
  ? ''
  : te(`editor.methodWord.${method}`) ? t(`editor.methodWord.${method}`) : method)

const kindWord = (kind: unknown) => (typeof kind === 'string' && kind !== '' ? t(`products.kindWord.${kind}`) : '')

// Keys a native select uses while it is open stay with it, instead of moving the grid's focus.
const selectKeys = ['ArrowUp', 'ArrowDown', 'Home', 'End', ' ']
const keepSelectKeys = (params: { editing: boolean, event: KeyboardEvent }) => params.editing && selectKeys.includes(params.event.key)

const basisWord = (basis: unknown) => (typeof basis === 'string' && basis !== '' ? t(`allowances.basisWord.${basis}`) : '')
const unitWord = (unit: unknown) => (typeof unit === 'string' && unit !== '' ? t(`editor.unitWord.${unit}`) : '')
const headers = { phase: 'editor.phase', kind: 'products.kind', timeBasis: 'allowances.timeBasis', method: 'editor.method', lengthUnit: 'editor.lengthUnit' } as const

// A GSD step's own cells: its sewing inputs are typed only on a GSD step.
const onGsd = { editable: (p: { data?: StepRow }) => isGsd(p.data?.method), cellClassRules: { 'ds-editable': (p: { data?: StepRow }) => isGsd(p.data?.method) } }

function selectColumn(field: 'phase' | 'kind' | 'timeBasis' | 'method' | 'lengthUnit', params: SelectEditorParams, format: (value: unknown) => string): ColDef {
  return {
    field,
    headerName: t(headers[field]),
    sortable: false,
    ...editableColumn,
    cellEditor: SelectEditor,
    cellEditorParams: params,
    suppressKeyboardEvent: keepSelectKeys,
    valueFormatter: p => format(p.value),
  }
}

const columns = computed<ColDef[]>(() => [
  { field: 'step', headerName: t('products.step'), sortable: false, ...numberColumn(0) },
  { field: 'op_id', headerName: t('editor.id'), sortable: false },
  { field: 'operation', headerName: t('products.operation'), sortable: false, flex: 1, minWidth: 180, ...editableColumn },
  selectColumn('phase', {
    groups: phaseGroups,
    placeholder: () => t('products.pickPhase'),
    label: () => t('editor.phase'),
  }, value => (typeof value === 'string' && value !== '' ? phaseName(value) : '')),
  selectColumn('kind', {
    groups: () => [{ options: KINDS.map(kind => ({ value: kind, label: kindWord(kind) })) }],
    placeholder: () => t('editor.pickKind'),
    label: () => t('products.kind'),
  }, kindWord),
  { field: 'predecessors', headerName: t('editor.predecessors'), sortable: false, ...editableColumn },
  selectColumn('timeBasis', {
    groups: () => [{ options: TIME_BASES.map(basis => ({ value: basis, label: basisWord(basis) })) }],
    placeholder: () => t('allowances.timeBasis'),
    label: () => t('allowances.timeBasis'),
  }, basisWord),
  selectColumn('method', {
    groups: () => [{ options: EDITOR_METHODS.map(method => ({ value: method, label: methodWord(method) })) }],
    placeholder: () => t('editor.pickMethod'),
    label: () => t('editor.method'),
  }, methodWord),
  // A step's codes, only on a step timed by a time system.
  {
    field: 'codes',
    headerName: t('editor.codes'),
    sortable: false,
    editable: p => isCoded(p.data?.method),
    cellClassRules: { 'ds-editable': p => isCoded(p.data?.method) },
  },
  // The backend's TMU sum for the codes, or on a MODAPTS step its MODs; nothing typed.
  {
    field: 'tmu',
    headerName: t('editor.tmu'),
    sortable: false,
    type: 'rightAligned',
    valueFormatter: p => (isModapts(p.data?.method)
      ? (p.data?.mods ? t('editor.mods', { n: showExact(p.data.mods, locale.value) }) : '')
      : (p.value ? showExact(String(p.value), locale.value) : '')),
  },
  // A GSD step's sewing inputs: RPM, stitch density and its length unit, which has no default.
  { field: 'rpm', headerName: t('editor.rpm'), sortable: false, type: 'rightAligned', ...onGsd, valueFormatter: p => minutesCell(String(p.value ?? ''), locale.value), cellEditorParams: { useFormatter: true } },
  { field: 'density', headerName: t('editor.density'), sortable: false, type: 'rightAligned', ...onGsd, valueFormatter: p => minutesCell(String(p.value ?? ''), locale.value), cellEditorParams: { useFormatter: true } },
  {
    ...selectColumn('lengthUnit', {
      groups: () => [{ options: LENGTH_UNITS.map(unit => ({ value: unit, label: unitWord(unit) })) }],
      placeholder: () => t('editor.pickUnit'),
      label: () => t('editor.lengthUnit'),
    }, unitWord),
    ...onGsd,
  },
  minutesColumn('basic', 'products.basicMinutes'),
  // Unattended machine time, beside basic minutes. Blank means the step has none.
  minutesColumn('machineRun', 'allowances.machineRun'),
])

function minutesColumn(field: 'basic' | 'machineRun', header: string): ColDef {
  return {
    field,
    headerName: t(header),
    sortable: false,
    type: 'rightAligned',
    ...editableColumn,
    // Shown, and opened for editing, in the language on screen; "0.25" and "0,25" are both read when typed. AG Grid
    // keeps the cell's value when the text is left as the editor opened it, so a shown "1,125" is not retyped.
    valueFormatter: p => minutesCell(String(p.value ?? ''), locale.value),
    cellEditorParams: { useFormatter: true },
    // A coded step's basic minutes are its codes': they are shown, not typed.
    ...(field === 'basic'
      ? { editable: (p: { data?: StepRow }) => !isCoded(p.data?.method), cellClassRules: { 'ds-editable': (p: { data?: StepRow }) => !isCoded(p.data?.method) } }
      : {}),
  }
}

function edit(change: { id: string | number, field: string, value: unknown }) {
  rows.value = setField(rows.value, String(change.id), change.field, change.value)
  if (['codes', 'method', 'rpm', 'density', 'lengthUnit'].includes(change.field))
    void evaluate(String(change.id))
}

function add() {
  rows.value = addStep(rows.value, used)
  selected.value = rows.value.at(-1)!.op_id
}

function move(by: -1 | 1) {
  if (selected.value)
    rows.value = moveStep(rows.value, selected.value, by)
}

function remove() {
  if (!selected.value)
    return
  const { [selected.value]: _removed, ...others } = codeErrors.value
  codeErrors.value = others
  asked.set(selected.value, (asked.get(selected.value) ?? 0) + 1)
  rows.value = removeStep(rows.value, selected.value)
  selected.value = null
}

const place = computed(() => rows.value.findIndex(row => row.op_id === selected.value))

async function save() {
  if (saving.value || note.value.trim() === '')
    return
  // A comma that could be thousands or a decimal is refused here, before anything is sent.
  const ambiguous = [
    ...([['personalFatigue', 'allowances.personalFatigue'], ['machineDelay', 'allowances.machineDelay']] as const)
      .filter(([field]) => isAmbiguous(allowances.value[field]))
      .map(([field, label]) => ({ op_id: t(label), raw: allowances.value[field].trim() })),
    ...ambiguousSteps(rows.value),
  ]
  if (ambiguous.length) {
    errors.value = {
      heading: t('editor.notSent', { n: props.next }),
      messages: ambiguous.map(({ op_id, raw }) => t('editor.ambiguous', { step: op_id, raw })),
    }
    return
  }
  saving.value = true
  errors.value = null
  try {
    const saved = await api.saveVersion(props.productKey, buildContent(props.opened, rows.value, note.value, phaseName, allowances.value, paceLevel.value, speedTerm.value),
      props.opened.sequence.version)
    emit('saved', saved.sequence.version)
  }
  catch (error) {
    errors.value = error instanceof ApiError
      ? { heading: t('editor.refused', { n: props.next }), messages: error.messages }
      : { heading: t('editor.notSent', { n: props.next }), messages: [t('products.unreachable')] }
  }
  finally {
    saving.value = false
  }
}
</script>

<template>
  <section aria-labelledby="editor-heading" class="flex min-w-0 flex-col gap-3" data-testid="step-editor">
    <div>
      <h3 id="editor-heading" class="mb-1 text-heading-compact">{{ t('editor.heading', { n: opened.sequence.version }) }}</h3>
      <p class="text-subtle-foreground">{{ t('editor.help') }}</p>
    </div>
    <div class="flex flex-wrap gap-2" role="group" :aria-label="t('editor.tools')">
      <button type="button" class="obtn" @click="add">
        <IconPlus class="ic" aria-hidden="true" />{{ t('editor.add') }}
      </button>
      <button type="button" class="obtn" :disabled="place <= 0" @click="move(-1)">
        <IconArrowUp class="ic" aria-hidden="true" />{{ t('editor.moveUp') }}
      </button>
      <button type="button" class="obtn" :disabled="place < 0 || place === rows.length - 1" @click="move(1)">
        <IconArrowDown class="ic" aria-hidden="true" />{{ t('editor.moveDown') }}
      </button>
      <button type="button" class="obtn" :disabled="place < 0" @click="remove">
        <IconTrash class="ic" aria-hidden="true" />{{ t('editor.remove') }}
      </button>
    </div>
    <!-- Every column is drawn, also the ones scrolled out of view, so each cell can be reached to edit (the grid has
         a dozen columns, wider than many screens, and a few rows). -->
    <div class="min-w-0" data-testid="step-grid">
      <DataGrid :rows="rows" :columns="columns" row-id="op_id" :selected-id="selected" :suppress-column-virtualisation="true" @select="id => selected = id === null ? null : String(id)" @cell-edit="edit" />
    </div>

    <div role="alert" data-testid="codes-errors">
      <template v-if="refusedCodes.length">
        <p class="font-semibold text-destructive">{{ t('editor.codesHeading') }}</p>
        <ul class="list-disc ps-5 text-destructive">
          <li v-for="message in refusedCodes" :key="message">{{ message }}</li>
        </ul>
      </template>
    </div>

    <fieldset class="flex max-w-2xl flex-col gap-3" data-testid="allowance-fields">
      <legend class="mb-1 text-heading-compact">{{ t('allowances.heading') }}</legend>
      <p class="text-subtle-foreground">{{ t('allowances.help') }}</p>
      <div class="grid gap-4 sm:grid-cols-2">
        <Field v-slot="{ id }" :label="t('allowances.personalFatigue')">
          <Input :id="id" v-model="allowances.personalFatigue" inputmode="decimal" autocomplete="off" />
        </Field>
        <Field v-slot="{ id }" :label="t('allowances.machineDelay')">
          <Input :id="id" v-model="allowances.machineDelay" inputmode="decimal" autocomplete="off" />
        </Field>
      </div>
    </fieldset>

    <div class="flex max-w-2xl flex-col gap-1" data-testid="pace-field">
      <Field v-slot="{ id }" :label="t('editor.paceLevel')">
        <select :id="id" v-model="paceLevel" class="pick">
          <option v-for="level in PACE_LEVELS" :key="level" :value="level">{{ t(`editor.paceWord.${level}`) }}</option>
        </select>
      </Field>
      <p class="text-subtle-foreground">{{ t('editor.paceHelp') }}</p>
    </div>

    <div class="flex max-w-2xl flex-col gap-1" data-testid="speed-field">
      <Field v-slot="{ id }" :label="t('editor.speedTerm')">
        <select :id="id" v-model="speedTerm" class="pick">
          <option v-for="term in SPEED_TERMS" :key="term" :value="term">{{ t(`editor.speedWord.${term}`) }}</option>
        </select>
      </Field>
      <p class="text-subtle-foreground">{{ t('editor.speedHelp') }}</p>
    </div>

    <LibraryPanel @loaded="evaluateAll" />

    <div role="alert" data-testid="editor-errors">
      <template v-if="errors">
        <p class="font-semibold text-destructive">{{ errors.heading }}</p>
        <ul class="list-disc ps-5 text-destructive">
          <li v-for="message in errors.messages" :key="message">{{ message }}</li>
        </ul>
      </template>
    </div>

    <form class="flex max-w-2xl flex-col gap-3" @submit.prevent="save">
      <p class="text-subtle-foreground">{{ t('products.nextHelp', { shown: opened.sequence.version, n: next }) }}</p>
      <Field v-slot="{ id }" :label="t('products.note')">
        <Input :id="id" v-model="note" autocomplete="off" />
      </Field>
      <div class="flex flex-wrap gap-2">
        <button type="submit" class="obtn" :disabled="note.trim() === '' || saving">
          <IconDeviceFloppy class="ic" aria-hidden="true" />{{ t('products.saveNext', { n: next }) }}
        </button>
        <button type="button" class="obtn" @click="emit('cancel')">
          <IconX class="ic" aria-hidden="true" />{{ t('editor.cancel') }}
        </button>
      </div>
    </form>
  </section>
</template>

<style scoped>
.obtn:disabled { opacity: 0.55; cursor: not-allowed; }
.pick { min-height: 44px; border: 1px solid var(--input); border-radius: var(--radius-md); background: var(--card); color: var(--foreground); padding: 0 12px; max-width: 100%; }
/* The select editor is made by the grid, outside this template, so it is styled through :deep. */
:deep(.grid-select) { width: 100%; height: 100%; border: 1px solid var(--input); border-radius: var(--radius-sm); background: var(--card); color: var(--foreground); padding: 0 8px; }
</style>
