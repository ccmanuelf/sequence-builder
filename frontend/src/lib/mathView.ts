// The math view of a version's minutes (SPEC AC4): each formula with named variables, every group in parentheses,
// split into named steps, then the numbers. Every number and every result here is the backend's exact figure
// (backend/app/allowances.py): nothing is worked out on the page, so the table and the math view show one
// calculation.

import type { BurstAnswer, CodesAnswer, MostPart, StepMinutes, VersionMinutes } from '@/lib/api'
import type { Formula, FormulaWords, Quantity, Term } from '@/lib/formula'
import { add, divide, givenFormula, multiply, single, subtract } from '@/lib/formula'
import { showExact } from '@/lib/steps'

// The plain-word names, in the interface language.
export interface MathNames {
  basic: string
  personalFatiguePercent: string
  personalFatigueDecimal: string
  machineDelayPercent: string
  machineDelayDecimal: string
  factor: string
  allowed: string
  basicOf: (opId: string) => string
  allowedOf: (opId: string) => string
  basicTotal: string
  allowedTotal: string
  perPiece: string
  perBundle: string
  tmuOf: (code: string) => string
  tmuSum: string
  minutesPerTmu: string
}

export interface MathText { names: MathNames, words: FormulaWords, locale: string }

function exact(label: string, text: string, locale: string): Quantity {
  return { label, value: Number(text), text: showExact(text, locale) }
}

const constant = (n: number): Quantity => ({ label: String(n), value: n })

// The two allowances, from percent to a decimal.
export function allowanceFormulas(answer: VersionMinutes, { names, words, locale }: MathText): Formula[] {
  const hundred = constant(100)
  return [
    givenFormula(names.personalFatigueDecimal,
      divide(exact(names.personalFatiguePercent, answer.personal_fatigue_percent, locale), hundred),
      exact(names.personalFatigueDecimal, answer.personal_fatigue_decimal, locale), undefined, words),
    givenFormula(names.machineDelayDecimal,
      divide(exact(names.machineDelayPercent, answer.machine_delay_percent, locale), hundred),
      exact(names.machineDelayDecimal, answer.machine_delay_decimal, locale), undefined, words),
  ]
}

// One step: its allowance factor (machine delay on a machine step only), then its allowed minutes.
export function stepFormulas(answer: VersionMinutes, step: StepMinutes, { names, words, locale }: MathText): Formula[] {
  const unit = step.time_basis === 'per_bundle' ? names.perBundle : names.perPiece
  const parts = [constant(1), exact(names.personalFatigueDecimal, answer.personal_fatigue_decimal, locale)]
  if (step.machine_delay_applies)
    parts.push(exact(names.machineDelayDecimal, answer.machine_delay_decimal, locale))
  const factor = exact(names.factor, step.allowance_factor, locale)
  return [
    givenFormula(names.factor, add(...parts), factor, undefined, words),
    givenFormula(names.allowed, multiply(exact(names.basic, step.basic_min, locale), factor),
      exact(names.allowed, step.allowed_min, locale), unit, words),
  ]
}

function sum(quantities: Quantity[]): Term {
  return quantities.length === 1 ? single(quantities[0]!) : add(...quantities)
}

// The sequence total per piece: the basic and the allowed minutes of every step whose time basis is per piece, added.
// A step whose time basis is per bundle is not in it. Null when the sequence has no per-piece step.
export function totalFormulas(answer: VersionMinutes, { names, words, locale }: MathText): Formula[] | null {
  const total = answer.per_piece_total
  if (!total)
    return null
  const steps = total.op_ids.map(opId => answer.steps.find(step => step.op_id === opId)!)
  return [
    givenFormula(names.basicTotal, sum(steps.map(step => exact(names.basicOf(step.op_id), step.basic_min, locale))),
      exact(names.basicTotal, total.basic_min, locale), names.perPiece, words),
    givenFormula(names.allowedTotal, sum(steps.map(step => exact(names.allowedOf(step.op_id), step.allowed_min, locale))),
      exact(names.allowedTotal, total.allowed_min, locale), names.perPiece, words),
  ]
}

// The time base's constants a pace level's minutes per TMU is shown with (backend/app/time_base.py): MTM100 is
// (60) ÷ (100000), 100,000 TMU per hour; BSI 100 is (1) ÷ ((20) × (100)), 2,000 TMU per minute.
function perTmu(level: CodesAnswer['pace_level']): Term {
  return level === 'MTM100'
    ? divide(constant(60), constant(100000))
    : divide(constant(1), multiply(constant(20), constant(100)))
}

