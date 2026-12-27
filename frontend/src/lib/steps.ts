// The step editor's logic, in plain TypeScript so it is tested without a browser: the rows the grid edits, the ids
// and numbers new steps get, reordering, and the content sent as the next version.
//
// Nothing here checks the sequence. The backend's format v1 reader does, when the version is saved, and its messages
// name the step (SPEC S8). So a blank number goes to the reader as "" and is refused there: it is never read as 0 and
// never dropped.

import type { CalculatorName, CodesAnswer, MaterialLine, Operation, SequenceContent, SequenceFile, SewingInputs } from '@/lib/api'
import { CODED_SYSTEMS } from '@/lib/api'

// One step as the grid edits it. Predecessors, basic minutes and machine run minutes are kept as text: the stored
// values written out (toRows), then as the user typed them. A blank machine run time means the step has none.
// A step timed by a time system (method MTM-1, MTM-SD, MTM-MEK, MTM-2, GSD, BasicMOST or MODAPTS) carries its codes as
// typed; its TMU sum (and, on a MODAPTS step, its MODs) and basic minutes are the backend's figures for those codes
// (setCodesAnswer), never typed. A GSD step also carries its
// sewing inputs as typed: RPM, stitch density and the length unit ('in' or 'cm', blank until the user picks one).
// Its machine type and stitch class are text, as the format stores them; blank means the step has none. A step added
// from the starter library carries the step it was made as (`origin`), which stands for the version opened's step
// when it is sent.
export interface StepRow {
  op_id: string
  step: number
  operation: string
  phase: string
  kind: string
  predecessors: string
  basic: string
  machineRun: string
  timeBasis: string
  method: string
  codes: string
  tmu: string
  mods: string
  rpm: string
  density: string
  lengthUnit: string
  machineTool: string
  stitchClass: string
  // A step imported from a calculator: the calculator's name and version, else ''. Its minutes are read-only.
  calculator: string
  origin?: Operation
}

// A step imported from a calculator (method calculator): its minutes, machine run time, method and time basis are
// the import's, shown and never typed; a new run of the calculator changes them (SPEC S7).
export function isImported(row: { method?: unknown } | undefined): boolean {
  return row?.method === 'calculator'
}

export const IMPORTED_LOCKED = ['basic', 'machineRun', 'method', 'codes', 'timeBasis'] as const

// A calculator as one text: its name and version.
export function calculatorText(calculator: unknown): string {
  const c = calculator as Partial<CalculatorName> | null | undefined
  return c && typeof c.name === 'string' && typeof c.version === 'string' ? `${c.name} ${c.version}` : ''
}

// The embroidery calculator's whole-count lines (cones, pre-cut sheets, bobbins: unit cones or each) are rounded up for
// the whole order (its exports.py, the *_up figures), so divided by the order's pieces they read high per piece.
export function roundedUpForOrder(line: { unit: string, calculator?: CalculatorName }): boolean {
  return line.calculator?.name === 'embroidery-calculator' && (line.unit === 'cones' || line.unit === 'each')
}

// The material lines of the version opened whose step the rows no longer hold: saving removes them with their step.
export function droppedMaterials(opened: SequenceFile, rows: StepRow[]): MaterialLine[] {
  const ids = new Set(rows.map(row => row.op_id))
  return (opened.materials ?? []).filter(line => line.op_id !== undefined && !ids.has(line.op_id))
}

// The time systems a step can be timed by in the editor, and the one that means its minutes are typed.
export const EDITOR_METHODS = ['typed', ...CODED_SYSTEMS] as const

export function isCoded(method: unknown): boolean {
  return (CODED_SYSTEMS as readonly unknown[]).includes(method)
}

export function isGsd(method: unknown): boolean {
  return method === 'GSD'
}

export function isModapts(method: unknown): boolean {
  return method === 'MODAPTS'
}

function sewingOfOp(op: Operation): Record<string, unknown> {
  return op.sewing !== null && typeof op.sewing === 'object' ? op.sewing as Record<string, unknown> : {}
}

