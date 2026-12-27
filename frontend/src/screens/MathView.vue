<script setup lang="ts">
import type { CodedStep, Operation, VersionMinutes } from '@/lib/api'
import type { MathText } from '@/lib/mathView'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import FormulaLine from '@/components/calc/FormulaLine.vue'
import MathStep from '@/components/calc/MathStep.vue'
import { allowanceFormulas, codeFormulas, stepFormulas, totalFormulas } from '@/lib/mathView'
import { showExact } from '@/lib/steps'

// The math behind a version's minutes (SPEC AC4): the allowances as decimals, then each step's allowance factor and
// allowed minutes, then the total per piece. A step timed by a time system first shows its codes' TMU sum, the minutes
// per TMU at the pace level and its basic minutes (SPEC S3), when they still give its stored figures, naming the library
// it was saved with and the newest. Every figure is the backend's (api.minutes), shown, not worked out here.
const props = defineProps<{ answer: VersionMinutes, operations: Operation[] }>()

const { t, locale } = useI18n()

const text = computed<MathText>(() => ({
  locale: locale.value,
  words: { roundUp: t('calc.words.roundUp'), larger: t('calc.words.larger'), smaller: t('calc.words.smaller') },
  names: {
    basic: t('math.basic'),
    personalFatiguePercent: t('math.personalFatiguePercent'),
    personalFatigueDecimal: t('math.personalFatigueDecimal'),
    machineDelayPercent: t('math.machineDelayPercent'),
    machineDelayDecimal: t('math.machineDelayDecimal'),
    factor: t('math.factor'),
    allowed: t('math.allowed'),
    basicOf: (id: string) => t('math.basicOf', { id }),
    allowedOf: (id: string) => t('math.allowedOf', { id }),
    basicTotal: t('math.basicTotal'),
    allowedTotal: t('math.allowedTotal'),
    perPiece: t('math.perPiece'),
    perBundle: t('math.perBundle'),
    tmuOf: (code: string) => t('math.tmuOf', { code }),
    tmuSum: t('math.tmuSum'),
    minutesPerTmu: t('math.minutesPerTmu'),
  },
}))

// The library a coded step was saved with, when the file names one other than the newest loaded for its system.
function savedElsewhere(entry: CodedStep): boolean {
  const saved = entry.saved_library
  const newest = entry.newest_library
  return saved !== null && (newest === null || saved.name !== newest.name || saved.version !== newest.version)
}

// The note over a coded step's formula: its codes and library, and, when it was saved with an older library, that the
// newest still gives its stored figures.
function codesNote(entry: CodedStep): string {
  const evaluation = entry.evaluation!
  const shown = { system: entry.system, codes: entry.codes, name: evaluation.library.name, version: evaluation.library.version, level: level(evaluation.pace_level) }
  return savedElsewhere(entry)
    ? t('math.codesNewerAgrees', { ...shown, savedName: entry.saved_library!.name, savedVersion: entry.saved_library!.version })
    : t('math.codesNote', shown)
}

// Why a coded step shows no formula: its figures differ in the newest library, codes missing from it (which refuse the
// next save), or codes that cannot be worked out at all.
function codesRefusal(entry: CodedStep): string {
  const newest = entry.newest_library
  if (entry.missing.length && newest)
    return t('math.codesMissing', { system: entry.system, name: newest.name, version: newest.version, missing: entry.missing.join(', ') })
  if (entry.evaluation)
    return t('math.codesDisagree', { system: entry.system, name: entry.evaluation.library.name, version: entry.evaluation.library.version })
  return t('math.codesRefused')
}

const exact = (value: string) => showExact(value, locale.value)
const coded = (opId: string) => props.answer.coded?.[opId]
const level = (pace: string) => t(`editor.paceWord.${pace}`)
const operation = (opId: string) => props.operations.find(op => op.op_id === opId)?.operation ?? ''
const bundleSteps = computed(() => props.answer.steps.filter(step => step.time_basis === 'per_bundle'))
const total = computed(() => totalFormulas(props.answer, text.value))
</script>

<template>
  <section aria-labelledby="math-heading" class="flex min-w-0 flex-col gap-2" data-testid="math-view">
    <div>
      <h3 id="math-heading" class="text-heading-compact">{{ t('calc.mathTitle') }}</h3>
      <p class="text-subtle-foreground">{{ t('math.lead') }}</p>
    </div>
    <MathStep :index="1" :title="t('math.allowancesTitle')" :result="t('math.allowancesResult', { pf: exact(answer.personal_fatigue_percent), md: exact(answer.machine_delay_percent) })">
      <FormulaLine v-for="(formula, i) in allowanceFormulas(answer, text)" :key="i" :formula="formula" />
    </MathStep>
    <MathStep
      v-for="(step, n) in answer.steps"
      :key="step.op_id"
      :index="n + 2"
      :title="`${step.op_id} · ${operation(step.op_id)}`"
      :result="`${exact(step.allowed_min)} ${step.time_basis === 'per_bundle' ? t('math.perBundle') : t('math.perPiece')}`"
      :data-step="step.op_id"
    >
      <template v-if="coded(step.op_id)">
        <template v-if="coded(step.op_id)!.agrees && coded(step.op_id)!.evaluation">
          <p class="note" data-testid="codes-note">{{ codesNote(coded(step.op_id)!) }}</p>
          <FormulaLine v-for="(formula, i) in codeFormulas(coded(step.op_id)!.evaluation!, text)" :key="`codes-${i}`" :formula="formula" data-codes="true" />
        </template>
        <template v-else>
          <p class="note" data-testid="codes-disagree">{{ codesRefusal(coded(step.op_id)!) }}</p>
          <p v-if="savedElsewhere(coded(step.op_id)!)" class="note" data-testid="codes-saved-with">
            {{ t('math.codesSavedWith', { ...coded(step.op_id)!.saved_library! }) }}
          </p>
          <ul v-if="coded(step.op_id)!.errors.length" class="note list-disc ps-5">
            <li v-for="message in coded(step.op_id)!.errors" :key="message">{{ message }}</li>
          </ul>
        </template>
      </template>
      <FormulaLine v-for="(formula, i) in stepFormulas(answer, step, text)" :key="i" :formula="formula" />
      <p v-if="!step.machine_delay_applies" class="note">{{ t('math.noMachineDelay') }}</p>
      <p v-if="step.machine_run_min !== null" class="note">{{ t('math.machineRun', { n: exact(step.machine_run_min) }) }}</p>
      <p v-if="step.time_basis === 'per_bundle'" class="note">{{ t('math.bundleApart') }}</p>
    </MathStep>
    <MathStep
      v-if="total"
      :index="answer.steps.length + 2"
      :title="t('math.totalTitle')"
      :result="`${exact(answer.per_piece_total!.allowed_min)} ${t('math.perPiece')}`"
      data-step="total"
    >
      <FormulaLine v-for="(formula, i) in total" :key="i" :formula="formula" />
      <p v-if="bundleSteps.length" class="note">{{ t('math.bundlesNotInTotal', { ids: bundleSteps.map(step => step.op_id).join(', ') }) }}</p>
    </MathStep>
    <p v-else class="note">{{ t('math.noPerPieceStep') }}</p>
  </section>
</template>

<style scoped>
.note { margin: 0 0 10px; color: var(--muted-foreground); }
</style>
