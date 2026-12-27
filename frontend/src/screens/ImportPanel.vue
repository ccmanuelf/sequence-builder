<script setup lang="ts">
import type { HandoffRead, MaterialPlacement, SequenceContent, WorkPlacement } from '@/lib/api'
import type { StepRow } from '@/lib/steps'
import { IconFileImport } from '@tabler/icons-vue'
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import Field from '@/components/shared/Field.vue'
import { api, ApiError, KINDS } from '@/lib/api'
import { isImported, roundedUpForOrder, showMinutes } from '@/lib/steps'

// "Import from a calculator" (SPEC S7): pick a calculator's hand-off file, see what it holds, pick where each line
// lands, then save the sequence as the next version. The file names no product, so nothing lands until each line is
// placed: a work line as a new step of the kind picked, or as the new minutes of a step already imported from that
// calculator; a material line on a step, on a step this import makes, or on none; or either left out ("Not imported"),
// which the version's note names. Nothing is preselected. The backend reads the file, both to
// show it and again when it saves, so what is saved is the file's own figures (backend/app/handoff.py); a refusal is
// shown here in its words, which name the line.
const props = defineProps<{
  productKey: string
  basedOn: number
  next: number
  rows: StepRow[]
  // The editor's content as it stands, or the messages that stop it from being sent.
  build: () => { content: SequenceContent } | { messages: string[] }
}>()
const emit = defineEmits<{ imported: [version: number] }>()

const { t, locale } = useI18n()

const text = ref('')
const read = ref<HandoffRead | null>(null)
const work = ref<Record<number, string>>({})
const kinds = ref<Record<number, string>>({})
const materials = ref<Record<number, string>>({})
// The pickers that place every line at once; each line's own picker can then change it.
const everyWork = ref('')
const everyKind = ref('')
const everyMaterial = ref('')
const errors = ref<{ heading: string, messages: string[] } | null>(null)
const busy = ref(false)

const kindWord = (kind: string) => t(`products.kindWord.${kind}`)
const number = (value: number) => showMinutes(value, locale.value)

async function picked(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  read.value = null
  errors.value = null
  if (!file)
    return
  busy.value = true
  try {
    text.value = await file.text()
    read.value = await api.readHandoff(file)
    work.value = {}
    kinds.value = {}
    materials.value = {}
    everyWork.value = everyKind.value = everyMaterial.value = ''
  }
  catch (error) {
    errors.value = { heading: t('imports.refused'), messages: error instanceof ApiError ? error.messages : [t('products.unreachable')] }
  }
  finally {
    busy.value = false
  }
}

// The steps a work line may replace: those already imported from the same calculator.
const replaceable = computed(() => props.rows.filter(row => isImported(row)
  && row.calculator.startsWith(`${read.value?.calculator.name} `)))

// The new steps this import makes, by work line: a material line may belong to one of them.
const newSteps = computed(() => (read.value?.work_lines ?? []).filter(line => work.value[line.line] === 'new'))

function fillWork(value: string) {
  for (const line of read.value?.work_lines ?? [])
    work.value = { ...work.value, [line.line]: value }
}
function fillKinds(value: string) {
  for (const line of newSteps.value)
    kinds.value = { ...kinds.value, [line.line]: value }
}
function fillMaterials(value: string) {
  for (const line of read.value?.material_lines ?? [])
    materials.value = { ...materials.value, [line.line]: value }
}

watch(everyWork, value => value && fillWork(value))
watch(everyKind, value => value && fillKinds(value))
watch(everyMaterial, value => value && fillMaterials(value))

// What is sent: each line placed, as picked. A line left unpicked is not sent, and the backend names it.
function placements(): { work: WorkPlacement[], materials: MaterialPlacement[] } {
  const found = read.value!
  return {
    work: found.work_lines.flatMap((line): WorkPlacement[] => {
      const picked = work.value[line.line] ?? ''
      if (picked === 'skip')
        return [{ line: line.line, skip: true }]
      if (picked === 'new')
        return [{ line: line.line, new: { kind: kinds.value[line.line] ?? '' } }]
      return picked.startsWith('replace:') ? [{ line: line.line, replace: picked.slice(8) }] : []
    }),
    materials: found.material_lines.flatMap((line): MaterialPlacement[] => {
      const picked = materials.value[line.line] ?? ''
      if (picked === 'skip')
        return [{ line: line.line, skip: true }]
      if (picked === 'none')
        return [{ line: line.line, step: null }]
      if (picked.startsWith('step:'))
        return [{ line: line.line, step: picked.slice(5) }]
      return picked.startsWith('new:') ? [{ line: line.line, new_step_of: Number(picked.slice(4)) }] : []
    }),
  }
}

