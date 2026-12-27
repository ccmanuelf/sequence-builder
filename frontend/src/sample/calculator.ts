// The calculator sample's arithmetic, made up for the starter: how many hours a team needs to sew an order, from
// each line's quantity and minutes per piece. It exists to show the calculator look working (the answer card, the
// guide, the sample note, paste, undo, roles and the math view), not to plan anything. Delete it with src/sample.
import type { Formula, FormulaWords, Quantity } from '@/lib/formula'
import { add, divide, formula, multiply, quantity, subtract } from '@/lib/formula'

export interface OrderLine {
  id: number
  item: string
  quantity: number | ''
  minutes: number | ''
}

export interface Settings {
  operators: number
  efficiency: number
  shiftHours: number
  rate: number
}

// Made-up defaults; the rate is a flat placeholder, as a public calculator shows instead of a real rate.
export const defaultSettings: Settings = { operators: 10, efficiency: 0.8, shiftHours: 8, rate: 12 }

// A made-up sample order. Its known answer is pinned in tests/unit/calculator.test.ts.
export const sampleLines: Omit<OrderLine, 'id'>[] = [
  { item: 'Shirt', quantity: 900, minutes: 2.5 },
  { item: 'Trousers', quantity: 600, minutes: 3.75 },
]

export const blankLine = (): Omit<OrderLine, 'id'> => ({ item: '', quantity: '', minutes: '' })

export type FieldKey = 'item' | 'quantity' | 'minutes'
export const fieldKeys: FieldKey[] = ['item', 'quantity', 'minutes']

export function isBlank(line: Omit<OrderLine, 'id'>) {
  return line.item.trim() === '' && line.quantity === '' && line.minutes === ''
}

/** What is wrong with a field, or null. A blank field on a started line is "needed". */
export function fieldProblem(line: Omit<OrderLine, 'id'>, key: FieldKey): 'needed' | 'whole' | 'positive' | null {
  const value = line[key]
  if (key === 'item')
    return line.item.trim() === '' ? 'needed' : null
  if (value === '')
    return 'needed'
  if (typeof value !== 'number' || !Number.isFinite(value) || value <= 0)
    return 'positive'
  if (key === 'quantity' && !Number.isInteger(value))
    return 'whole'
  return null
}

export function isComplete(line: Omit<OrderLine, 'id'>) {
  return fieldKeys.every(key => fieldProblem(line, key) == null)
}

/** The names the formulas use, in the interface language. */
export interface Names {
  pieces: string
  quantity: (line: number) => string
  minutesPerPiece: (line: number) => string
  lineMinutes: (line: number) => string
  orderMinutes: string
  shiftHours: string
  operators: string
  efficiency: string
  minutesPerHour: string
  teamHours: string
  shifts: string
  hours: string
  horizon: string
  pastHorizon: string
  rate: string
  laborCost: string
  costPerPiece: string
}

export interface Result {
  /** Complete lines counted; started lines that are not complete make the answer a minimum. */
  counted: number
  atLeast: boolean
  pieces: number
  orderMinutes: number
  shifts: number
  hours: number
  overHours: number
  laborCost: number
  costPerPiece: number
  steps: { order: Formula[], minutes: Formula[], hours: Formula[], cost: Formula[] }
}

const sum = (name: string, parts: Quantity[], decimals: number, words: FormulaWords) =>
  parts.length === 1 ? null : formula(name, add(...parts), decimals, undefined, words)

/** Works the order out. Null when no line is complete yet. */
export function calculate(lines: OrderLine[], settings: Settings, horizonShifts: number, names: Names, words: FormulaWords): Result | null {
  const started = lines.filter(line => !isBlank(line))
  const complete = started.filter(isComplete)
  if (!complete.length)
    return null
  const numbered = complete.map(line => ({ line, n: lines.indexOf(line) + 1 }))

  // Step 1: the order.
  const quantities = numbered.map(({ line, n }) => quantity(names.quantity(n), line.quantity as number, 0))
  const piecesSum = sum(names.pieces, quantities, 0, words)
  const pieces = piecesSum?.result ?? { ...quantities[0], label: names.pieces }

  // Step 2: minutes of work.
  const lineMinutes = numbered.map(({ line, n }, i) => formula(
    names.lineMinutes(n),
    multiply(quantities[i], quantity(names.minutesPerPiece(n), line.minutes as number)),
    4,
    undefined,
    words,
  ))
  const minutesSum = sum(names.orderMinutes, lineMinutes.map(f => f.result), 4, words)
  const orderMinutes = minutesSum?.result ?? { ...lineMinutes[0].result, label: names.orderMinutes }

  // Step 3: hours.
  const shift = quantity(names.shiftHours, settings.shiftHours)
  const teamHours = formula(names.teamHours, multiply(multiply(shift, quantity(names.operators, settings.operators)), quantity(names.efficiency, settings.efficiency)), 4, undefined, words)
  const shifts = formula(names.shifts, divide(divide(orderMinutes, quantity(names.minutesPerHour, 60)), teamHours.result), 6, undefined, words)
  const hours = formula(names.hours, multiply(shifts.result, shift), 2, undefined, words)
  const hoursSteps = [teamHours, shifts, hours]
  let overHours = 0
  if (shifts.result.value > horizonShifts) {
    const past = formula(names.pastHorizon, subtract(hours.result, multiply(quantity(names.horizon, horizonShifts), shift)), 2, undefined, words)
    hoursSteps.push(past)
    overHours = past.result.value
  }

  // Step 4: cost, for PowerUser and Admin only.
  const laborCost = formula(names.laborCost, multiply(divide(orderMinutes, quantity(names.minutesPerHour, 60)), quantity(names.rate, settings.rate)), 2, undefined, words)
  const costPerPiece = formula(names.costPerPiece, divide(laborCost.result, pieces), 4, undefined, words)

  return {
    counted: complete.length,
    atLeast: complete.length < started.length,
    pieces: pieces.value,
    orderMinutes: orderMinutes.value,
    shifts: shifts.result.value,
    hours: hours.result.value,
    overHours,
    laborCost: laborCost.result.value,
    costPerPiece: costPerPiece.result.value,
    steps: {
      order: piecesSum ? [piecesSum] : [],
      minutes: minutesSum ? [...lineMinutes, minutesSum] : lineMinutes,
      hours: hoursSteps,
      cost: [laborCost, costPerPiece],
    },
  }
}
