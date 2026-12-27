import type { Operation, SequenceFile } from '@/lib/api'
import { describe, expect, it } from 'vitest'
import { addStep, allowanceText, ambiguousSteps, buildContent, isAmbiguous, isCoded, setCodesAnswer, minutesCell, moveStep, nextOpId, nextStep, plainNumber, readMinutes, readPredecessors, removeStep, setField, sewingOf, showExact, showMinutes, toRows, usedIds } from '@/lib/steps'

function op(op_id: string, step: number, extra: Partial<Operation> = {}): Operation {
  return {
    op_id,
    step,
    phase: 'assembly',
    operation: `Step ${op_id}`,
    kind: 'manual',
    predecessors: [],
    method: 'typed',
    basic_time_min: 0.2,
    time_basis: 'per_piece',
    source: 'entered',
    ...extra,
  }
}

function opened(operations: Operation[]): SequenceFile {
  return {
    created_at: '2027-01-05T10:00:00Z',
    sequence: { key: 'tee', product_name: 'Tee', category: 'Apparel', language: 'en', version: 3, based_on_version: 2, status: 'released', note: 'Old note' },
    settings: { settings_version: 1, pace_level: 'MTM100', personal_fatigue_percent: 15, machine_delay_percent: 5 },
    phases: [{ key: 'assembly', name: 'Assembly' }],
    operations,
  }
}

const names = (key: string) => `name of ${key}`

describe('new steps take the next free id and number, by the format examples\' tens', () => {
  it('after S10 and S20 comes S30, step 30', () => {
    const rows = toRows([op('S10', 10), op('S20', 20)])
    expect(addStep(rows, usedIds([op('S10', 10), op('S20', 20)])).at(-1)).toEqual({ op_id: 'S30', step: 30, operation: '', phase: '', kind: '', predecessors: '', basic: '', machineRun: '', timeBasis: 'per_piece', method: 'typed', codes: '', tmu: '', mods: '', rpm: '', density: '', lengthUnit: '', machineTool: '', stitchClass: '', calculator: '' })
  })

  it('an id a step of the version opened had is not given to a new step after it is removed', () => {
    const first = [op('S10', 10), op('S20', 20), op('S30', 30)]
    const used = usedIds(first)
    const rows = removeStep(toRows(first), 'S30')
    expect(addStep(rows, used).at(-1)!.op_id).toBe('S40')
  })

  it('an id given out in the session is never given again after its step is removed', () => {
    const first = [op('S10', 10)]
    const used = usedIds(first)
    // The reviewer's sequence: add S20, add S30 depending on S20, remove S20, add a step.
    let rows = addStep(toRows(first), used)
    rows = setField(addStep(rows, used), 'S30', 'predecessors', 'S20')
    rows = addStep(removeStep(rows, 'S20'), used)
    expect(rows.map(row => row.op_id)).toEqual(['S10', 'S30', 'S40'])
    // The highest id given out, removed while another step depends on it: the next step does not take it.
    rows = setField(rows, 'S10', 'predecessors', 'S40')
    rows = addStep(removeStep(rows, 'S40'), used)
    expect(rows.map(row => row.op_id)).toEqual(['S10', 'S30', 'S50'])
    expect(rows[0]!.predecessors).toBe('S40')
  })

  it('ids that are not S and a number are left out of the count, and the next id is the next ten past the highest', () => {
    expect(nextOpId(new Set(['A7', 'S15']))).toBe('S20')
    expect(nextOpId(new Set(['S5']))).toBe('S10')
    expect(nextOpId(new Set(['S10', 'S5', 'S20x']))).toBe('S20')
  })

  it('the step number goes past the highest by tens', () => {
    expect(nextStep(toRows([op('S10', 10), op('S20', 25)]))).toBe(30)
    expect(nextStep(toRows([op('A', 1), op('B', 3)]))).toBe(10)
    expect(nextStep([])).toBe(10)
  })

  it('nothing is picked for the user in a new step', () => {
    const row = addStep([], new Set()).at(-1)!
    expect([row.phase, row.kind, row.operation, row.basic, row.predecessors]).toEqual(['', '', '', '', ''])
  })
})

