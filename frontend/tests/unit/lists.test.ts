import type { Operation, SequenceFile, StarterStep } from '@/lib/api'
import { describe, expect, it } from 'vitest'
import { addEntry, addStarter, editStarter, entryList, keyFor, matchEntry, nameIn, phaseEntries, removeEntry, renameEntry, starterNote, starterOf, starterOrigin, starterRow, storedName } from '@/lib/lists'
import { buildContent, setField, toRows } from '@/lib/steps'
import { LISTS } from './listsFixture'

const machines = entryList(LISTS, 'machine_types')
const starter = starterOf(LISTS)!.content.steps
const studies = starterOf(LISTS)!.studies

const opened: SequenceFile = {
  created_at: '2027-01-05T10:00:00Z',
  sequence: { key: 'tee', product_name: 'Tee', status: 'draft', version: 1, based_on_version: null },
  settings: { settings_version: 1 },
  phases: [{ key: 'assembly', name: 'Assembly' }],
  operations: [{ op_id: 'S10', step: 10, phase: 'assembly', operation: 'Join', kind: 'manual', predecessors: [], method: 'typed', basic_time_min: 0.2, time_basis: 'per_piece', source: 'entered', machine_tool: 'Overlock' } as Operation],
}

describe('a list entry', () => {
  it('is named in the language on screen, and found by its name in either language, case and spaces ignored', () => {
    const entry = machines[1]!
    expect([nameIn(entry, 'en'), nameIn(entry, 'es')]).toEqual(['Single-needle lockstitch', 'Recta de una aguja'])
    expect(matchEntry(machines, '  recta  de una AGUJA ')).toBe(entry)
    expect(matchEntry(machines, 'single-needle lockstitch')).toBe(entry)
    expect(matchEntry(machines, 'Walking foot')).toBeUndefined()
    expect(matchEntry(machines, '  ')).toBeUndefined()
  })

  it('gets a key made from its English name, unique in its list', () => {
    expect(keyFor('Cut & strip', [])).toBe('cut_strip')
    expect(keyFor('Overlock', ['overlock', 'overlock_2'])).toBe('overlock_3')
    expect(keyFor('Ñandú', [])).toBe('nandu')
    expect(keyFor('###', [])).toBe('entry')
  })

  it('is added at the end, renamed in one language, and removed, the others unchanged', () => {
    const added = addEntry(machines, 'Overlock ', 'Remalladora')
    expect(added.at(-1)).toEqual({ key: 'overlock_2', en: 'Overlock ', es: 'Remalladora' })
    expect(added.slice(0, -1)).toEqual(machines)
    const renamed = renameEntry(added, 'overlock', { es: 'Remalladora de 3 hilos' })
    expect(renamed[0]).toEqual({ key: 'overlock', en: 'Overlock', es: 'Remalladora de 3 hilos' })
    expect(removeEntry(renamed, 'overlock').map(entry => entry.key)).toEqual(['single_needle_lockstitch', 'manual_table', 'overlock_2'])
  })

  it('of the two phase lists is offered together', () => {
    expect(phaseEntries(LISTS).map(entry => entry.key)).toEqual(['assembly', 'attachment', 'hemming', 'kitting'])
  })
})