async function save() {
  if (!read.value || busy.value)
    return
  const built = props.build()
  if ('messages' in built) {
    errors.value = { heading: t('editor.notSent', { n: props.next }), messages: built.messages }
    return
  }
  busy.value = true
  errors.value = null
  try {
    const { work: placedWork, materials: placedMaterials } = placements()
    const saved = await api.saveImport(props.productKey, built.content, props.basedOn, text.value, placedWork, placedMaterials)
    emit('imported', saved.sequence.version)
  }
  catch (error) {
    errors.value = error instanceof ApiError
      ? { heading: t('editor.refused', { n: props.next }), messages: error.messages }
      : { heading: t('editor.notSent', { n: props.next }), messages: [t('products.unreachable')] }
  }
  finally {
    busy.value = false
  }
}
</script>

<template>
  <section aria-labelledby="import-heading" class="flex min-w-0 flex-col gap-3" data-testid="import-panel">
    <div>
      <h4 id="import-heading" class="mb-1 text-heading-compact">{{ t('imports.heading') }}</h4>
      <p class="text-subtle-foreground">{{ t('imports.help') }}</p>
    </div>
    <Field v-slot="{ id }" :label="t('imports.file')" class="min-w-0 max-w-full">
      <input :id="id" type="file" accept=".json,application/json" class="min-w-0 max-w-full" data-testid="import-file" :disabled="busy" @change="picked">
    </Field>

    <template v-if="read">
      <p data-testid="import-summary">
        {{ t('imports.summary', { name: read.calculator.name, version: read.calculator.version, order: read.order.name, quantity: number(read.order.quantity), unit: read.order.unit, work: read.work_lines.length, materials: read.material_lines.length }) }}
      </p>
      <ul v-if="read.flags.length" class="note list-disc ps-5" data-testid="import-flags" :aria-label="t('imports.flags')">
        <li v-for="flag in read.flags" :key="flag">{{ flag }}</li>
      </ul>

      <div v-if="read.work_lines.length" class="flex min-w-0 flex-col gap-2" data-testid="import-work">
        <h5 class="text-label">{{ t('imports.workLines') }}</h5>
        <p v-if="read.work_lines.some(line => line.allowance_included)" class="note" data-testid="allowance-included">{{ t('imports.allowanceIncluded') }}</p>
        <div class="flex flex-wrap gap-2">
          <Field v-slot="{ id }" :label="t('imports.everyWork')" class="min-w-0 max-w-full">
            <select :id="id" v-model="everyWork" class="pick">
              <option value="" disabled>{{ t('imports.pickLands') }}</option>
              <option value="new">{{ t('imports.newStep') }}</option>
            </select>
          </Field>
          <Field v-slot="{ id }" :label="t('imports.everyKind')" class="min-w-0 max-w-full">
            <select :id="id" v-model="everyKind" class="pick">
              <option value="" disabled>{{ t('editor.pickKind') }}</option>
              <option v-for="kind in KINDS" :key="kind" :value="kind">{{ kindWord(kind) }}</option>
            </select>
          </Field>
        </div>
        <!-- The table scrolls inside its own box on a narrow screen; the box is relative, so the visually hidden labels
             inside it stay inside it too. -->
        <div class="relative overflow-x-auto">
          <table class="text-left">
            <thead>
              <tr>
                <th scope="col">{{ t('imports.line') }}</th>
                <th scope="col">{{ t('products.operation') }}</th>
                <th scope="col" class="num">{{ t('imports.minutesPerPiece') }}</th>
                <th scope="col">{{ t('imports.source') }}</th>
                <th scope="col">{{ t('imports.lands') }}</th>
                <th scope="col">{{ t('products.kind') }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="line in read.work_lines" :key="line.line" :data-work-line="line.line">
                <td class="num">{{ line.line }}</td>
                <td>{{ line.step }} <span class="text-subtle-foreground">{{ t('imports.lineFrom', { area: line.area, resource: line.resource }) }}</span></td>
                <td class="num">{{ number(line.minutes_per_piece) }}</td>
                <td>{{ line.source }}</td>
                <td>
                  <label :for="`work-${line.line}`" class="sr-only">{{ t('imports.landsOf', { step: line.step }) }}</label>
                  <select :id="`work-${line.line}`" v-model="work[line.line]" class="pick" data-testid="work-lands">
                    <option :value="undefined" disabled>{{ t('imports.pickLands') }}</option>
                    <option value="new">{{ t('imports.newStep') }}</option>
                    <option v-for="row in replaceable" :key="row.op_id" :value="`replace:${row.op_id}`">
                      {{ t('imports.replace', { id: row.op_id, operation: row.operation }) }}
                    </option>
                    <option value="skip">{{ t('imports.notImported') }}</option>
                  </select>
                </td>
                <td>
                  <template v-if="work[line.line] === 'new'">
                    <label :for="`kind-${line.line}`" class="sr-only">{{ t('imports.kindOf', { step: line.step }) }}</label>
                    <select :id="`kind-${line.line}`" v-model="kinds[line.line]" class="pick" data-testid="work-kind">
                      <option :value="undefined" disabled>{{ t('editor.pickKind') }}</option>
                      <option v-for="kind in KINDS" :key="kind" :value="kind">{{ kindWord(kind) }}</option>
                    </select>
                  </template>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>

      <div v-if="read.material_lines.length" class="flex min-w-0 flex-col gap-2" data-testid="import-materials">
        <h5 class="text-label">{{ t('imports.materialLines') }}</h5>
        <Field v-slot="{ id }" :label="t('imports.everyMaterial')" class="min-w-0 max-w-full">
          <select :id="id" v-model="everyMaterial" class="pick">
            <option value="" disabled>{{ t('imports.pickBelongs') }}</option>
            <option value="none">{{ t('imports.noStep') }}</option>
            <option v-for="line in newSteps" :key="line.line" :value="`new:${line.line}`">{{ t('imports.newStepOf', { step: line.step, n: line.line }) }}</option>
            <option v-for="row in rows" :key="row.op_id" :value="`step:${row.op_id}`">{{ t('imports.stepOption', { id: row.op_id, operation: row.operation }) }}</option>
          </select>
        </Field>
        <div class="relative overflow-x-auto">
          <table class="text-left">
            <thead>
              <tr>
                <th scope="col">{{ t('imports.line') }}</th>
                <th scope="col">{{ t('materials.item') }}</th>
                <th scope="col" class="num">{{ t('materials.perPiece') }}</th>
                <th scope="col">{{ t('materials.unit') }}</th>
                <th scope="col">{{ t('imports.source') }}</th>
                <th scope="col">{{ t('imports.belongs') }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="line in read.material_lines" :key="line.line" :data-material-line="line.line">
                <td class="num">{{ line.line }}</td>
                <td>
                  {{ line.item }}
                  <span v-if="roundedUpForOrder({ unit: line.unit, calculator: read.calculator })" class="note block" data-testid="rounded-up">{{ t('materials.roundedUp') }}</span>
                </td>
                <td class="num">
                  {{ number(line.quantity_per_piece) }}
                  <span v-if="line.divided_by !== null" class="text-subtle-foreground" data-testid="divided">
                    {{ t('imports.divided', { quantity: number(line.quantity), pieces: number(line.divided_by) }) }}
                  </span>
                </td>
                <td>{{ line.unit }}</td>
                <td>{{ line.source }}</td>
                <td>
                  <label :for="`material-${line.line}`" class="sr-only">{{ t('imports.belongsOf', { item: line.item }) }}</label>
                  <select :id="`material-${line.line}`" v-model="materials[line.line]" class="pick" data-testid="material-belongs">
                    <option :value="undefined" disabled>{{ t('imports.pickBelongs') }}</option>
                    <option value="none">{{ t('imports.noStep') }}</option>
                    <option v-for="step in newSteps" :key="step.line" :value="`new:${step.line}`">{{ t('imports.newStepOf', { step: step.step, n: step.line }) }}</option>
                    <option v-for="row in rows" :key="row.op_id" :value="`step:${row.op_id}`">{{ t('imports.stepOption', { id: row.op_id, operation: row.operation }) }}</option>
                    <option value="skip">{{ t('imports.notImported') }}</option>
                  </select>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>

      <div>
        <button type="button" class="obtn" :disabled="busy" data-testid="import-save" @click="save">
          <IconFileImport class="ic" aria-hidden="true" />{{ t('imports.save', { n: next }) }}
        </button>
      </div>
    </template>

    <div role="alert" data-testid="import-errors">
      <template v-if="errors">
        <p class="font-semibold text-destructive">{{ errors.heading }}</p>
        <ul class="list-disc ps-5 text-destructive">
          <li v-for="message in errors.messages" :key="message">{{ message }}</li>
        </ul>
      </template>
    </div>
  </section>
</template>

<style scoped>
.obtn:disabled { opacity: 0.55; cursor: not-allowed; }
.note { color: var(--muted-foreground); }
.pick { min-height: 44px; border: 1px solid var(--input); border-radius: var(--radius-md); background: var(--card); color: var(--foreground); padding: 0 12px; max-width: 100%; }
th, td { padding: 6px 12px 6px 0; border-bottom: 1px solid var(--border); vertical-align: middle; }
th { font-weight: 600; color: var(--muted-foreground); }
</style>