describe('reordering', () => {
  const rows = toRows([op('S10', 10), op('S20', 20), op('S30', 30)])

  it('renumbers step by place and never changes an op_id', () => {
    const moved = moveStep(rows, 'S30', -1)
    expect(moved.map(row => [row.op_id, row.step])).toEqual([['S10', 10], ['S30', 20], ['S20', 30]])
  })

  it('moves nothing past either end', () => {
    expect(moveStep(rows, 'S10', -1)).toBe(rows)
    expect(moveStep(rows, 'S30', 1)).toBe(rows)
    expect(moveStep(rows, 'S99', 1)).toBe(rows)
  })
})

describe('typed values', () => {
  it.each([
    ['S10, S20', ['S10', 'S20']],
    ['S10 S20', ['S10', 'S20']],
    [' S10;S20 ,', ['S10', 'S20']],
    ['', []],
  ])('predecessors "%s" read as %j', (text, ids) => {
    expect(readPredecessors(text)).toEqual(ids)
  })

  it.each([
    ['0.25', 0.25],
    ['0,25', 0.25],
    [' 2 ', 2],
    ['.5', 0.5],
    ['-0.1', -0.1],
    // Not numbers: sent as typed, so the reader refuses them and names the step. A blank is never 0.
    ['', ''],
    ['   ', ''],
    ['abc', 'abc'],
    ['1,000.5', '1,000.5'],
    // A comma before one, two or more than three digits is a decimal comma.
    ['1,5', 1.5],
    ['1,25', 1.25],
    ['1,2500', 1.25],
    // Before exactly three digits it could be thousands or a decimal: never read as a number.
    ['1,000', '1,000'],
    [' 8,749 ', '8,749'],
    // A leading 0 can't start a thousands group, so "0,125" is a decimal comma.
    ['0,125', 0.125],
  ])('minutes "%s" read as %j', (text, value) => {
    expect(readMinutes(text)).toBe(value)
  })

  it.each([
    ['1,000', true],
    ['8,749', true],
    ['-1,000', true],
    ['123,456', true],
    ['1,5', false],
    ['1,25', false],
    ['1,2500', false],
    ['1234,567', false],
    ['0,125', false],
    ['1.000', false],
  ])('"%s" is ambiguous: %s', (text, ambiguous) => {
    expect(isAmbiguous(text)).toBe(ambiguous)
  })

  it('names each step whose minutes are ambiguous, with the text typed', () => {
    let rows = toRows([op('S10', 10), op('S20', 20), op('S30', 30)])
    rows = setField(rows, 'S10', 'basic', '1,000')
    rows = setField(rows, 'S30', 'basic', ' 8,749')
    rows = setField(rows, 'S20', 'basic', '1,5')
    expect(ambiguousSteps(rows)).toEqual([{ op_id: 'S10', raw: '1,000' }, { op_id: 'S30', raw: '8,749' }])
  })

  it('a grid edit changes only its own row and field, and a cleared cell is blank', () => {
    const rows = toRows([op('S10', 10), op('S20', 20)])
    const changed = setField(rows, 'S20', 'basic', null)
    expect(changed[1]!.basic).toBe('')
    expect(changed[0]).toEqual(rows[0])
    expect(setField(rows, 'S20', 'op_id', 'X')).toBe(rows)
  })
})

describe('stored minutes written out and shown', () => {
  it.each([
    [1e-7, '0.0000001'],
    [1.5e-7, '0.00000015'],
    [0.25, '0.25'],
    [2, '2'],
    [1e21, '1000000000000000000000'],
    [-2.5e-8, '-0.000000025'],
  ])('%s is written %s, which reads back as the same number', (value, text) => {
    expect(plainNumber(value)).toBe(text)
    expect(readMinutes(text)).toBe(value)
  })

  it.each([1e-7, 0.25])('an untouched step with %s minutes keeps them and how they were made', (value) => {
    const timed = op('S10', 10, { method: 'timed', source: 'measured', tmu: 833, basic_time_min: value })
    const source = opened([timed])
    expect(buildContent(source, toRows([timed]), 'x', names).operations[0]).toEqual(timed)
  })

  it('minutes show with the decimal mark of the language on screen, never grouped', () => {
    expect(showMinutes(0.25, 'en')).toBe('0.25')
    expect(showMinutes(0.25, 'es')).toBe('0,25')
    expect(showMinutes(1234.5, 'es')).toBe('1234,5')
    expect(minutesCell('0.25', 'es')).toBe('0,25')
    expect(minutesCell('0,4', 'en')).toBe('0.4')
    expect(minutesCell('', 'es')).toBe('')
    expect(minutesCell('1,000', 'en')).toBe('1,000')
    expect(minutesCell('abc', 'es')).toBe('abc')
  })
})

