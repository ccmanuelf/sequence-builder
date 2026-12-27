<script setup lang="ts">
import type { BurstAnswer, CodedStep, Operation, VersionMinutes } from '@/lib/api'
import type { GsdNames, MathText, MostNames } from '@/lib/mathView'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import FormulaLine from '@/components/calc/FormulaLine.vue'
import MathStep from '@/components/calc/MathStep.vue'
import { allowanceFormulas, burstFormulas, codeFormulas, gsdFormulas, modaptsFormulas, mostFormulas, stepFormulas, totalFormulas } from '@/lib/mathView'
import { calculatorText, showExact } from '@/lib/steps'

// The math behind a version's minutes (SPEC AC4): the allowances as decimals, then each step's allowance factor and
// allowed minutes, then the total per piece. A step timed by a time system first shows its codes' TMU sum, the minutes
// per TMU at the pace level and its basic minutes (SPEC S3), when they still give its stored figures, naming the library
// it was saved with and the newest. A GSD step shows each sewing burst as named steps (MST, the speed term, the sewing
// term, its TMU and minutes), then its totals. A BasicMOST step shows its index sum, each bracket times its frequency,
// and its TMU, (index sum) × (10); a MODAPTS step shows its MODs, their seconds and its TMU through 0.129 s per MOD
// and 0.036 s per TMU. A step imported from a calculator shows its basic minutes as taken from the calculator, by name
// and version, or, where the calculator's figure holds its own allowance, its allowed minutes as taken from it and its
// basic minutes as worked back. Every figure is the backend's (api.minutes), shown, not worked out here.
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

const gsd = computed<GsdNames>(() => ({
  stitchDensity: t('math.stitchDensity'),
  rpm: t('math.rpm'),
  mst: t('math.mst'),
  stitchesPerCm: t('math.stitchesPerCm'),
  rateOfFeed: t('math.rateOfFeed'),
  mstPerCm: t('math.mstPerCm'),
  speedTerm: t('math.speedTerm'),
  lengthOf: (unit: string) => t('math.length', { unit }),
  guideFactor: (guide: string) => t('math.guideFactor', { guide }),
  sewingTerm: t('math.sewingTerm'),
  startStop: t('math.startStop'),
  stopOf: (stop: string) => t('math.stopOf', { stop }),
  burstTmu: (code: string) => t('math.burstTmu', { code }),
  burstMinutes: (code: string) => t('math.burstMinutes', { code }),
}))

const most = computed<MostNames>(() => ({
  indexOf: (letter: string) => t('math.indexOf', { letter }),
  indexSum: t('math.indexSum'),
  modsOf: (code: string) => t('math.modsOf', { code }),
  modsSum: t('math.modsSum'),
  seconds: t('math.seconds'),
}))

// How a burst's speed term was found, when no formula shows it: the RPM band, or a rate of feed not above the limit.
function speedNote(burst: BurstAnswer): string | null {
  const speed = burst.speed
  if (speed.mode === 'high_speed_factor')
    return speed.above_limit ? null : t('math.feedNotAbove', { feed: exact(speed.rate_of_feed!), limit: exact(speed.feed_limit!) })
  const shown = { rpm: exact(burst.rpm), from: exact(speed.band_from!), below: speed.band_below ? exact(speed.band_below) : '', factor: exact(speed.factor) }
  if (speed.band_from === '0')
    return t('math.bandBelow', shown)
  return speed.band_below ? t('math.bandBetween', shown) : t('math.bandFrom', shown)
}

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
  if (entry.system === 'GSD') {
    const note = t('math.gsdNote', { codes: entry.codes, level: level(evaluation.pace_level) })
    return evaluation.library ? `${note} ${t('math.gsdLibrary', { ...evaluation.library })}` : note
  }
  if (!evaluation.library)
    return ''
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
  if (entry.evaluation && !entry.evaluation.library)
    return t('math.gsdDisagree')
  if (entry.evaluation?.library)
    return t('math.codesDisagree', { system: entry.system, name: entry.evaluation.library.name, version: entry.evaluation.library.version })
  return t('math.codesRefused')
}

const exact = (value: string) => showExact(value, locale.value)
const coded = (opId: string) => props.answer.coded?.[opId]
const level = (pace: string) => t(`editor.paceWord.${pace}`)
// A step imported from a calculator: its calculator's name and version, else ''.
const imported = (opId: string) => {
  const op = props.operations.find(item => item.op_id === opId)
  return op?.method === 'calculator' ? calculatorText(op.calculator) : ''
}
// Whether its calculator's figure is the step's allowed minutes, its own allowance included, so its basic minutes were
// worked back from them (backend/app/handoff.py, figure_is_allowed).
const allowanceIncluded = (opId: string) => props.answer.imported?.[opId]?.allowance_included === true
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
          <template v-if="coded(step.op_id)!.system === 'GSD'">
            <div v-for="(burst, b) in coded(step.op_id)!.evaluation!.bursts ?? []" :key="`burst-${b}`" data-testid="burst" :data-code="burst.code">
              <p class="burst">{{ burst.code }}</p>
              <p v-if="speedNote(burst)" class="note" data-testid="speed-note">{{ speedNote(burst) }}</p>
              <FormulaLine v-for="(formula, i) in burstFormulas(burst, coded(step.op_id)!.evaluation!, text, gsd)" :key="`burst-${b}-${i}`" :formula="formula" data-codes="true" />
            </div>
            <FormulaLine v-for="(formula, i) in gsdFormulas(coded(step.op_id)!.evaluation!, text, gsd)" :key="`gsd-${i}`" :formula="formula" data-codes="true" data-total="true" />
            <p v-if="coded(step.op_id)!.evaluation!.inexact" class="note" data-testid="inexact-note">{{ t('math.inexact') }}</p>
          </template>
          <template v-else-if="coded(step.op_id)!.system === 'BasicMOST'">
            <p class="note" data-testid="most-model">{{ t('math.mostModel', { name: coded(step.op_id)!.evaluation!.model!.name }) }}</p>
            <FormulaLine v-for="(formula, i) in mostFormulas(coded(step.op_id)!.evaluation!, text, most)" :key="`most-${i}`" :formula="formula" data-codes="true" />
          </template>
          <template v-else-if="coded(step.op_id)!.system === 'MODAPTS'">
            <FormulaLine v-for="(formula, i) in modaptsFormulas(coded(step.op_id)!.evaluation!, text, most)" :key="`modapts-${i}`" :formula="formula" data-codes="true" />
            <p class="note" data-testid="modapts-pace">{{ t('math.modaptsPace') }}</p>
            <p v-if="coded(step.op_id)!.evaluation!.inexact" class="note" data-testid="inexact-note">{{ t('math.inexact') }}</p>
          </template>
          <FormulaLine v-for="(formula, i) in codeFormulas(coded(step.op_id)!.evaluation!, text)" v-else :key="`codes-${i}`" :formula="formula" data-codes="true" />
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
      <p v-if="imported(step.op_id)" class="note" data-testid="calculator-note">
        {{ allowanceIncluded(step.op_id)
          ? t('math.fromCalculatorAllowed', { allowed: exact(step.allowed_min), basic: exact(step.basic_min), calculator: imported(step.op_id) })
          : t('math.fromCalculator', { n: exact(step.basic_min), calculator: imported(step.op_id) }) }}
      </p>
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
.burst { margin: 0 0 6px; font-weight: 600; }
</style>
