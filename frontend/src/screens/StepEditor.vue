<script setup lang="ts">
import type { ColDef } from 'ag-grid-community'
import type { SequenceFile } from '@/lib/api'
import type { SelectEditorParams, SelectGroup } from '@/lib/selectEditor'
import type { StepRow } from '@/lib/steps'
import { IconArrowDown, IconArrowUp, IconDeviceFloppy, IconPlus, IconTrash, IconX } from '@tabler/icons-vue'
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import DataGrid from '@/components/shared/DataGrid.vue'
import Field from '@/components/shared/Field.vue'
import { Input } from '@/components/ui/input'
import { editableColumn, numberColumn } from '@/design-system/grid-theme.js'
import { api, ApiError, KINDS, PHASE_LISTS, TIME_BASES } from '@/lib/api'
import { SelectEditor } from '@/lib/selectEditor'
import { addStep, allowanceText, ambiguousSteps, buildContent, isAmbiguous, minutesCell, moveStep, removeStep, setField, toRows, usedIds } from '@/lib/steps'

// The steps of the version opened, in the starter's grid: add, change, reorder and remove them, then save the whole
// sequence as the next version, based on the version opened. The version opened is never changed (SPEC AC1). The
// backend's reader checks what is saved, and a refusal is shown here in its words, which name the step (SPEC S8).
// The version's two allowances are changed here too, and saved with the steps as the next version: in solo mode the
// one user is Admin, who may change them.
const props = defineProps<{ productKey: string, opened: SequenceFile, next: number }>()
const emit = defineEmits<{ saved: [version: number], cancel: [] }>()

const { t, te, locale } = useI18n()

const rows = ref<StepRow[]>(toRows(props.opened.operations))
// Every id in the version opened and every id given out since, so no id is given twice while the editor is open.
const used = usedIds(props.opened.operations)
const selected = ref<string | null>(null)
const note = ref('')
const allowances = ref(allowanceText(props.opened.settings))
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

const kindWord = (kind: unknown) => (typeof kind === 'string' && kind !== '' ? t(`products.kindWord.${kind}`) : '')

// Keys a native select uses while it is open stay with it, instead of moving the grid's focus.
const selectKeys = ['ArrowUp', 'ArrowDown', 'Home', 'End', ' ']
const keepSelectKeys = (params: { editing: boolean, event: KeyboardEvent }) => params.editing && selectKeys.includes(params.event.key)

const basisWord = (basis: unknown) => (typeof basis === 'string' && basis !== '' ? t(`allowances.basisWord.${basis}`) : '')
const headers = { phase: 'editor.phase', kind: 'products.kind', timeBasis: 'allowances.timeBasis' } as const

function selectColumn(field: 'phase' | 'kind' | 'timeBasis', params: SelectEditorParams, format: (value: unknown) => string): ColDef {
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
  }
}

function edit(change: { id: string | number, field: string, value: unknown }) {
  rows.value = setField(rows.value, String(change.id), change.field, change.value)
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
    const saved = await api.saveVersion(props.productKey, buildContent(props.opened, rows.value, note.value, phaseName, allowances.value),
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
    <div class="min-w-0" data-testid="step-grid">
      <DataGrid :rows="rows" :columns="columns" row-id="op_id" :selected-id="selected" @select="id => selected = id === null ? null : String(id)" @cell-edit="edit" />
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
/* The select editor is made by the grid, outside this template, so it is styled through :deep. */
:deep(.grid-select) { width: 100%; height: 100%; border: 1px solid var(--input); border-radius: var(--radius-sm); background: var(--card); color: var(--foreground); padding: 0 8px; }
</style>