describe('the content saved as the next version', () => {
  it('is the whole edited sequence, based on the version opened, with the note', () => {
    const source = opened([op('S10', 10), op('S20', 20, { predecessors: ['S10'], kind: 'machine_held', crew_size: 2 })])
    let rows = toRows(source.operations)
    rows = addStep(rows, usedIds(source.operations))
    rows = setField(rows, 'S30', 'operation', '  Hem bottom ')
    rows = setField(rows, 'S30', 'phase', 'hemming')
    rows = setField(rows, 'S30', 'kind', 'manual')
    rows = setField(rows, 'S30', 'predecessors', 'S20')
    rows = setField(rows, 'S30', 'basic', '0,3')
    rows = moveStep(rows, 'S20', -1)

    const content = buildContent(source, rows, ' Hem added ', names)
    expect(content.sequence).toEqual({ key: 'tee', product_name: 'Tee', category: 'Apparel', language: 'en', status: 'draft', note: 'Hem added' })
    expect(content.settings).toEqual(source.settings)
    expect(content.phases).toEqual([{ key: 'assembly', name: 'Assembly' }, { key: 'hemming', name: 'name of hemming' }])
    expect(content.operations).toEqual([
      op('S20', 10, { predecessors: ['S10'], kind: 'machine_held', crew_size: 2 }),
      op('S10', 20),
      { op_id: 'S30', step: 30, phase: 'hemming', operation: 'Hem bottom', kind: 'manual', predecessors: ['S20'], method: 'typed', basic_time_min: 0.3, time_basis: 'per_piece', source: 'entered' },
    ])
  })

  it('keeps a blank number blank, for the reader to refuse', () => {
    const source = opened([op('S10', 10)])
    const rows = setField(toRows(source.operations), 'S10', 'basic', '')
    expect(buildContent(source, rows, 'x', names).operations[0]!.basic_time_min).toBe('')
  })

  it('a retyped minute is entered by hand from then on; an unchanged one keeps how it was made', () => {
    const timed = op('S10', 10, { method: 'timed', source: 'measured', tmu: 833, elements: 14, checked: false, machine_run_min: 0 })
    const source = opened([timed])
    const same = buildContent(source, setField(toRows([timed]), 'S10', 'basic', '0.20'), 'x', names)
    expect(same.operations[0]).toEqual(timed)
    const retimed = buildContent(source, setField(toRows([timed]), 'S10', 'basic', '0.3'), 'x', names)
    expect(retimed.operations[0]).toEqual(op('S10', 10, { method: 'typed', source: 'entered', machine_run_min: 0, basic_time_min: 0.3 }))
  })

  it('leaves a removed step\'s id in another step\'s predecessors, so the reader names that step', () => {
    const source = opened([op('S10', 10), op('S20', 20, { predecessors: ['S10'] })])
    const rows = removeStep(toRows(source.operations), 'S10')
    expect(buildContent(source, rows, 'x', names).operations).toEqual([op('S20', 20, { predecessors: ['S10'] })])
  })
})