export function toRows(operations: Operation[]): StepRow[] {
  return operations.map(op => ({
    op_id: op.op_id,
    step: op.step,
    operation: op.operation,
    phase: op.phase,
    kind: op.kind,
    predecessors: op.predecessors.join(', '),
    basic: plainNumber(op.basic_time_min),
    machineRun: typeof op.machine_run_min === 'number' ? plainNumber(op.machine_run_min) : '',
    timeBasis: op.time_basis,
    method: op.method,
    codes: typeof op.codes === 'string' ? op.codes : '',
    tmu: isCoded(op.method) && typeof op.tmu === 'number' ? plainNumber(op.tmu) : '',
    // A MODAPTS step's MODs are not stored: they come with the backend's answer for its codes.
    mods: '',
    ...sewingText(sewingOfOp(op)),
    machineTool: typeof op.machine_tool === 'string' ? op.machine_tool : '',
    stitchClass: typeof op.stitch_class === 'string' ? op.stitch_class : '',
    calculator: calculatorText(op.calculator),
  }))
}

function sewingText(sewing: Record<string, unknown>): Pick<StepRow, 'rpm' | 'density' | 'lengthUnit'> {
  const text = (value: unknown) => (typeof value === 'number' ? plainNumber(value) : '')
  return {
    rpm: text(sewing.rpm),
    density: text(sewing.stitches_per_length),
    lengthUnit: typeof sewing.length_unit === 'string' ? sewing.length_unit : '',
  }
}

// A GSD step's sewing inputs as sent, or null when all three are blank. A number typed with a point or a comma is
// sent as a number; other text is sent as typed, and a blank field is left out, so the backend names it.
export function sewingOf(row: StepRow): SewingInputs | null {
  if (row.rpm.trim() === '' && row.density.trim() === '' && row.lengthUnit === '')
    return null
  const sewing: SewingInputs = {}
  if (row.rpm.trim() !== '')
    sewing.rpm = readMinutes(row.rpm)
  if (row.density.trim() !== '')
    sewing.stitches_per_length = readMinutes(row.density)
  if (row.lengthUnit !== '')
    sewing.length_unit = row.lengthUnit
  return sewing
}

// A coded step's figures from the backend's answer for its codes, or none when the codes were refused: then the
// step shows no minutes, and the save sends its codes for the backend to refuse again, naming the step.
export function setCodesAnswer(rows: StepRow[], opId: string, answer: CodesAnswer | null): StepRow[] {
  return rows.map(row => row.op_id === opId
    ? { ...row, tmu: answer?.tmu_sum ?? '', mods: answer?.mods_sum ?? '', basic: answer?.basic_min ?? '' }
    : row)
}

// A number written out with a point and no exponent: String() gives the shortest text that reads back as the same
// number, and an exponent form ("1e-7", "1e+21") has its point moved into place ("0.0000001"), digits unchanged.
export function plainNumber(value: number): string {
  const text = String(value)
  const parts = /^(-?)(\d)(?:\.(\d+))?e([+-]\d+)$/.exec(text)
  if (!parts)
    return text
  const [, sign, lead, rest = '', exponent] = parts
  const digits = lead! + rest
  const point = 1 + Number(exponent)
  if (point <= 0)
    return `${sign}0.${'0'.repeat(-point)}${digits}`
  if (point >= digits.length)
    return sign + digits + '0'.repeat(point - digits.length)
  return `${sign}${digits.slice(0, point)}.${digits.slice(point)}`
}

// The decimal mark of a language: "." in English, "," in Spanish.
function decimalMark(locale: string): string {
  return new Intl.NumberFormat(locale).formatToParts(1.5).find(part => part.type === 'decimal')?.value ?? '.'
}

// Minutes as shown in the language on screen: the plain number with that language's decimal mark, no grouping.
export function showMinutes(value: number, locale: string): string {
  return plainNumber(value).replace('.', decimalMark(locale))
}

// An exact figure from the backend, given as decimal text ("0.6"), shown in the language on screen with every digit
// it has: only the decimal mark changes.
export function showExact(text: string, locale: string): string {
  return text.replace('.', decimalMark(locale))
}

// A step's minutes cell as shown: text that reads as a number is shown in the language on screen; anything else
// (a blank, an ambiguous "1,000", text) is shown as typed.
export function minutesCell(text: string, locale: string): string {
  const read = readMinutes(text)
  return typeof read === 'number' ? showMinutes(read, locale) : text
}

// "S10, S20" or "S10 S20" gives ["S10", "S20"].
export function readPredecessors(text: string): string[] {
  return text.split(/[\s,;]+/).filter(id => id !== '')
}

// A comma after one to three digits, the first not 0, and before exactly three ("1,000", "8,749") could be a thousands
// separator or a decimal comma, so it is not read as either (the starter's paste rule, frontend/src/lib/paste.ts).
// "0,125" can't be thousands, so it is a decimal comma.
export function isAmbiguous(text: string): boolean {
  return /^-?[1-9]\d{0,2},\d{3}$/.test(text.trim())
}