// A coded step: its codes' TMU added up, the minutes per TMU at the pace level, then its basic minutes. Every figure
// is the backend's (backend/app/codes.py); a code counted more than once shows its count times its TMU.
export function codeFormulas(answer: CodesAnswer, { names, words, locale }: MathText): Formula[] {
  const parts = answer.codes.map((item) => {
    const each = exact(names.tmuOf(item.code), item.tmu_each, locale)
    return item.count > 1 ? multiply(constant(item.count), each) : single(each)
  })
  const total = exact(names.tmuSum, answer.tmu_sum, locale)
  const minutesPerTmu = exact(names.minutesPerTmu, answer.minutes_per_tmu, locale)
  return [
    givenFormula(names.tmuSum, parts.length === 1 ? parts[0]! : add(...parts), total, undefined, words),
    givenFormula(names.minutesPerTmu, perTmu(answer.pace_level), minutesPerTmu, undefined, words),
    givenFormula(names.basic, multiply(total, minutesPerTmu), exact(names.basic, answer.basic_min, locale), undefined, words),
  ]
}

// The names a GSD step's math view adds, in the interface language.
export interface GsdNames {
  stitchDensity: string
  rpm: string
  mst: string
  stitchesPerCm: string
  rateOfFeed: string
  mstPerCm: string
  speedTerm: string
  lengthOf: (unit: string) => string
  guideFactor: (guide: string) => string
  sewingTerm: string
  startStop: string
  stopOf: (stop: string) => string
  burstTmu: (code: string) => string
  burstMinutes: (code: string) => string
}

// The constants of the GSD burst (backend/app/gsd.py): 0.0006 min per TMU, 2.54 cm per inch, and the high-speed
// factor's 4.5 and 100.
const BURST_PER_TMU = '0.0006'
const CM_PER_INCH = '2.54'
const HSF_BASE = '4.5'

// One sewing burst, as named steps (backend/app/gsd.py): MST; the speed term (for the high-speed factor, stitches per
// cm, the rate of feed and, above the limit, MST per cm and the factor; a band needs no formula); the sewing term; the
// burst's TMU, with start and stop and its stop; and its minutes at the pace level. Every figure is the backend's.
export function burstFormulas(burst: BurstAnswer, answer: CodesAnswer, { names, words, locale }: MathText, gsd: GsdNames): Formula[] {
  const q = (label: string, text: string) => exact(label, text, locale)
  // A constant is named by its own figure, with the language's decimal mark.
  const fixed = (text: string) => q(showExact(text, locale), text)
  const density = q(gsd.stitchDensity, burst.stitches_per_length)
  const rpm = q(gsd.rpm, burst.rpm)
  const perTmu = fixed(BURST_PER_TMU)
  const mst = q(gsd.mst, burst.mst)
  const speed = burst.speed
  const factor = q(gsd.speedTerm, speed.factor)
  const formulas = [givenFormula(gsd.mst, divide(density, multiply(rpm, perTmu)), mst, undefined, words)]
  if (speed.mode === 'high_speed_factor') {
    const perCm = q(gsd.stitchesPerCm, speed.stitches_per_cm!)
    if (burst.unit === 'in')
      formulas.push(givenFormula(gsd.stitchesPerCm, divide(density, fixed(CM_PER_INCH)), perCm, undefined, words))
    formulas.push(givenFormula(gsd.rateOfFeed, divide(rpm, perCm), q(gsd.rateOfFeed, speed.rate_of_feed!), undefined, words))
    if (speed.above_limit) {
      const mstPerCm = q(gsd.mstPerCm, speed.mst_per_cm!)
      formulas.push(givenFormula(gsd.mstPerCm, divide(perCm, multiply(rpm, perTmu)), mstPerCm, undefined, words))
      const gap = () => subtract(fixed(HSF_BASE), mstPerCm)
      formulas.push(givenFormula(gsd.speedTerm, add(divide(multiply(gap(), gap()), fixed('100')), fixed('1')), factor,
        undefined, words))
    }
  }
  const sewing = q(gsd.sewingTerm, burst.sewing_term)
  formulas.push(givenFormula(gsd.sewingTerm, multiply(mst, q(gsd.lengthOf(burst.unit), burst.length),
    q(gsd.guideFactor(burst.guide), burst.guide_factor), factor), sewing, undefined, words))
  const tmu = q(gsd.burstTmu(burst.code), burst.tmu)
  formulas.push(givenFormula(gsd.burstTmu(burst.code), add(sewing, q(gsd.startStop, burst.start_stop_tmu),
    q(gsd.stopOf(burst.stop), burst.stop_tmu)), tmu, undefined, words))
  const minutesPerTmu = q(names.minutesPerTmu, answer.minutes_per_tmu)
  formulas.push(givenFormula(gsd.burstMinutes(burst.code), multiply(tmu, minutesPerTmu),
    q(gsd.burstMinutes(burst.code), burst.minutes), undefined, words))
  return formulas
}