describe('a starter step', () => {
  it('added here has no study, its machine type is an estimate, and its SMV is sent as typed when not a number', () => {
    const fields = { en: 'Press', es: 'Planchar', phase: 'assembly', machineType: 'manual_table', kind: 'manual', minutes: '0,5' }
    const [added] = addStarter([], fields)
    expect(added).toEqual({ key: 'press', study: null, en: 'Press', es: 'Planchar', phase: 'assembly', machine_type: 'manual_table', machine_type_from: 'estimate', kind: 'manual', smv: 0.5 })
    expect(addStarter([], { ...fields, machineType: '', minutes: '' })[0]).toMatchObject({ machine_type: null, machine_type_from: null, smv: '' })
    expect(addStarter([], { ...fields, minutes: '1,000' })[0]!.smv).toBe('1,000')
  })

  it('retimed keeps the SMV its study prints, and says it was changed here', () => {
    const [step] = editStarter(starter, 's1', { minutes: '0.4', en: 'Join shoulders' })
    expect(step).toEqual({ ...starter[0], en: 'Join shoulders', smv: 0.4 })
    expect(starterOrigin(starter[0]!)).toBe('study')
    expect(starterOrigin(step as StarterStep)).toBe('changed')
    expect(starterOrigin(starter[2]!)).toBe('added')
  })

  it('becomes a step timed by estimate, source estimated, with the basic minutes worked back from its SMV, its phase, kind, machine type by its English name and its source in notes', () => {
    // Trim threads: 0.3 SMV, manual, at 15%: the backend's 0.3 ÷ 1.15, stored to 5 places.
    const note = starterNote(starter[1]!, studies)
    expect(note).toBe('Starter step: Someone 2020, MJ 1(1), estimate')
    const row = starterRow(starter[1]!, 'S20', 20, machines, 'es', 0.26087, note)
    expect(row).toMatchObject({ op_id: 'S20', step: 20, operation: 'Cortar hilos', phase: 'hemming', kind: 'manual', basic: '0.26087', method: 'estimate', machineTool: 'Manual table' })
    const rows = [...toRows(opened.operations), row]
    const content = buildContent(opened, rows, 'From the starter library', key => key)
    expect(content.operations[1]).toEqual({ op_id: 'S20', step: 20, phase: 'hemming', operation: 'Cortar hilos', kind: 'manual', predecessors: [], method: 'estimate', basic_time_min: 0.26087, time_basis: 'per_piece', source: 'estimated', machine_tool: 'Manual table', notes: 'Starter step: Someone 2020, MJ 1(1), estimate' })
    // Edited afterwards like any step: new minutes typed make its minutes entered by hand.
    const retimed = buildContent(opened, setField(rows, 'S20', 'basic', '0.5'), 'Retimed', key => key)
    expect(retimed.operations[1]).toMatchObject({ method: 'typed', source: 'entered', basic_time_min: 0.5 })
  })

  it('added on this install says so in its note', () => {
    expect(starterNote(starter[2]!, studies)).toBe('Starter step: added on this install, estimate')
  })

  it('with a machine type the list no longer holds keeps its key as the machine type', () => {
    expect(starterRow({ ...starter[0]!, machine_type: 'gone' }, 'S20', 20, machines, 'en', 0.28, '').machineTool).toBe('gone')
    expect(starterRow(starter[2]!, 'S20', 20, machines, 'en', 0.21739, '').machineTool).toBe('')
  })
})

describe('a step\'s machine type and stitch class', () => {
  it('are sent as the text, trimmed, and left out when blank', () => {
    let rows = toRows(opened.operations)
    expect(rows[0]!.machineTool).toBe('Overlock')
    rows = setField(rows, 'S10', 'stitchClass', ' 504 three-thread overedge ')
    expect(buildContent(opened, rows, 'n', key => key).operations[0]).toMatchObject({ machine_tool: 'Overlock', stitch_class: '504 three-thread overedge' })
    rows = setField(setField(rows, 'S10', 'machineTool', ''), 'S10', 'stitchClass', '  ')
    const sent = buildContent(opened, rows, 'n', key => key).operations[0]!
    expect('machine_tool' in sent || 'stitch_class' in sent).toBe(false)
  })

  it('from a list are stored by the entry\'s English name whatever the language typed in, and a value outside the list as typed', () => {
    expect(storedName(machines, ' mesa  MANUAL ')).toBe('Manual table')
    expect(storedName(machines, 'Recta de una aguja')).toBe('Single-needle lockstitch')
    expect(storedName(entryList(LISTS, 'stitch_classes'), '504 sobrehilado de tres hilos')).toBe('504 three-thread overedge')
    expect(storedName(machines, ' Walking foot ')).toBe('Walking foot')
  })
})