describe('machine run time, time basis and the allowances', () => {
  it('a step\'s machine run time and time basis go to the grid as text and come back as they were', () => {
    const source = opened([op('S10', 10, { machine_run_min: 1e-7, time_basis: 'per_bundle' }), op('S20', 20)])
    const rows = toRows(source.operations)
    expect(rows.map(row => [row.machineRun, row.timeBasis])).toEqual([['0.0000001', 'per_bundle'], ['', 'per_piece']])
    expect(buildContent(source, rows, 'x', names).operations).toEqual(source.operations)
  })

  it('a cleared machine run time leaves the field out; text that is not a number goes to the reader as typed', () => {
    const source = opened([op('S10', 10, { machine_run_min: 0.5 })])
    const cleared = buildContent(source, setField(toRows(source.operations), 'S10', 'machineRun', ''), 'x', names)
    expect('machine_run_min' in cleared.operations[0]!).toBe(false)
    const typed = buildContent(source, setField(toRows(source.operations), 'S10', 'machineRun', 'abc'), 'x', names)
    expect(typed.operations[0]!.machine_run_min).toBe('abc')
  })

  it('the allowances are read as typed, a comma or a point, and a blank goes to the reader as blank', () => {
    const source = opened([op('S10', 10)])
    const rows = toRows(source.operations)
    expect(allowanceText(source.settings)).toEqual({ personalFatigue: '15', machineDelay: '5' })
    expect(buildContent(source, rows, 'x', names, { personalFatigue: '12,5', machineDelay: '' }).settings)
      .toEqual({ ...source.settings, personal_fatigue_percent: 12.5, machine_delay_percent: '' })
  })

  it('an ambiguous comma in machine run minutes is flagged, naming the step', () => {
    const rows = setField(toRows([op('S10', 10)]), 'S10', 'machineRun', '1,000')
    expect(ambiguousSteps(rows)).toEqual([{ op_id: 'S10', raw: '1,000' }])
  })

  it('an exact figure keeps every digit and takes the language\'s decimal mark', () => {
    expect(showExact('0.600', 'en')).toBe('0.600')
    expect(showExact('0.600', 'es')).toBe('0,600')
    expect(showExact('30000', 'es')).toBe('30000')
  })
})

describe('a step timed by a time system', () => {
  const coded = op('S10', 10, { method: 'MTM-SD', codes: '2×KA KB', tmu: 311, basic_time_min: 0.1866, checked: true, source: 'table' })
  const answer = (tmu: string, basic: string) => ({
    system: 'MTM-SD' as const,
    pace_level: 'BSI100' as const,
    library: { name: 'L', version: '1' },
    codes: [],
    tmu_sum: tmu,
    minutes_per_tmu: '0.0005',
    basic_min: basic,
  })

  it('is one of the seven systems with codes, by its whole name', () => {
    expect(['MTM-1', 'MTM-SD', 'MTM-MEK', 'MTM-2', 'GSD', 'BasicMOST', 'MODAPTS'].every(isCoded)).toBe(true)
    expect(['typed', 'timed', 'gsd', 'modapts', 'Basic MOST', 'MOST', 'MTM', 'mtm-sd', ''].some(isCoded)).toBe(false)
  })

  it('opens with its codes, its stored TMU and its basic minutes', () => {
    expect(toRows([coded])[0]).toMatchObject({ method: 'MTM-SD', codes: '2×KA KB', tmu: '311', basic: '0.1866' })
    expect(toRows([op('S20', 20, { tmu: 833, method: 'estimate' })])[0]!.tmu).toBe('')
    // A MODAPTS step opens with its stored TMU; its MODs come with the backend's answer for its codes.
    expect(toRows([op('S30', 30, { tmu: 43, method: 'MODAPTS', codes: 'M3G1M2P2A4' })])[0]).toMatchObject({ tmu: '43', mods: '' })
  })

  it('takes its figures from the backend\'s answer, and none when its codes were refused', () => {
    const rows = toRows([coded])
    expect(setCodesAnswer(rows, 'S10', answer('311', '0.1555'))[0]).toMatchObject({ tmu: '311', basic: '0.1555' })
    expect(setCodesAnswer(rows, 'S10', null)[0]).toMatchObject({ tmu: '', basic: '' })
  })

  it('on a MODAPTS step takes its MODs from the backend\'s answer too, and none when its codes were refused', () => {
    const rows = toRows([op('S10', 10, { method: 'MODAPTS', codes: 'M3G1M2P2A4', tmu: 43, basic_time_min: 0.0258 })])
    const modapts = { ...answer('43', '0.0258'), system: 'MODAPTS' as const, mods_sum: '12' }
    expect(setCodesAnswer(rows, 'S10', modapts)[0]).toMatchObject({ tmu: '43', mods: '12', basic: '0.0258' })
    expect(setCodesAnswer(rows, 'S10', null)[0]).toMatchObject({ tmu: '', mods: '', basic: '' })
  })

  it('keeps its basic minutes when they are typed over, and drops its TMU when it leaves the time system', () => {
    const rows = toRows([coded])
    expect(setField(rows, 'S10', 'basic', '9')[0]!.basic).toBe('0.1866')
    const typed = setField(rows, 'S10', 'method', 'typed')[0]!
    expect([typed.method, typed.tmu, typed.basic]).toEqual(['typed', '', '0.1866'])
    expect(setField([typed], 'S10', 'basic', '0.2')[0]!.basic).toBe('0.2')
  })

  it('is sent with its codes, from a table, and the pace level picked; the backend works out the rest', () => {
    const rows = setField(toRows([coded]), 'S10', 'codes', 'KB 2xKA')
    const content = buildContent(opened([coded]), rows, 'Recoded', names, undefined, 'BSI100')
    expect(content.settings.pace_level).toBe('BSI100')
    const sent = content.operations[0]!
    expect([sent.method, sent.codes, sent.source]).toEqual(['MTM-SD', 'KB 2xKA', 'table'])
    expect('tmu' in sent || 'checked' in sent).toBe(false)
  })

  it('moved to typed minutes is sent with no codes, no TMU and no check', () => {
    const rows = setField(toRows([coded]), 'S10', 'method', 'typed')
    const sent = buildContent(opened([coded]), rows, 'Typed', names).operations[0]!
    expect([sent.method, sent.source, sent.basic_time_min]).toEqual(['typed', 'entered', 0.1866])
    expect(['codes', 'tmu', 'checked'].filter(field => field in sent)).toEqual([])
  })

  it('a typed step picked into a time system is sent with its codes, blank ones too, for the backend to refuse', () => {
    const rows = setField(toRows([op('S10', 10)]), 'S10', 'method', 'MTM-1')
    const sent = buildContent(opened([op('S10', 10)]), rows, 'Coded', names).operations[0]!
    expect([sent.method, sent.codes]).toEqual(['MTM-1', ''])
  })

  it('keeps the pace level opened when none is picked', () => {
    expect(buildContent(opened([coded]), toRows([coded]), 'Same', names).settings.pace_level).toBe('MTM100')
  })
})

