<script setup lang="ts">
import type { FieldKey, OrderLine, Result } from './calculator'
import type { Role } from '@/composables/useRole'
import type { PasteField, PasteProblem } from '@/lib/paste'
import { PhPants } from '@phosphor-icons/vue'
import {
  IconClipboardList,
  IconClipboardText,
  IconClockExclamation,
  IconClockHour4,
  IconCopy,
  IconEraser,
  IconLock,
  IconMathFunction,
  IconMinus,
  IconPlus,
  IconSettings,
  IconShirt,
  IconX,
} from '@tabler/icons-vue'
import { computed, nextTick, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import AnswerCard from '@/components/calc/AnswerCard.vue'
import CalcLayout from '@/components/calc/CalcLayout.vue'
import FallbackIcon from '@/components/calc/FallbackIcon.vue'
import FormulaLine from '@/components/calc/FormulaLine.vue'
import GuideHint from '@/components/calc/GuideHint.vue'
import GuideSwitch from '@/components/calc/GuideSwitch.vue'
import MathStep from '@/components/calc/MathStep.vue'
import RoleSwitch from '@/components/calc/RoleSwitch.vue'
import SampleNote from '@/components/calc/SampleNote.vue'
import TickBar from '@/components/calc/TickBar.vue'
import { useGuide } from '@/composables/useGuide'
import { canSeeCosts, useRole } from '@/composables/useRole'
import { motionAllowed } from '@/composables/useMotion'
import { useUndoNote } from '@/composables/useUndoNote'
import { isRowPaste, readRows } from '@/lib/paste'
import { blankLine, calculate, defaultSettings, fieldKeys, fieldProblem, isBlank, isComplete, sampleLines } from './calculator'

const { t, locale } = useI18n()
const guide = useGuide('web-starter.calculator')
const { role } = useRole('poweruser')
const shownRoles: Role[] = ['creator', 'poweruser']
const undoNote = useUndoNote()

let next = 1
const withId = (line: Omit<OrderLine, 'id'>): OrderLine => ({ id: next++, ...line })
const lines = ref<OrderLine[]>(sampleLines.map(withId))
const sample = ref(true)
const touched = ref(new Set<string>())
const pasteProblems = ref<Record<string, PasteProblem>>({})
const horizon = ref(2)
const settings = defaultSettings

const fieldId = (line: OrderLine, key: FieldKey) => `calc-${line.id}-${key}`
const fieldKind: Record<FieldKey, 'text' | 'number'> = { item: 'text', quantity: 'number', minutes: 'number' }

// The answer.
const names = computed(() => ({
  pieces: t('calcSample.names.pieces'),
  quantity: (n: number) => t('calcSample.names.quantity', { n }),
  minutesPerPiece: (n: number) => t('calcSample.names.minutesPerPiece', { n }),
  lineMinutes: (n: number) => t('calcSample.names.lineMinutes', { n }),
  orderMinutes: t('calcSample.names.orderMinutes'),
  shiftHours: t('calcSample.names.shiftHours'),
  operators: t('calcSample.names.operators'),
  efficiency: t('calcSample.names.efficiency'),
  minutesPerHour: t('calcSample.names.minutesPerHour'),
  teamHours: t('calcSample.names.teamHours'),
  shifts: t('calcSample.names.shifts'),
  hours: t('calcSample.names.hours'),
  horizon: t('calcSample.names.horizon'),
  pastHorizon: t('calcSample.names.pastHorizon'),
  rate: t('calcSample.names.rate'),
  laborCost: t('calcSample.names.laborCost'),
  costPerPiece: t('calcSample.names.costPerPiece'),
}))
const words = computed(() => ({ roundUp: t('calc.words.roundUp'), larger: t('calc.words.larger'), smaller: t('calc.words.smaller') }))
const result = computed<Result | null>(() => calculate(lines.value, settings, horizon.value, names.value, words.value))

// Numbers as written in the United States and in Mexico: a decimal point, a comma between thousands.
const intlLocale = computed(() => (locale.value === 'es' ? 'es-MX' : 'en-US'))
const number = (value: number, decimals: number) =>
  new Intl.NumberFormat(intlLocale.value, { minimumFractionDigits: decimals, maximumFractionDigits: decimals }).format(value)
const whole = (value: number) => new Intl.NumberFormat(intlLocale.value, { maximumFractionDigits: 0 }).format(value)

const answer = computed(() => (result.value ? number(result.value.hours, 1) : null))
const second = computed(() => {
  const r = result.value
  if (!r)
    return ''
  const line = r.shifts <= 1
    ? t('calcSample.shareOfShift', { share: number(r.shifts, 2), hours: settings.shiftHours })
    : t('calcSample.shifts', { shifts: number(r.shifts, 2), hours: settings.shiftHours })
  // A minimum stays a minimum on every line derived from it.
  return r.atLeast ? t('calcSample.atLeastLine', { line }) : line
})
const over = computed(() => (result.value?.overHours ?? 0) > 0)
const overText = computed(() => {
  const r = result.value
  if (!r || !over.value)
    return ''
  const extra = Math.ceil(r.overHours / settings.shiftHours - 1e-9)
  return r.atLeast
    ? t('calcSample.overAtLeast', { hours: number(r.overHours, 1) })
    : t('calcSample.over', { hours: number(r.overHours, 1), extra }, extra)
})

// The guide: the next field to fill, or, on the sample, how to make the order your own.
const nextField = computed<{ line: OrderLine, key: FieldKey } | null>(() => {
  for (const line of lines.value) {
    if (isBlank(line))
      return { line, key: 'item' }
    const key = fieldKeys.find(k => fieldProblem(line, k))
    if (key)
      return { line, key }
  }
  return null
})
const hint = computed(() => {
  if (sample.value)
    return t('calcSample.guide.sample')
  const field = nextField.value
  if (!field)
    return t('calcSample.guide.done')
  return t(`calcSample.guide.${field.key}`, { n: lines.value.indexOf(field.line) + 1 })
})
// A field can be both the guide's next one and in error (a flagged paste): a screen reader reads both lines.
function describedBy(line: OrderLine, key: FieldKey) {
  const ids = [isNext(line, key) ? 'calc-guide' : '', message(line, key) ? `${fieldId(line, key)}-msg` : ''].filter(Boolean)
  return ids.length ? ids.join(' ') : undefined
}
const isNext = (line: OrderLine, key: FieldKey) =>
  guide.isOn.value && !sample.value && nextField.value?.line.id === line.id && nextField.value.key === key

function message(line: OrderLine, key: FieldKey): string {
  const pasted = pasteProblems.value[fieldId(line, key)]
  if (pasted)
    return t(`calc.paste.${pasted.code}`, { raw: pasted.raw })
  if (!touched.value.has(fieldId(line, key)) || isBlank(line))
    return ''
  const problem = fieldProblem(line, key)
  return problem ? t(`calcSample.problem.${problem}`) : ''
}

// Edits. Any change, one value included, makes the order the user's own (the sample note's rule).
function edited() {
  sample.value = false
  undoNote.edited()
}
function markTouched(line: OrderLine, key: FieldKey) {
  touched.value.add(fieldId(line, key))
}
function setField(line: OrderLine, key: FieldKey, raw: string) {
  delete pasteProblems.value[fieldId(line, key)]
  if (key === 'item')
    line.item = raw
  else
    line[key] = raw.trim() === '' ? '' : Number(raw)
  touched.value.add(fieldId(line, key))
  edited()
}

const snapshot = () => ({ lines: lines.value.map(line => ({ ...line })), sample: sample.value, problems: { ...pasteProblems.value } })
type Snapshot = ReturnType<typeof snapshot>
function restore(saved: Snapshot, focusIndex = 0) {
  lines.value = saved.lines
  sample.value = saved.sample
  pasteProblems.value = saved.problems
  focusLine(focusIndex)
}

async function focusLine(index: number, key: FieldKey = 'item') {
  await nextTick()
  const line = lines.value[Math.max(0, Math.min(index, lines.value.length - 1))]
  if (line)
    document.getElementById(fieldId(line, key))?.focus()
}

async function addLine() {
  lines.value.push(withId(blankLine()))
  edited()
  await focusLine(lines.value.length - 1)
}

function duplicateLine(index: number) {
  const source = lines.value[index]
  lines.value.splice(index + 1, 0, withId({ item: source.item, quantity: source.quantity, minutes: source.minutes }))
  edited()
  focusLine(index + 1)
}

function removeLine(index: number) {
  const saved = snapshot()
  lines.value.splice(index, 1)
  if (!lines.value.length)
    lines.value.push(withId(blankLine()))
  edited()
  undoNote.show({
    text: t('calcSample.removed', { n: index + 1 }),
    undoLabel: t('calcSample.undoRemove', { n: index + 1 }),
    undo: () => restore(saved, index),
    after: () => focusLine(index),
  })
}

function loadSample() {
  const saved = snapshot()
  const hadOwn = !sample.value && !lines.value.every(isBlank)
  lines.value = sampleLines.map(withId)
  sample.value = true
  pasteProblems.value = {}
  touched.value = new Set()
  if (hadOwn) {
    undoNote.show({
      text: t('calcSample.sampleLoaded'),
      undoLabel: t('calcSample.undoSample'),
      undo: () => restore(saved),
      dropOnEdit: true,
    })
  }
}

// Clearing the user's own order asks first, in the bar itself (Manuel, 2026-12-19, as in the approved mock): "Keep
// editing" takes the focus, so Enter or a second click never clears by accident. Escape, Keep editing or moving the
// focus away closes the question; the Undo note still follows a clear.
const asking = ref(false)
const clearButton = ref<HTMLButtonElement | null>(null)
const keepButton = ref<HTMLButtonElement | null>(null)
async function askClear() {
  asking.value = true
  await nextTick()
  keepButton.value?.focus()
}
async function keepEditing() {
  asking.value = false
  await nextTick()
  clearButton.value?.focus()
}
function confirmClear() {
  asking.value = false
  startOwn()
}
function questionLeft(event: FocusEvent) {
  const box = (event.currentTarget as HTMLElement)
  if (!box.contains(event.relatedTarget as Node | null))
    asking.value = false
}

function startOwn() {
  const saved = snapshot()
  lines.value = [withId(blankLine())]
  touched.value = new Set()
  pasteProblems.value = {}
  const wasSample = sample.value
  sample.value = false
  if (!wasSample) {
    undoNote.show({
      text: t('calcSample.cleared'),
      undoLabel: t('calcSample.undoClear'),
      undo: () => restore(saved),
      dropOnEdit: true,
    })
  }
  focusLine(0)
}

// Paste rows from a spreadsheet, from the field the cursor is in, or by a header row's column names.
const pasteFields = computed<PasteField[]>(() => [
  { key: 'item', kind: 'text', names: ['item', 'style', 'product', t('calcSample.fields.item').toLowerCase()] },
  { key: 'quantity', kind: 'number', names: ['quantity', 'qty', 'pieces', 'pcs', t('calcSample.fields.quantity').toLowerCase()] },
  { key: 'minutes', kind: 'number', decimals: true, names: ['minutes per piece', 'min per piece', 'minutes', 'min', t('calcSample.fields.minutes').toLowerCase()] },
])

function onPaste(event: ClipboardEvent) {
  const target = event.target as HTMLInputElement
  const key = target.dataset.key as FieldKey | undefined
  const text = event.clipboardData?.getData('text') ?? ''
  if (!key || !isRowPaste(text))
    return
  event.preventDefault()
  const pasted = readRows(text, pasteFields.value, key)
  if (!pasted.rows.length)
    return
  const saved = snapshot()
  const start = lines.value.findIndex(line => fieldId(line, key) === target.id)
  let filled = 0
  let flagged = 0
  pasted.rows.forEach((row, i) => {
    const at = start + i
    if (at >= lines.value.length)
      lines.value.push(withId(blankLine()))
    const line = lines.value[at]
    for (const [k, value] of Object.entries(row.values) as [FieldKey, string | number][]) {
      if (k === 'item')
        line.item = String(value)
      else
        line[k] = value === '' ? '' : Number(value)
      delete pasteProblems.value[fieldId(line, k)]
      touched.value.add(fieldId(line, k))
      if (value !== '')
        filled++
    }
    for (const [k, problem] of Object.entries(row.problems) as [FieldKey, PasteProblem][]) {
      if (k === 'item')
        line.item = ''
      else
        line[k] = ''
      pasteProblems.value[fieldId(line, k)] = problem
      flagged++
    }
  })
  edited()
  const first = start + 1
  const last = start + pasted.rows.length
  undoNote.show({
    text: [
      t('calcSample.pasted', { rows: pasted.rows.length, first, last, filled }, pasted.rows.length),
      flagged ? t('calcSample.pastedFlagged', { count: flagged }, flagged) : '',
      pasted.extraCells ? t('calcSample.pastedExtra', { count: pasted.extraCells }, pasted.extraCells) : '',
    ].filter(Boolean).join(' '),
    undoLabel: t('calcSample.undoPaste'),
    undo: () => restore(saved, start),
    keepFocus: true,
    dropOnEdit: true,
  })
}

// Enter on the last field of the last line adds a line.
function onEnter(event: KeyboardEvent, index: number, key: FieldKey) {
  if (event.isComposing || key !== fieldKeys.at(-1) || index !== lines.value.length - 1)
    return
  event.preventDefault()
  addLine()
}

function setHorizon(step: number) {
  horizon.value = Math.min(5, Math.max(1, horizon.value + step))
}

const showCosts = computed(() => canSeeCosts(role.value))
const lineNumber = (line: OrderLine) => lines.value.indexOf(line) + 1
const lineDone = (line: OrderLine) => isComplete(line)
// An icon beside a line's item, when the item names a garment the icon sets draw. Tabler first; Tabler has no
// trousers, so that one is Phosphor's, through FallbackIcon (rule 18).
const lineIcon = (line: OrderLine) => (/shirt|camisa/i.test(line.item) ? 'shirt' : /trouser|pant|pantal/i.test(line.item) ? 'pants' : null)

function seeTheMath() {
  const target = document.getElementById('calc-math')
  target?.scrollIntoView({ behavior: motionAllowed() ? 'smooth' : 'auto', block: 'start' })
  document.getElementById('calc-math-heading')?.focus({ preventScroll: true })
}
</script>

<template>
  <div class="@container">
    <div class="shell-wrap gbar">
      <GuideSwitch :on="guide.isOn.value" @toggle="guide.toggle" />
      <button v-if="sample" type="button" class="obtn" data-testid="start-own" @click="startOwn">
        <IconEraser class="ic" aria-hidden="true" />{{ t('calcSample.startOwn') }}
      </button>
      <template v-else>
        <button type="button" class="obtn" data-testid="load-sample" @click="loadSample">
          <IconClipboardText class="ic" aria-hidden="true" />{{ t('calcSample.loadSample') }}
        </button>
        <button v-if="!lines.every(isBlank) && !asking" ref="clearButton" type="button" class="obtn" data-testid="clear-order" @click="askClear">
          <IconEraser class="ic" aria-hidden="true" />{{ t('calcSample.clearOrder') }}
        </button>
        <span
          v-if="asking"
          class="conf"
          role="alertdialog"
          aria-labelledby="calc-clear-question"
          data-testid="clear-question"
          @focusout="questionLeft"
          @keydown.escape="keepEditing"
        >
          <span id="calc-clear-question">{{ t('calcSample.clearQuestion') }}</span>
          <button type="button" class="obtn danger" data-testid="clear-yes" @click="confirmClear">{{ t('calcSample.clearOrder') }}</button>
          <button ref="keepButton" type="button" class="obtn" data-testid="clear-keep" @click="keepEditing">{{ t('calcSample.keepEditing') }}</button>
        </span>
      </template>
      <RoleSwitch v-model="role" :roles="shownRoles" class="ml-auto" />
    </div>

    <CalcLayout>
      <template #answer>
        <AnswerCard
          :label="t('calcSample.answerLabel')"
          :at-least-label="t('calcSample.answerLabelAtLeast')"
          :value="answer"
          :unit="t('calcSample.unit')"
          :second="second"
          :empty="t('calcSample.empty')"
          :at-least="result?.atLeast"
          :tone="over ? 'warning' : 'normal'"
        >
          <template #icon>
            <IconClockHour4 class="ic" aria-hidden="true" />
          </template>
          <template #note>
            <SampleNote :sample="sample" :source="t('calcSample.sampleSource')" />
          </template>
          <template #meter>
            <TickBar v-if="result" :used="result.shifts" :horizon="horizon" />
          </template>
          <p v-if="over" class="chip warn" data-testid="over-chip">
            <IconClockExclamation class="ic" aria-hidden="true" />{{ overText }}
          </p>
          <p v-else-if="result?.atLeast" class="chip info">{{ t('calcSample.notCounted') }}</p>
          <template #actions>
            <button v-if="result" type="button" class="hbtn" @click="seeTheMath">
              <IconMathFunction class="ic" aria-hidden="true" />{{ t('calc.seeTheMath') }}
            </button>
          </template>
        </AnswerCard>
      </template>

      <template #inputs>
        <section class="panel" aria-labelledby="calc-order-heading">
          <div class="ph">
            <h3 id="calc-order-heading" class="hic"><IconClipboardList class="ic" aria-hidden="true" />{{ t('calcSample.order') }}</h3>
            <button type="button" class="obtn sp" @click="addLine">
              <IconPlus class="ic" aria-hidden="true" />{{ t('calcSample.addLine') }}
            </button>
          </div>
          <GuideHint v-if="guide.isOn.value" id="calc-guide" :text="hint" />
          <p class="legend">{{ t('calcSample.legend') }}</p>
          <div @paste="onPaste">
            <div v-for="(line, index) in lines" :key="line.id" class="line" :class="{ bad: !isBlank(line) && !lineDone(line) }" data-testid="order-line">
              <div class="lh">
                <IconShirt v-if="lineIcon(line) === 'shirt'" class="ic line-icon" aria-hidden="true" data-icon-set="tabler" />
                <FallbackIcon v-else-if="lineIcon(line) === 'pants'" :icon="PhPants" class="line-icon" />
                <b>{{ t('calcSample.line', { n: lineNumber(line) }) }}</b>
                <button type="button" class="ibtn dup" :aria-label="t('calcSample.duplicate', { n: lineNumber(line) })" @click="duplicateLine(index)">
                  <IconCopy class="ic" aria-hidden="true" />
                </button>
                <button type="button" class="ibtn" :aria-label="t('calcSample.remove', { n: lineNumber(line) })" @click="removeLine(index)">
                  <IconX class="ic" aria-hidden="true" />
                </button>
              </div>
              <div class="fields">
                <div v-for="key in fieldKeys" :key="key" class="f" :class="{ next: isNext(line, key), miss: message(line, key), wide: key === 'item' }">
                  <label :for="fieldId(line, key)">{{ t(`calcSample.fields.${key}`) }}<i aria-hidden="true">*</i></label>
                  <input
                    :id="fieldId(line, key)"
                    :data-key="key"
                    :type="fieldKind[key] === 'number' ? 'number' : 'text'"
                    :inputmode="key === 'quantity' ? 'numeric' : key === 'minutes' ? 'decimal' : undefined"
                    :step="key === 'minutes' ? 'any' : undefined"
                    :value="line[key]"
                    :aria-describedby="describedBy(line, key)"
                    :aria-invalid="message(line, key) ? 'true' : undefined"
                    required
                    @input="setField(line, key, ($event.target as HTMLInputElement).value)"
                    @blur="markTouched(line, key)"
                    @keydown.enter="onEnter($event, index, key)"
                  >
                  <span v-if="message(line, key)" :id="`${fieldId(line, key)}-msg`" class="msg">{{ message(line, key) }}</span>
                </div>
              </div>
            </div>
          </div>
          <div class="runs">
            <div>
              <div id="calc-horizon-label" class="lab">{{ t('calcSample.horizon') }}</div>
              <div class="stepper" role="group" aria-labelledby="calc-horizon-label">
                <button type="button" :aria-label="t('calcSample.horizonLess')" :disabled="horizon <= 1" @click="setHorizon(-1)">
                  <IconMinus class="ic" aria-hidden="true" />
                </button>
                <output class="num" data-testid="horizon">{{ t('calcSample.horizonValue', { n: horizon }, horizon) }}</output>
                <button type="button" :aria-label="t('calcSample.horizonMore')" :disabled="horizon >= 5" @click="setHorizon(1)">
                  <IconPlus class="ic" aria-hidden="true" />
                </button>
              </div>
            </div>
          </div>
        </section>
      </template>

      <template #side>
        <section class="panel" aria-labelledby="calc-settings-heading">
          <div class="ph">
            <h3 id="calc-settings-heading" class="hic"><IconSettings class="ic" aria-hidden="true" />{{ t('calcSample.settings') }}</h3>
          </div>
          <p v-if="!showCosts" class="lock"><IconLock class="ic" aria-hidden="true" />{{ t('calcSample.locked') }}</p>
          <dl class="sets">
            <div class="set"><dt>{{ t('calcSample.names.operators') }}</dt><dd class="num">{{ settings.operators }}</dd></div>
            <div class="set"><dt>{{ t('calcSample.names.efficiency') }}</dt><dd class="num">{{ settings.efficiency }}</dd></div>
            <div class="set"><dt>{{ t('calcSample.names.shiftHours') }}</dt><dd class="num">{{ settings.shiftHours }}</dd></div>
            <div v-if="showCosts" class="set" data-testid="rate"><dt>{{ t('calcSample.names.rate') }}</dt><dd class="num">{{ settings.rate }}</dd></div>
          </dl>
          <div v-if="result" class="tiles">
            <div class="tile"><div class="k">{{ t('calcSample.names.pieces') }}</div><div class="v num">{{ whole(result.pieces) }}</div></div>
            <div v-if="showCosts" class="tile" data-testid="cost-tile">
              <div class="k">{{ t('calcSample.names.costPerPiece') }}</div>
              <div class="v num">{{ result.atLeast ? `${t('calc.atLeast')} ` : '' }}${{ number(result.costPerPiece, 4) }}</div>
            </div>
          </div>
        </section>
      </template>

      <section v-if="result" id="calc-math" class="shell-wrap math" aria-labelledby="calc-math-heading">
        <div class="panel">
          <div class="ph">
            <h3 id="calc-math-heading" class="hic" tabindex="-1"><IconMathFunction class="ic" aria-hidden="true" />{{ t('calc.mathTitle') }}</h3>
            <span class="muted">{{ t('calc.mathLead') }}</span>
          </div>
          <p class="mread">{{ t('calc.mathRead') }}</p>
          <MathStep v-if="result.steps.order.length" :index="1" :title="t('calcSample.steps.order')" :result="t('calcSample.steps.orderResult', { pieces: whole(result.pieces) })">
            <FormulaLine v-for="(f, i) in result.steps.order" :key="i" :formula="f" />
          </MathStep>
          <MathStep :index="2" :title="t('calcSample.steps.minutes')" :result="t('calcSample.steps.minutesResult', { minutes: number(result.orderMinutes, 2) })">
            <FormulaLine v-for="(f, i) in result.steps.minutes" :key="i" :formula="f" />
          </MathStep>
          <MathStep :index="3" :title="t('calcSample.steps.hours')" :result="t('calcSample.steps.hoursResult', { hours: number(result.hours, 2) })">
            <FormulaLine v-for="(f, i) in result.steps.hours" :key="i" :formula="f" />
          </MathStep>
          <MathStep v-if="showCosts" :index="4" :title="t('calcSample.steps.cost')" :result="t('calcSample.steps.costResult', { cost: number(result.laborCost, 2) })">
            <FormulaLine v-for="(f, i) in result.steps.cost" :key="i" :formula="f" />
          </MathStep>
        </div>
      </section>
    </CalcLayout>
  </div>
</template>

<style scoped>
.conf { display: inline-flex; flex-wrap: wrap; align-items: center; gap: 8px; min-height: 44px; font-size: 14px; font-weight: 600; color: var(--foreground); border: 1px solid var(--warning-line); background: var(--warning-soft); border-radius: 12px; padding: 4px 4px 4px 12px; }
.conf .obtn { min-height: 36px; }
.obtn.danger { border-color: var(--warning); color: var(--warning); }
.obtn.danger:hover { background: var(--warning-soft); }
.gbar { display: flex; flex-wrap: wrap; align-items: center; gap: 8px 16px; padding-block: 12px 4px; }
.panel { background: var(--card); border: 1px solid var(--border); border-radius: var(--radius-xl); padding: 20px; }
.ph { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; margin-bottom: 12px; }
.ph h3 { font-size: 17px; font-weight: 700; white-space: nowrap; }
.ph .sp { margin-left: auto; }
.hic { display: inline-flex; align-items: center; gap: 8px; }
.hic :deep(svg) { color: var(--subtle-foreground); }
.muted { color: var(--muted-foreground); font-size: 14px; }
.legend { font-size: 14px; color: var(--subtle-foreground); margin: 2px 0 12px; }
.line { border: 1px solid var(--border); border-radius: 12px; padding: 14px; margin-bottom: 12px; background: var(--background); animation: look-enter var(--duration-slow) var(--ease-out); }
.line.bad { border-color: var(--warning-line); }
.lh { display: flex; align-items: center; gap: 8px; margin-bottom: 10px; }
.lh b { font-weight: 600; }
.line-icon { color: var(--subtle-foreground); }
.lh .dup { margin-left: auto; }
.fields { display: grid; grid-template-columns: repeat(auto-fill, minmax(9rem, 1fr)); gap: 10px 12px; }
.f { display: flex; flex-direction: column; justify-content: flex-end; }
.f.wide { grid-column: span 2; }
.f label { font-size: 14px; font-weight: 500; color: var(--muted-foreground); margin-bottom: 4px; line-height: 1.3; }
.f label i { color: var(--warning); font-style: normal; margin-left: 2px; }
.f input { width: 100%; height: 42px; border: 1px solid var(--input); border-radius: 9px; background: var(--card); padding: 0 10px; font-size: 16px; color: var(--foreground); transition: border-color var(--duration-fast); }
.f input:hover { border-color: var(--subtle-foreground); }
.f input:focus { outline: 2px solid var(--ring); outline-offset: 2px; border-color: var(--ring); }
.f input[type="number"] { text-align: right; }
.f.next input { background: var(--secondary); border-left: 4px solid var(--chart-1); padding-left: 8px; }
.f.miss input { border-color: var(--warning-line); background: var(--warning-soft); }
.f .msg { font-size: 13px; color: var(--warning); margin-top: 3px; }
.runs { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; margin-top: 16px; padding-top: 16px; border-top: 1px solid var(--border); }
.runs .lab { font-size: 14px; font-weight: 500; color: var(--muted-foreground); margin-bottom: 4px; }
.stepper { display: inline-flex; align-items: center; border: 1px solid var(--input); border-radius: 10px; overflow: hidden; }
.stepper button { display: inline-grid; place-items: center; width: 44px; height: 42px; border: 0; background: var(--card); color: var(--foreground); cursor: pointer; }
.stepper button:hover { background: var(--secondary); }
.stepper output { min-width: 84px; text-align: center; font-weight: 600; }
.chip { display: inline-flex; align-items: flex-start; gap: 6px; border-radius: 12px; padding: 6px 12px 6px 9px; font-size: 14px; font-weight: 600; line-height: 1.3; margin-top: 12px; border: 1px solid transparent; }
.chip.warn { background: var(--card); color: var(--warning); border-color: var(--warning-line); }
.chip.info { background: var(--card); color: var(--muted-foreground); border-color: var(--border-strong); }
.lock { display: inline-flex; align-items: center; gap: 6px; font-size: 14px; color: var(--subtle-foreground); margin: 0 0 8px; }
.sets { margin: 0; }
.set { display: flex; justify-content: space-between; gap: 12px; padding: 8px 0; border-bottom: 1px solid var(--border); font-size: 15px; }
.set dt { color: var(--muted-foreground); }
.set dd { margin: 0; font-weight: 600; }
.tiles { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 1px; background: var(--border); border: 1px solid var(--border); border-radius: var(--radius); overflow: hidden; margin-top: 16px; }
.tile { background: var(--card); padding: 14px 16px; }
.tile .k { font-size: 14px; color: var(--muted-foreground); font-weight: 500; }
.tile .v { font: 700 26px/1.15 var(--font-display); letter-spacing: -0.02em; margin-top: 4px; }
.math { padding-top: 28px; }
.mread { font-size: 14px; color: var(--muted-foreground); margin: 0 0 8px; max-width: 70ch; }
@container (max-width: 700px) {
  .panel { padding: 14px; border-radius: var(--radius); }
  .fields { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .runs { grid-template-columns: minmax(0, 1fr); }
  .gbar { gap: 8px; padding-block: 8px 0; }
}
</style>