// A GSD step's totals: its library codes' TMU and its bursts' TMU (a count times its TMU) added, the minutes per TMU at
// the pace level, then its basic minutes.
export function gsdFormulas(answer: CodesAnswer, { names, words, locale }: MathText, gsd: GsdNames): Formula[] {
  const parts: Term[] = [
    ...answer.codes.map((item) => {
      const each = exact(names.tmuOf(item.code), item.tmu_each, locale)
      return item.count > 1 ? multiply(constant(item.count), each) : single(each)
    }),
    ...(answer.bursts ?? []).map((burst) => {
      const each = exact(gsd.burstTmu(burst.code), burst.tmu, locale)
      return burst.count > 1 ? multiply(constant(burst.count), each) : single(each)
    }),
  ]
  const total = exact(names.tmuSum, answer.tmu_sum, locale)
  const minutesPerTmu = exact(names.minutesPerTmu, answer.minutes_per_tmu, locale)
  return [
    givenFormula(names.tmuSum, parts.length === 1 ? parts[0]! : add(...parts), total, undefined, words),
    givenFormula(names.minutesPerTmu, perTmu(answer.pace_level), minutesPerTmu, undefined, words),
    givenFormula(names.basic, multiply(total, minutesPerTmu), exact(names.basic, answer.basic_min, locale), undefined, words),
  ]
}

// The names a BasicMOST or MODAPTS step's math view adds, in the interface language.
export interface MostNames {
  indexOf: (letter: string) => string
  indexSum: string
  modsOf: (code: string) => string
  modsSum: string
  seconds: string
}

// A BasicMOST row's parts as terms: each index value, and each bracket as (its frequency) × (the parts it encloses).
function mostTerm(parts: MostPart[], names: MostNames, locale: string): Term {
  const terms: Term[] = parts.map((part) => {
    if ('letter' in part)
      return single(exact(names.indexOf(part.letter), String(part.index), locale))
    return multiply(constant(part.frequency), mostTerm(part.parts, names, locale))
  })
  return terms.length === 1 ? terms[0]! : add(...terms)
}

// A BasicMOST step (backend/app/basic_most.py): its index sum, each bracket times its frequency; TMU = (index sum) ×
// (10); the minutes per TMU at the pace level; then its basic minutes. Every figure is the backend's.
export function mostFormulas(answer: CodesAnswer, { names, words, locale }: MathText, most: MostNames): Formula[] {
  const total = exact(most.indexSum, answer.index_sum!, locale)
  const tmu = exact(names.tmuSum, answer.tmu_sum, locale)
  const minutesPerTmu = exact(names.minutesPerTmu, answer.minutes_per_tmu, locale)
  return [
    givenFormula(most.indexSum, mostTerm(answer.parts!, most, locale), total, undefined, words),
    givenFormula(names.tmuSum, multiply(total, constant(Number(answer.tmu_per_index))), tmu, undefined, words),
    givenFormula(names.minutesPerTmu, perTmu(answer.pace_level), minutesPerTmu, undefined, words),
    givenFormula(names.basic, multiply(tmu, minutesPerTmu), exact(names.basic, answer.basic_min, locale), undefined, words),
  ]
}

// A MODAPTS step (backend/app/modapts.py): its MODs added; their seconds at 0.129 s per MOD; its TMU, the MODs
// times 0.129 over 0.036 s per TMU, which is how the pace level applies to MODs; the minutes per TMU at the pace level; then
// its basic minutes. Every figure is the backend's, by the figure rule where its decimal never ends.
export function modaptsFormulas(answer: CodesAnswer, { names, words, locale }: MathText, most: MostNames): Formula[] {
  const q = (label: string, text: string) => exact(label, text, locale)
  const fixed = (text: string) => q(showExact(text, locale), text)
  const parts = answer.mods!.map(item => single(q(most.modsOf(item.code), item.mods)))
  const mods = q(most.modsSum, answer.mods_sum!)
  const perMod = fixed(answer.seconds_per_mod!)
  const tmu = q(names.tmuSum, answer.tmu_sum)
  const minutesPerTmu = q(names.minutesPerTmu, answer.minutes_per_tmu)
  return [
    givenFormula(most.modsSum, parts.length === 1 ? parts[0]! : add(...parts), mods, undefined, words),
    givenFormula(most.seconds, multiply(mods, perMod), q(most.seconds, answer.seconds!), undefined, words),
    givenFormula(names.tmuSum, multiply(mods, divide(perMod, fixed(answer.seconds_per_tmu!))), tmu, undefined, words),
    givenFormula(names.minutesPerTmu, perTmu(answer.pace_level), minutesPerTmu, undefined, words),
    givenFormula(names.basic, multiply(tmu, minutesPerTmu), q(names.basic, answer.basic_min), undefined, words),
  ]
}
