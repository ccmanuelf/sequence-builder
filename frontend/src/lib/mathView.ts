// The math view of a version's minutes (SPEC AC4): each formula with named variables, every group in parentheses,
// split into named steps, then the numbers. Every number and every result here is the backend's exact figure
// (backend/app/allowances.py): nothing is worked out on the page, so the table and the math view show one
// calculation.

import type { CodesAnswer, StepMinutes, VersionMinutes } from '@/lib/api'
import type { Formula, FormulaWords, Quantity, Term } from '@/lib/formula'
import { add, divide, givenFormula, multiply, single } from '@/lib/formula'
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