// A GSD step's sewing inputs (SPEC S3): read from the file, typed, and sent only on a GSD step.
describe('a GSD step\'s sewing inputs', () => {
  const sewn = op('S10', 10, { method: 'GSD', codes: 'S4MA', sewing: { rpm: 2000, stitches_per_length: 15, length_unit: 'in' }, tmu: 77.6, basic_time_min: 0.04656, checked: true, source: 'table' })

  it('open as typed text and go back unchanged', () => {
    expect(toRows([sewn])[0]).toMatchObject({ rpm: '2000', density: '15', lengthUnit: 'in' })
    expect(buildContent(opened([sewn]), toRows([sewn]), 'x', names).operations[0]!.sewing).toEqual(sewn.sewing)
  })

  it('send a comma as a decimal, leave a blank out for the backend to name, and none when all are blank', () => {
    const rows = setField(setField(toRows([sewn]), 'S10', 'density', '15,5'), 'S10', 'lengthUnit', '')
    expect(sewingOf(rows[0]!)).toEqual({ rpm: 2000, stitches_per_length: 15.5 })
    const blank = setField(setField(rows, 'S10', 'rpm', ''), 'S10', 'density', ' ')
    expect(sewingOf(blank[0]!)).toBeNull()
    expect(buildContent(opened([sewn]), blank, 'x', names).operations[0]).not.toHaveProperty('sewing')
  })

  it('leave with the step when it moves off GSD', () => {
    const moved = buildContent(opened([sewn]), setField(toRows([sewn]), 'S10', 'method', 'MTM-SD'), 'x', names).operations[0]!
    expect(moved).not.toHaveProperty('sewing')
    const typed = buildContent(opened([sewn]), setField(toRows([sewn]), 'S10', 'method', 'typed'), 'x', names).operations[0]!
    expect(typed).not.toHaveProperty('sewing')
  })

  it('the speed term picked is saved with the settings', () => {
    expect(buildContent(opened([sewn]), toRows([sewn]), 'x', names, undefined, 'MTM100', 'high_speed_factor').settings.speed_term).toBe('high_speed_factor')
  })
})