// A number as typed: "0.25", "0,25", ".5" or "2" gives the number (a minus sign too, which the reader then refuses as
// below its minimum). Anything else, a blank and an ambiguous comma included, is returned as the text typed: never a
// number. The editor refuses an ambiguous comma itself (ambiguousSteps); any other text goes to the reader, which
// refuses it and names the step.
export function readMinutes(text: string): number | string {
  const trimmed = text.trim()
  if (isAmbiguous(trimmed))
    return trimmed
  const number = trimmed.replace(',', '.')
  return /^-?(?:\d+(?:\.\d*)?|\.\d+)$/.test(number) ? Number(number) : trimmed
}

// The steps whose basic or machine run minutes have an ambiguous comma, in the order shown, with the text typed.
export function ambiguousSteps(rows: StepRow[]): { op_id: string, raw: string }[] {
  return rows.flatMap(row => [row.basic, row.machineRun].filter(isAmbiguous)
    .map(text => ({ op_id: row.op_id, raw: text.trim() })))
}

const numbered = /^S(\d+)$/

// The ids an editing session has used: every op_id in the version opened. addStep adds each id it gives out, and
// nothing removes one, so a removed step's id stays used until the editor closes.
export function usedIds(opened: Operation[]): Set<string> {
  return new Set(opened.map(op => op.op_id))
}

// The format's examples number steps 10, 20, 30 with ids S10, S20, S30. The next id is S and the first multiple of
// ten past the highest S-number in `used`, so it is never one in `used`; ids that are not S and a number are left
// out of the count.
export function nextOpId(used: ReadonlySet<string>): string {
  const highest = Math.max(0, ...[...used].map(id => Number(numbered.exec(id)?.[1] ?? 0)))
  return `S${Math.floor(highest / 10) * 10 + 10}`
}

// The next step number past the highest one, by tens.
export function nextStep(rows: StepRow[]): number {
  const highest = Math.max(0, ...rows.map(row => row.step))
  return Math.floor(highest / 10) * 10 + 10
}

// A new step at the end, with the next id (nextOpId), which is added to `used`. Nothing is picked for the user: phase,
// kind, operation and minutes start blank. Its time basis is per piece, as every new step's was before the column
// existed.
export function addStep(rows: StepRow[], used: Set<string>): StepRow[] {
  const opId = nextOpId(used)
  used.add(opId)
  return [...rows, {
    op_id: opId,
    step: nextStep(rows),
    operation: '',
    phase: '',
    kind: '',
    predecessors: '',
    basic: '',
    machineRun: '',
    timeBasis: 'per_piece',
    method: 'typed',
    codes: '',
    tmu: '',
    mods: '',
    rpm: '',
    density: '',
    lengthUnit: '',
    machineTool: '',
    stitchClass: '',
    calculator: '',
  }]
}

// Steps renumbered 10, 20, 30 by their place in the list. The op_ids never change (SPEC S2).
export function renumber(rows: StepRow[]): StepRow[] {
  return rows.map((row, i) => ({ ...row, step: (i + 1) * 10 }))
}

// Moves one step up (-1) or down (+1); at either end nothing moves.
export function moveStep(rows: StepRow[], opId: string, by: -1 | 1): StepRow[] {
  const from = rows.findIndex(row => row.op_id === opId)
  const to = from + by
  if (from < 0 || to < 0 || to >= rows.length)
    return rows
  const moved = [...rows]
  const [row] = moved.splice(from, 1)
  moved.splice(to, 0, row!)
  return renumber(moved)
}

// A removed step's id stays in any other step's predecessors, so the reader names that step when it is saved.
export function removeStep(rows: StepRow[], opId: string): StepRow[] {
  return rows.filter(row => row.op_id !== opId)
}

export function setField(rows: StepRow[], opId: string, field: string, value: unknown): StepRow[] {
  if (!['operation', 'phase', 'kind', 'predecessors', 'basic', 'machineRun', 'timeBasis', 'method', 'codes', 'rpm', 'density', 'lengthUnit', 'machineTool', 'stitchClass'].includes(field))
    return rows
  return rows.map((row) => {
    if (row.op_id !== opId)
      return row
    if (isImported(row) && (IMPORTED_LOCKED as readonly string[]).includes(field))
      return row
    const changed = { ...row, [field]: value == null ? '' : String(value) }
    // A coded step's minutes are its codes' only: they are not typed, so they are kept for the codes' answer. A step
    // moved off a time system keeps no TMU, and its minutes are typed from then on.
    if (field === 'basic' && isCoded(row.method))
      return row
    if (field === 'method' && isCoded(row.method) && !isCoded(changed.method)) {
      changed.tmu = ''
      changed.mods = ''
    }
    return changed
  })
}

// Fields that say how the old basic minutes were made. When the user types other minutes, the step's minutes are
// entered by hand from then on, so these no longer describe them and are left out.
const methodFields = ['tmu', 'elements', 'readings', 'checked', 'calculator', 'codes', 'library', 'sewing']

function operationFrom(row: StepRow, before: Operation | undefined): Operation {
  const basic = readMinutes(row.basic)
  const base: Record<string, unknown> = before
    ? { ...before }
    : { method: 'typed', time_basis: 'per_piece', source: 'entered' }
  if (isCoded(row.method)) {
    // Timed by a time system: the codes as typed, from a table of times. The backend works the TMU, the basic minutes,
    // checked and the library out from the codes when it saves, whatever is sent for them.
    for (const field of methodFields)
      delete base[field]
    base.method = row.method
    base.codes = row.codes
    base.source = 'table'
    // A GSD step sends its sewing inputs, when any is typed; no other step carries them.
    const sewing = isGsd(row.method) ? sewingOf(row) : null
    if (sewing)
      base.sewing = sewing
  }
  else if (before && (basic !== before.basic_time_min || row.method !== before.method)) {
    for (const field of methodFields)
      delete base[field]
    base.method = 'typed'
    base.source = 'entered'
  }
  // A blank machine type or stitch class leaves the field out; anything else is the text, trimmed.
  delete base.machine_tool
  delete base.stitch_class
  if (row.machineTool.trim() !== '')
    base.machine_tool = row.machineTool.trim()
  if (row.stitchClass.trim() !== '')
    base.stitch_class = row.stitchClass.trim()
  // A blank machine run time leaves the field out; anything else typed goes to the reader, which refuses text.
  delete base.machine_run_min
  if (row.machineRun.trim() !== '')
    base.machine_run_min = readMinutes(row.machineRun)
  return {
    ...base,
    op_id: row.op_id,
    step: row.step,
    phase: row.phase,
    operation: row.operation.trim(),
    kind: row.kind as Operation['kind'],
    predecessors: readPredecessors(row.predecessors),
    // The reader takes only a number here; any other text it refuses, naming the step.
    basic_time_min: basic as number,
    time_basis: row.timeBasis as Operation['time_basis'],
  } as Operation
}

// The two allowances as typed, in percent. Like minutes, they go to the reader as numbers when they read as one, and
// as the text typed otherwise, for the reader to refuse.
export interface AllowanceText { personalFatigue: string, machineDelay: string }

export function allowanceText(settings: Record<string, unknown>): AllowanceText {
  const text = (value: unknown) => (typeof value === 'number' ? plainNumber(value) : '')
  return { personalFatigue: text(settings.personal_fatigue_percent), machineDelay: text(settings.machine_delay_percent) }
}

// The whole edited sequence, sent as the next version of the one opened. A phase picked from the built-in lists that
// the sequence does not list yet is added to its phases, named in the language on screen. The settings are the
// version opened's, with the two allowances as typed, the pace level and the speed term picked.
export function buildContent(opened: SequenceFile, rows: StepRow[], note: string,
  phaseName: (key: string) => string, allowances: AllowanceText = allowanceText(opened.settings),
  paceLevel: unknown = opened.settings.pace_level, speedTerm: unknown = opened.settings.speed_term): SequenceContent {
  const { version: _version, based_on_version: _basedOn, ...sequence } = opened.sequence
  const phases = [...opened.phases]
  for (const row of rows) {
    if (row.phase !== '' && !phases.some(phase => phase.key === row.phase))
      phases.push({ key: row.phase, name: phaseName(row.phase) })
  }
  const before = new Map(opened.operations.map(op => [op.op_id, op]))
  return {
    sequence: { ...sequence, status: 'draft', note: note.trim() },
    settings: {
      ...opened.settings,
      personal_fatigue_percent: readMinutes(allowances.personalFatigue),
      machine_delay_percent: readMinutes(allowances.machineDelay),
      pace_level: paceLevel,
      speed_term: speedTerm,
    },
    phases,
    operations: rows.map(row => operationFrom(row, before.get(row.op_id) ?? row.origin)),
  }
}
