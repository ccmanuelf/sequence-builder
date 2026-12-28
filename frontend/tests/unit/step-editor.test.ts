import type { SequenceFile } from '@/lib/api'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createApp, h, nextTick } from 'vue'
import { i18n } from '@/i18n'
import StepEditor from '@/screens/StepEditor.vue'
import { withLists } from './listsFixture'
import { setSession } from '@/lib/session'
import { SOLO } from './sessionFixture'

// The editor mounted with Vue and the real AG Grid, in jsdom. Cells are edited the way a click and typing edit them,
// and the test reads the request the editor sends. Only fetch is replaced; the backend's own answers are checked in
// backend/tests and through the browser in tests/e2e/editor.spec.ts.

const opened: SequenceFile = {
  created_at: '2027-01-05T10:00:00Z',
  sequence: { key: 'tee', product_name: 'Tee', status: 'draft', version: 1, based_on_version: null },
  settings: { settings_version: 1 },
  phases: [{ key: 'assembly', name: 'Assembly' }],
  operations: [{ op_id: 'S10', step: 10, phase: 'assembly', operation: 'Join shoulders', kind: 'machine_held', predecessors: [], method: 'typed', basic_time_min: 0.25, time_basis: 'per_piece', source: 'entered' }],
}

const settle = () => new Promise(resolve => setTimeout(resolve, 60))

const three: SequenceFile = {
  ...opened,
  operations: [
    opened.operations[0]!,
    { op_id: 'S20', step: 20, phase: 'assembly', operation: 'Set sleeves', kind: 'manual', predecessors: ['S10'], method: 'typed', basic_time_min: 1.125, time_basis: 'per_piece', source: 'entered' },
    { op_id: 'S30', step: 30, phase: 'assembly', operation: 'Close sides', kind: 'machine_held', predecessors: ['S10'], method: 'typed', basic_time_min: 1e-7, time_basis: 'per_piece', source: 'entered' },
  ],
}

// What the editor asks for as it opens: the loaded libraries (none here, unless a test answers otherwise).
function opening() {
  return vi.fn(async (path: string, _init?: RequestInit) => new Response(path === '/api/libraries' ? '[]' : '{}', { status: path === '/api/libraries' ? 200 : 404 }))
}

async function mountEditor(source: SequenceFile = opened, onCancel: () => void = () => {}, backend: ReturnType<typeof vi.fn> = opening()) {
  // The lists the editor asks for as it opens are answered here, so `backend` sees only the calls a test is about.
  vi.stubGlobal('fetch', vi.fn(withLists(backend as (path: string, init?: RequestInit) => Promise<Response>)))
  const host = document.createElement('div')
  document.body.append(host)
  const app = createApp({ render: () => h(StepEditor, { productKey: 'tee', opened: source, next: 2, onCancel }) }).use(i18n)
  app.mount(host)
  await settle()
  return { host, unmount: () => app.unmount() }
}

function cell(host: HTMLElement, opId: string, col: string) {
  const found = host.querySelector<HTMLElement>(`[row-id="${opId}"] [col-id="${col}"]`)
  if (!found)
    throw new Error(`no cell ${opId} ${col}`)
  return found
}

// A click on a cell: it takes focus, then the grid opens its editor (one click edits, grid-theme.js).
async function open(host: HTMLElement, opId: string, col: string) {
  const target = cell(host, opId, col)
  target.focus()
  target.dispatchEvent(new MouseEvent('mousedown', { bubbles: true, detail: 1 }))
  target.dispatchEvent(new MouseEvent('click', { bubbles: true, detail: 1 }))
  await settle()
  return target
}

async function type(host: HTMLElement, opId: string, col: string, text: string) {
  const input = (await open(host, opId, col)).querySelector('input')!
  input.value = text
  input.dispatchEvent(new Event('input', { bubbles: true }))
  input.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', code: 'Enter', bubbles: true }))
  await settle()
}

async function pick(host: HTMLElement, opId: string, col: string, value: string) {
  const select = (await open(host, opId, col)).querySelector('select')!
  select.value = value
  select.dispatchEvent(new Event('change', { bubbles: true }))
  await settle()
}

// The rows in the order the grid shows them: by their row index, which is what the grid lays out by.
function shownOrder(host: HTMLElement) {
  return [...host.querySelectorAll('[row-id]')]
    .sort((a, b) => Number(a.getAttribute('row-index')) - Number(b.getAttribute('row-index')))
    .map(row => [row.getAttribute('row-id'), row.querySelector('[col-id="step"]')?.textContent])
}

function button(host: HTMLElement, name: string) {
  const found = [...host.querySelectorAll('button')].find(b => b.textContent?.trim() === name)
  if (!found)
    throw new Error(`no button ${name}`)
  return found
}

async function submit(host: HTMLElement, text: string) {
  const note = host.querySelector<HTMLInputElement>('form input')!
  note.value = text
  note.dispatchEvent(new Event('input'))
  await nextTick()
  host.querySelector('form')!.dispatchEvent(new Event('submit'))
  await settle()
}

function select(host: HTMLElement, opId: string) {
  cell(host, opId, 'operation').closest('[row-id]')!.querySelector<HTMLElement>('[col-id="step"]')!.click()
}

const saved = () => vi.fn(async (_path: string, _init: RequestInit) => new Response(JSON.stringify({ sequence: { version: 2 } }), { status: 201 }))

let mounted: { unmount: () => void } | undefined
// The one user of solo mode, Admin, as the app reads it before any screen shows (App.vue).
beforeEach(() => setSession(SOLO))
afterEach(() => {
  mounted?.unmount()
  mounted = undefined
  vi.unstubAllGlobals()
  i18n.global.locale.value = 'en'
})

describe('the step editor, with the real grid', () => {
  it('sends a new step, its predecessor, a picked phase and the new order as the next version', async () => {
    const editor = await mountEditor()
    mounted = editor
    const { host } = editor
    button(host, 'Add a step').click()
    await settle()
    await type(host, 'S20', 'operation', 'Set sleeves')
    await pick(host, 'S20', 'phase', 'attachment')
    await pick(host, 'S20', 'kind', 'manual')
    await type(host, 'S20', 'predecessors', 'S10')
    await type(host, 'S20', 'basic', '0,4')
    expect(cell(host, 'S20', 'phase').textContent).toBe('Attachment')
    expect(cell(host, 'S20', 'kind').textContent).toBe('Manual')

    // The new step is selected, so Move up acts on it; steps renumber and the ids stay.
    button(host, 'Move up').click()
    await settle()
    expect(shownOrder(host)).toEqual([['S20', '10'], ['S10', '20']])

    const sent = vi.fn(async (_path: string, _init: RequestInit) => new Response(JSON.stringify({ sequence: { version: 2 } }), { status: 201 }))
    vi.stubGlobal('fetch', sent)
    const note = host.querySelector<HTMLInputElement>('form input')!
    note.value = 'Sleeves added'
    note.dispatchEvent(new Event('input'))
    await nextTick()
    host.querySelector('form')!.dispatchEvent(new Event('submit'))
    await settle()

    expect(sent).toHaveBeenCalledTimes(1)
    expect(sent.mock.calls[0]![0]).toBe('/api/products/tee/versions')
    const body = JSON.parse(String(sent.mock.calls[0]![1].body))
    expect(body.based_on_version).toBe(1)
    expect(body.content.sequence.note).toBe('Sleeves added')
    expect(body.content.phases).toEqual([{ key: 'assembly', name: 'Assembly' }, { key: 'attachment', name: 'Attachment' }])
    expect(body.content.operations.map((op: { op_id: string, step: number }) => [op.op_id, op.step])).toEqual([['S20', 10], ['S10', 20]])
    expect(body.content.operations[0]).toEqual({ op_id: 'S20', step: 10, phase: 'attachment', operation: 'Set sleeves', kind: 'manual', predecessors: ['S10'], method: 'typed', basic_time_min: 0.4, time_basis: 'per_piece', source: 'entered' })
  })

  it('sends a cleared number as blank, shows each message of the refusal as the backend gave it, and stays open', async () => {
    const editor = await mountEditor()
    mounted = editor
    const { host } = editor
    await type(host, 'S10', 'basic', '')
    const sent = vi.fn(async (_path: string, _init: RequestInit) => new Response(JSON.stringify({ errors: ["S10: basic_time_min: '' is not of type 'number'"] }), { status: 422 }))
    vi.stubGlobal('fetch', sent)
    const note = host.querySelector<HTMLInputElement>('form input')!
    note.value = 'Blank minutes'
    note.dispatchEvent(new Event('input'))
    await nextTick()
    host.querySelector('form')!.dispatchEvent(new Event('submit'))
    await settle()
    // The cleared cell goes to the reader as blank, never as 0.
    expect(JSON.parse(String(sent.mock.calls[0]![1].body)).content.operations[0].basic_time_min).toBe('')
    const errors = host.querySelector('[data-testid="editor-errors"]')!
    expect(errors.textContent).toContain('Version 2 was not saved.')
    expect([...errors.querySelectorAll('li')].map(li => li.textContent)).toEqual(["S10: basic_time_min: '' is not of type 'number'"])
    expect(host.querySelector('[data-testid="step-grid"]')).not.toBeNull()
  })

  it('sends the steps without the one removed and with one moved down, renumbered, ids and minutes kept', async () => {
    const editor = await mountEditor(three)
    mounted = editor
    const { host } = editor
    select(host, 'S20')
    await settle()
    button(host, 'Remove step').click()
    await settle()
    expect(host.querySelector('[row-id="S20"]')).toBeNull()
    select(host, 'S10')
    await settle()
    button(host, 'Move down').click()
    await settle()
    expect(shownOrder(host)).toEqual([['S30', '10'], ['S10', '20']])

    const sent = saved()
    vi.stubGlobal('fetch', sent)
    await submit(host, 'Sleeves out, sides first')
    expect(sent).toHaveBeenCalledTimes(1)
    const body = JSON.parse(String(sent.mock.calls[0]![1].body))
    expect(body.based_on_version).toBe(1)
    // The removed step's id stays nowhere but in S30's predecessors, which did not name it; the untouched minutes,
    // 1e-7 included, go back as the numbers they were.
    expect(body.content.operations).toEqual([
      { ...three.operations[2], step: 10 },
      { ...three.operations[0], step: 20 },
    ])
  })

  it('a cancel sends nothing and tells the page to close the editor', async () => {
    const cancelled = vi.fn()
    const editor = await mountEditor(three, cancelled)
    mounted = editor
    const { host } = editor
    const sent = saved()
    vi.stubGlobal('fetch', sent)
    await type(host, 'S10', 'operation', 'Join shoulders twice')
    select(host, 'S20')
    await settle()
    button(host, 'Remove step').click()
    await settle()
    button(host, 'Cancel').click()
    await settle()
    expect(cancelled).toHaveBeenCalledTimes(1)
    expect(sent).not.toHaveBeenCalled()
  })

  it('refuses an ambiguous comma itself, naming the step, and sends nothing', async () => {
    const editor = await mountEditor(three)
    mounted = editor
    const { host } = editor
    await type(host, 'S20', 'basic', '1,000')
    await type(host, 'S30', 'basic', '1,5')
    const sent = saved()
    vi.stubGlobal('fetch', sent)
    await submit(host, 'Ambiguous minutes')
    expect(sent).not.toHaveBeenCalled()
    const errors = host.querySelector('[data-testid="editor-errors"]')!
    expect(errors.querySelector('p')!.textContent).toBe('Version 2 was not saved:')
    expect([...errors.querySelectorAll('li')].map(li => li.textContent))
      .toEqual(['S20: "1,000" could be thousands or a decimal. Type it with a point for a decimal, or with no comma for thousands.'])
  })

  it('shows minutes in Spanish with a decimal comma, and reads both marks when typed', async () => {
    i18n.global.locale.value = 'es'
    const editor = await mountEditor(three)
    mounted = editor
    const { host } = editor
    expect(cell(host, 'S10', 'basic').textContent).toBe('0,25')
    expect(cell(host, 'S20', 'basic').textContent).toBe('1,125')
    expect(cell(host, 'S30', 'basic').textContent).toBe('0,0000001')
    // The editor opens on the text shown, and the same text typed again keeps the stored number (AG Grid's own
    // untouched check), so "1,125", which would be ambiguous typed, is not refused.
    const input = (await open(host, 'S20', 'basic')).querySelector('input')!
    expect(input.value).toBe('1,125')
    input.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', code: 'Escape', bubbles: true }))
    await settle()
    await type(host, 'S20', 'basic', '1,125')
    await type(host, 'S10', 'basic', '0.5')
    expect(cell(host, 'S10', 'basic').textContent).toBe('0,5')
    await type(host, 'S30', 'basic', '1,25')
    expect(cell(host, 'S30', 'basic').textContent).toBe('1,25')
    const sent = saved()
    vi.stubGlobal('fetch', sent)
    await submit(host, 'Minutos')
    expect(sent).toHaveBeenCalledTimes(1)
    const operations = JSON.parse(String(sent.mock.calls[0]![1].body)).content.operations
    expect(operations.map((op: { basic_time_min: number }) => op.basic_time_min)).toEqual([0.5, 1.125, 1.25])
    expect(operations[1]).toEqual(three.operations[1])
  })

  it('sends the allowances typed, and a step\'s machine run time and time basis, as the next version', async () => {
    const withSettings: SequenceFile = { ...three, settings: { settings_version: 1, pace_level: 'MTM100', speed_term: 'banded_rpm', allowance_form: 'add-on', personal_fatigue_percent: 15, machine_delay_percent: 5 } }
    const editor = await mountEditor(withSettings)
    mounted = editor
    const { host } = editor
    const fields = [...host.querySelectorAll<HTMLInputElement>('[data-testid="allowance-fields"] input')]
    expect(fields.map(input => input.value)).toEqual(['15', '5'])
    fields[0]!.value = '12,5'
    fields[0]!.dispatchEvent(new Event('input'))
    fields[1]!.value = '0'
    fields[1]!.dispatchEvent(new Event('input'))
    await type(host, 'S10', 'machineRun', '0,25')
    expect(cell(host, 'S10', 'machineRun').textContent).toBe('0.25')
    await pick(host, 'S20', 'timeBasis', 'per_bundle')
    expect(cell(host, 'S20', 'timeBasis').textContent).toBe('Per bundle')
    const sent = saved()
    vi.stubGlobal('fetch', sent)
    await submit(host, 'Allowances and machine time')
    expect(sent).toHaveBeenCalledTimes(1)
    const content = JSON.parse(String(sent.mock.calls[0]![1].body)).content
    expect(content.settings).toEqual({ ...withSettings.settings, personal_fatigue_percent: 12.5, machine_delay_percent: 0 })
    expect(content.operations[0]).toEqual({ ...three.operations[0], machine_run_min: 0.25 })
    expect(content.operations[1]).toEqual({ ...three.operations[1], time_basis: 'per_bundle' })
    // Allowed minutes are never sent: the format has no field for them, and the backend works them out.
    expect(JSON.stringify(content)).not.toContain('allowed')
  })

  it('refuses an ambiguous comma in an allowance or a machine run time, naming it, and sends nothing', async () => {
    const editor = await mountEditor(three)
    mounted = editor
    const { host } = editor
    const field = host.querySelector<HTMLInputElement>('[data-testid="allowance-fields"] input')!
    field.value = '1,000'
    field.dispatchEvent(new Event('input'))
    await type(host, 'S20', 'machineRun', '2,500')
    const sent = saved()
    vi.stubGlobal('fetch', sent)
    await submit(host, 'Ambiguous')
    expect(sent).not.toHaveBeenCalled()
    expect([...host.querySelectorAll('[data-testid="editor-errors"] li')].map(li => li.textContent)).toEqual([
      'Personal and fatigue, %: "1,000" could be thousands or a decimal. Type it with a point for a decimal, or with no comma for thousands.',
      'S20: "2,500" could be thousands or a decimal. Type it with a point for a decimal, or with no comma for thousands.',
    ])
  })
})

// A step timed by a time system (SPEC S3). The backend's answers here are the ones backend/tests/test_codes.py checks:
// "2×KA KB" on a library giving KA 5.6 and KB 299.8 TMU (made up) is 311 TMU, 0.1866 min at MTM100, 0.1555 at BSI 100.
describe('a coded step in the step editor', () => {
  const codedFile: SequenceFile = {
    ...opened,
    settings: { settings_version: 1, pace_level: 'MTM100', speed_term: 'banded_rpm', allowance_form: 'add-on', personal_fatigue_percent: 15, machine_delay_percent: 5 },
    operations: [{ op_id: 'S10', step: 10, phase: 'assembly', operation: 'Fold label', kind: 'manual', predecessors: [], method: 'MTM-SD', codes: '2×KA KB', tmu: 311, basic_time_min: 0.1866, checked: true, time_basis: 'per_piece', source: 'table' }],
  }
  const library = { system: 'MTM-SD', name: 'Test library', version: '1', source: 'Made up', licence_holder: 'Nobody', code_count: 2, loaded_at: '2027-01-05T10:00:00Z', in_use: true }

  function answerFor(codes: string, level: string) {
    if (codes.split(/\s+/).some(code => !['2×KA', 'KB', 'KA'].includes(code)))
      return new Response(JSON.stringify({ errors: [`${codes.split(/\s+/).find(code => !['2×KA', 'KB', 'KA'].includes(code))}: not in the MTM-SD library Test library 1`] }), { status: 422 })
    const bsi = level === 'BSI100'
    return new Response(JSON.stringify({ system: 'MTM-SD', pace_level: level, library: { name: 'Test library', version: '1' }, codes: [], tmu_sum: '311', minutes_per_tmu: bsi ? '0.0005' : '0.0006', basic_min: bsi ? '0.1555' : '0.1866' }), { status: 200 })
  }

  function backend(libraries: unknown[] = [library]) {
    return vi.fn(async (path: string, init?: RequestInit) => {
      if (path === '/api/libraries' && init?.method === 'POST')
        return new Response(JSON.stringify(library), { status: 201 })
      if (path === '/api/libraries')
        return new Response(JSON.stringify(libraries), { status: 200 })
      if (path === '/api/codes/evaluate') {
        const body = JSON.parse(String(init!.body))
        return answerFor(body.codes, body.pace_level)
      }
      return new Response(JSON.stringify({ sequence: { version: 2 } }), { status: 201 })
    })
  }

  const asks = (sent: ReturnType<typeof backend>) => sent.mock.calls.filter(call => call[0] === '/api/codes/evaluate').map(call => JSON.parse(String(call[1]!.body)))

  it('opens with its codes worked out by the backend at the version\'s pace level, and its minutes not typed', async () => {
    const sent = backend()
    const editor = await mountEditor(codedFile, () => {}, sent)
    mounted = editor
    const { host } = editor
    expect(asks(sent)).toEqual([{ system: 'MTM-SD', codes: '2×KA KB', pace_level: 'MTM100', speed_term: 'banded_rpm', sewing: null }])
    expect(cell(host, 'S10', 'method').textContent).toBe('MTM-SD')
    expect(cell(host, 'S10', 'codes').textContent).toBe('2×KA KB')
    expect(cell(host, 'S10', 'tmu').textContent).toBe('311')
    expect(cell(host, 'S10', 'basic').textContent).toBe('0.1866')
    // Typing over a coded step's minutes changes nothing: they are its codes'.
    await open(host, 'S10', 'basic')
    expect(cell(host, 'S10', 'basic').querySelector('input')).toBeNull()
  })

  it('names a refused code, shows no minutes for the step, and works it out again when the codes are fixed', async () => {
    const sent = backend()
    const editor = await mountEditor(codedFile, () => {}, sent)
    mounted = editor
    const { host } = editor
    await type(host, 'S10', 'codes', '2×KA KX')
    await settle()
    expect(asks(sent).at(-1)).toEqual({ system: 'MTM-SD', codes: '2×KA KX', pace_level: 'MTM100', speed_term: 'banded_rpm', sewing: null })
    const errors = host.querySelector('[data-testid="codes-errors"]')!
    expect(errors.textContent).toContain('These steps have no minutes yet, because their codes were refused:')
    expect([...errors.querySelectorAll('li')].map(li => li.textContent)).toEqual(['S10: KX: not in the MTM-SD library Test library 1'])
    expect([cell(host, 'S10', 'tmu').textContent, cell(host, 'S10', 'basic').textContent]).toEqual(['', ''])
    await type(host, 'S10', 'codes', '2×KA KB')
    await settle()
    expect(errors.querySelectorAll('li')).toHaveLength(0)
    expect(cell(host, 'S10', 'basic').textContent).toBe('0.1866')
  })

  it('a typed step picked into a time system takes codes; the pace level picked works every coded step out again and is saved', async () => {
    const sent = backend()
    const editor = await mountEditor(three, () => {}, sent)
    mounted = editor
    const { host } = editor
    await pick(host, 'S20', 'method', 'MTM-SD')
    await type(host, 'S20', 'codes', '2×KA KB')
    await settle()
    expect(cell(host, 'S20', 'basic').textContent).toBe('0.1866')
    const pace = host.querySelector<HTMLSelectElement>('[data-testid="pace-field"] select')!
    expect([...pace.options].map(option => option.textContent)).toEqual(['MTM100 (100,000 TMU per hour)', 'BSI 100 (2,000 TMU per minute)'])
    pace.value = 'BSI100'
    pace.dispatchEvent(new Event('change'))
    await settle()
    expect(asks(sent).at(-1)).toEqual({ system: 'MTM-SD', codes: '2×KA KB', pace_level: 'BSI100', speed_term: 'banded_rpm', sewing: null })
    expect(cell(host, 'S20', 'basic').textContent).toBe('0.1555')
    await submit(host, 'Coded at BSI 100')
    const save = sent.mock.calls.find(call => call[0] === '/api/products/tee/versions')!
    const content = JSON.parse(String(save[1]!.body)).content
    expect(content.settings.pace_level).toBe('BSI100')
    expect(content.operations[1]).toMatchObject({ op_id: 'S20', method: 'MTM-SD', codes: '2×KA KB', source: 'table' })
    expect(content.operations[0]).toEqual(three.operations[0])
  })

  it('lists the loaded libraries, loads a library file as it is, and works the coded steps out again', async () => {
    const sent = backend()
    const editor = await mountEditor(codedFile, () => {}, sent)
    mounted = editor
    const { host } = editor
    const rows = [...host.querySelectorAll('[data-testid="library-list"] tbody tr')].map(tr => [...tr.children].map(td => td.textContent))
    expect(rows).toEqual([['Test library', '1', 'MTM-SD', '2', 'Made up', 'In use']])
    const before = asks(sent).length
    const file = new File(['{"system": "MTM-SD"}'], 'library.json', { type: 'application/json' })
    const input = host.querySelector<HTMLInputElement>('[data-testid="library-file"]')!
    Object.defineProperty(input, 'files', { value: [file], configurable: true })
    input.dispatchEvent(new Event('change'))
    await settle()
    const post = sent.mock.calls.find(call => call[0] === '/api/libraries' && call[1]?.method === 'POST')!
    expect(post[1]!.body).toBe(file)
    expect(host.querySelector('[data-testid="library-message"]')!.textContent).toBe('Loaded: Test library, version 1.')
    expect(asks(sent).length).toBe(before + 1)
  })

  it('says so when no library is loaded yet', async () => {
    const editor = await mountEditor(three, () => {}, backend([]))
    mounted = editor
    expect(editor.host.querySelector('[data-testid="no-library"]')!.textContent).toBe('No library is loaded yet.')
  })

  it('shows the backend\'s refusal of a library file, message by message', async () => {
    const refusing = vi.fn(async (path: string, init?: RequestInit) => path === '/api/libraries' && init?.method === 'POST'
      ? new Response(JSON.stringify({ errors: ['code APA: appears more than once'] }), { status: 422 })
      : new Response('[]', { status: 200 }))
    const editor = await mountEditor(three, () => {}, refusing)
    mounted = editor
    const input = editor.host.querySelector<HTMLInputElement>('[data-testid="library-file"]')!
    Object.defineProperty(input, 'files', { value: [new File(['{}'], 'bad.json')], configurable: true })
    input.dispatchEvent(new Event('change'))
    await settle()
    const errors = editor.host.querySelector('[data-testid="library-errors"]')!
    expect(errors.querySelector('p')!.textContent).toBe('The library was not loaded:')
    expect([...errors.querySelectorAll('li')].map(li => li.textContent)).toEqual(['code APA: appears more than once'])
  })
})

// A GSD step (SPEC S3, Expectations): its RPM, stitch density and length unit, and the speed term beside the pace
// level. The answers are K1's (backend/tests/test_gsd_api.py, worked from the formula): S4MA, 15 st/in, 2000 RPM gives
// 77.6 TMU banded by RPM and 77 with the high-speed factor.
describe('a GSD step in the step editor', () => {
  const sewn = { rpm: 2000, stitches_per_length: 15, length_unit: 'in' }
  const gsdFile: SequenceFile = {
    ...opened,
    settings: { settings_version: 1, pace_level: 'MTM100', speed_term: 'banded_rpm', allowance_form: 'add-on', personal_fatigue_percent: 15, machine_delay_percent: 5 },
    operations: [
      { op_id: 'S10', step: 10, phase: 'assembly', operation: 'Sew side seam', kind: 'machine_held', predecessors: [], method: 'GSD', codes: 'S4MA', sewing: sewn, tmu: 77.6, basic_time_min: 0.04656, checked: true, time_basis: 'per_piece', source: 'table' },
      { op_id: 'S20', step: 20, phase: 'assembly', operation: 'Trim', kind: 'manual', predecessors: ['S10'], method: 'typed', basic_time_min: 0.1, time_basis: 'per_piece', source: 'entered' },
    ],
  }

  function backend() {
    return vi.fn(async (path: string, init?: RequestInit) => {
      if (path === '/api/libraries')
        return new Response('[]', { status: 200 })
      if (path === '/api/codes/evaluate') {
        const body = JSON.parse(String(init!.body))
        if (!body.sewing?.length_unit)
          return new Response(JSON.stringify({ errors: ['a sewing code needs the step\'s length unit: stitches per inch with inches (in), or stitches per cm with cm'] }), { status: 422 })
        const fast = body.speed_term === 'high_speed_factor'
        return new Response(JSON.stringify({ system: 'GSD', pace_level: body.pace_level, speed_term: body.speed_term, library: null, codes: [], bursts: [], tmu_sum: fast ? '77' : '77.6', minutes_per_tmu: '0.0006', basic_min: fast ? '0.0462' : '0.04656', inexact: false }), { status: 200 })
      }
      return new Response(JSON.stringify({ sequence: { version: 2 } }), { status: 201 })
    })
  }
  const asks = (sent: ReturnType<typeof backend>) => sent.mock.calls.filter(call => call[0] === '/api/codes/evaluate').map(call => JSON.parse(String(call[1]!.body)))

  it('opens with its sewing inputs, and the speed term picked works it out again and is saved', async () => {
    const sent = backend()
    const editor = await mountEditor(gsdFile, () => {}, sent)
    mounted = editor
    const { host } = editor
    expect(asks(sent)).toEqual([{ system: 'GSD', codes: 'S4MA', pace_level: 'MTM100', speed_term: 'banded_rpm', sewing: sewn }])
    expect(['rpm', 'density', 'lengthUnit', 'tmu', 'basic'].map(col => cell(host, 'S10', col).textContent))
      .toEqual(['2000', '15', 'Per inch, inches', '77.6', '0.04656'])
    // The typed step takes no sewing inputs.
    await open(host, 'S20', 'rpm')
    expect(cell(host, 'S20', 'rpm').querySelector('input')).toBeNull()

    const speed = host.querySelector<HTMLSelectElement>('[data-testid="speed-field"] select')!
    expect([...speed.options].map(option => option.textContent)).toEqual(['Banded by RPM', 'High-speed factor'])
    speed.value = 'high_speed_factor'
    speed.dispatchEvent(new Event('change'))
    await settle()
    expect(asks(sent).at(-1)).toMatchObject({ speed_term: 'high_speed_factor' })
    expect(cell(host, 'S10', 'basic').textContent).toBe('0.0462')

    await type(host, 'S10', 'density', '15,5')
    await settle()
    expect(asks(sent).at(-1)!.sewing).toEqual({ ...sewn, stitches_per_length: 15.5 })
    await submit(host, 'High-speed factor')
    const save = sent.mock.calls.find(call => call[0] === '/api/products/tee/versions')!
    const content = JSON.parse(String(save[1]!.body)).content
    expect(content.settings.speed_term).toBe('high_speed_factor')
    expect(content.operations[0]).toMatchObject({ method: 'GSD', codes: 'S4MA', sewing: { ...sewn, stitches_per_length: 15.5 }, source: 'table' })
    expect(content.operations[1]).toEqual(gsdFile.operations[1])
  })

  it('a step moved to GSD has no length unit until one is picked, and is refused naming it', async () => {
    const sent = backend()
    const editor = await mountEditor(gsdFile, () => {}, sent)
    mounted = editor
    const { host } = editor
    await pick(host, 'S20', 'method', 'GSD')
    await type(host, 'S20', 'codes', 'S2NA')
    await type(host, 'S20', 'rpm', '3000')
    await type(host, 'S20', 'density', '12')
    await settle()
    expect(asks(sent).at(-1)).toEqual({ system: 'GSD', codes: 'S2NA', pace_level: 'MTM100', speed_term: 'banded_rpm', sewing: { rpm: 3000, stitches_per_length: 12 } })
    expect([...host.querySelectorAll('[data-testid="codes-errors"] li')].map(li => li.textContent))
      .toEqual(['S20: a sewing code needs the step\'s length unit: stitches per inch with inches (in), or stitches per cm with cm'])
    await pick(host, 'S20', 'lengthUnit', 'cm')
    await settle()
    expect(asks(sent).at(-1)!.sewing).toEqual({ rpm: 3000, stitches_per_length: 12, length_unit: 'cm' })
    expect(host.querySelectorAll('[data-testid="codes-errors"] li')).toHaveLength(0)
  })
})

// BasicMOST and MODAPTS steps (SPEC S3). The backend's answers here are the ones backend/tests/test_most_api.py
// checks: KT-08, "A1 B0 G1 A16 B6 P1 A16", 410 TMU and 0.246 min; KT-15, "M3G1M2P2A4", 12 MOD, 43 TMU and 0.0258 min,
// both at MTM100 on test libraries.
describe('a BasicMOST or MODAPTS step in the step editor', () => {
  const file: SequenceFile = {
    ...opened,
    settings: { settings_version: 1, pace_level: 'MTM100', speed_term: 'banded_rpm', allowance_form: 'add-on', personal_fatigue_percent: 15, machine_delay_percent: 5 },
    operations: [
      { op_id: 'S10', step: 10, phase: 'assembly', operation: 'Place label', kind: 'manual', predecessors: [], method: 'typed', basic_time_min: 0.25, time_basis: 'per_piece', source: 'entered' },
      { op_id: 'S20', step: 20, phase: 'assembly', operation: 'Fold label', kind: 'manual', predecessors: [], method: 'typed', basic_time_min: 0.25, time_basis: 'per_piece', source: 'entered' },
    ],
  }

  function backend() {
    return vi.fn(async (path: string, init?: RequestInit) => {
      if (path === '/api/libraries')
        return new Response('[]', { status: 200 })
      if (path === '/api/codes/evaluate') {
        const body = JSON.parse(String(init!.body))
        if (body.system === 'BasicMOST' && body.codes === 'A1 B0 G1 A16 B6 P1 A16')
          return new Response(JSON.stringify({ system: 'BasicMOST', pace_level: 'MTM100', library: { name: 'Test', version: '1' }, codes: [], index_sum: '41', tmu_per_index: '10', tmu_sum: '410', minutes_per_tmu: '0.0006', basic_min: '0.246' }), { status: 200 })
        if (body.system === 'MODAPTS' && body.codes === 'M3G1M2P2A4')
          return new Response(JSON.stringify({ system: 'MODAPTS', pace_level: 'MTM100', library: { name: 'Test', version: '1' }, codes: [], mods_sum: '12', tmu_sum: '43', minutes_per_tmu: '0.0006', basic_min: '0.0258' }), { status: 200 })
        return new Response(JSON.stringify({ errors: ['A11: the index 11 is not on the index scale of the BasicMOST library Test 1 (0, 1, 6, 16)'] }), { status: 422 })
      }
      return new Response('{}', { status: 404 })
    })
  }

  const asks = (sent: ReturnType<typeof backend>) => sent.mock.calls.filter(call => call[0] === '/api/codes/evaluate').map(call => JSON.parse(String(call[1]!.body)))

  it('takes both systems from the picker, shows a BasicMOST step\'s TMU and a MODAPTS step\'s MODs, and their minutes', async () => {
    const sent = backend()
    const editor = await mountEditor(file, () => {}, sent)
    mounted = editor
    const { host } = editor
    await pick(host, 'S10', 'method', 'BasicMOST')
    await type(host, 'S10', 'codes', 'A1 B0 G1 A16 B6 P1 A16')
    await pick(host, 'S20', 'method', 'MODAPTS')
    await type(host, 'S20', 'codes', 'M3G1M2P2A4')
    await settle()
    expect(asks(sent).at(-1)).toEqual({ system: 'MODAPTS', codes: 'M3G1M2P2A4', pace_level: 'MTM100', speed_term: 'banded_rpm', sewing: null })
    expect([cell(host, 'S10', 'method').textContent, cell(host, 'S10', 'tmu').textContent, cell(host, 'S10', 'basic').textContent]).toEqual(['BasicMOST', '410', '0.246'])
    expect([cell(host, 'S20', 'method').textContent, cell(host, 'S20', 'tmu').textContent, cell(host, 'S20', 'basic').textContent]).toEqual(['MODAPTS', '12 MOD', '0.0258'])
  })

  it('names a refused row and shows no minutes for the step', async () => {
    const sent = backend()
    const editor = await mountEditor(file, () => {}, sent)
    mounted = editor
    const { host } = editor
    await pick(host, 'S10', 'method', 'BasicMOST')
    await type(host, 'S10', 'codes', 'A11 B0 G1 A16 B6 P1 A16')
    await settle()
    expect([...host.querySelectorAll('[data-testid="codes-errors"] li')].map(li => li.textContent)).toEqual(['S10: A11: the index 11 is not on the index scale of the BasicMOST library Test 1 (0, 1, 6, 16)'])
    expect([cell(host, 'S10', 'tmu').textContent, cell(host, 'S10', 'basic').textContent]).toEqual(['', ''])
  })
})

// The phase, machine type and stitch class cells pick from the built-in lists (tests/unit/listsFixture.ts, made up),
// or take a value typed outside them, which the format allows; "Add from starter library" adds a starter step as a
// step timed by estimate (SPEC D4, D5).
describe('the built-in lists in the step editor', () => {
  async function other(host: HTMLElement, opId: string, col: string, text: string) {
    await pick(host, opId, col, '\u0000other')
    const input = cell(host, opId, col).querySelector('input')!
    expect(cell(host, opId, col).querySelector('select')).toBeNull()
    input.value = text
    input.dispatchEvent(new Event('input', { bubbles: true }))
    input.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', code: 'Enter', bubbles: true }))
    await settle()
  }

  async function sentContent(host: HTMLElement) {
    const sent = saved()
    vi.stubGlobal('fetch', sent)
    await submit(host, 'Lists used')
    expect(sent).toHaveBeenCalledTimes(1)
    return JSON.parse(String(sent.mock.calls[0]![1].body)).content
  }

  it('offers each list\'s entries in the language on screen, and sends a picked machine type and stitch class by its English name', async () => {
    i18n.global.locale.value = 'es'
    const editor = await mountEditor()
    mounted = editor
    const { host } = editor
    await open(host, 'S10', 'machineTool')
    const options = [...cell(host, 'S10', 'machineTool').querySelectorAll('option')].map(option => option.textContent)
    expect(options).toEqual(['Elija un tipo de máquina', 'Overlock', 'Recta de una aguja', 'Mesa manual', 'Escribir otro…'])
    // Each option's value is the entry's English name, the text the file stores.
    await pick(host, 'S10', 'machineTool', 'Single-needle lockstitch')
    await pick(host, 'S10', 'stitchClass', '301 lockstitch')
    expect(cell(host, 'S10', 'machineTool').textContent).toBe('Recta de una aguja')
    // The name stored is shown in the language on screen wherever it is an entry's name in either language.
    i18n.global.locale.value = 'en'
    await settle()
    expect(cell(host, 'S10', 'machineTool').textContent).toBe('Single-needle lockstitch')
    const content = await sentContent(host)
    expect(content.operations[0]).toMatchObject({ machine_tool: 'Single-needle lockstitch', stitch_class: '301 lockstitch' })
  })

  it('keeps the cell open on "Type another…": the text box takes the focus before the select leaves', async () => {
    const editor = await mountEditor()
    mounted = editor
    const { host } = editor
    const select = (await open(host, 'S10', 'machineTool')).querySelector('select')!
    expect(document.activeElement).toBe(select)
    // As Chromium does, a focused element blurs as it is removed, to nowhere; the grid ends an edit whose focus goes
    // nowhere (stopEditingWhenCellsLoseFocus). jsdom fires nothing on removal, so the test adds it.
    const removable = select as unknown as Record<'remove' | 'replaceWith', (...nodes: Node[]) => void>
    for (const leave of ['remove', 'replaceWith'] as const) {
      const original = removable[leave].bind(select)
      removable[leave] = (...nodes: Node[]) => {
        if (document.activeElement === select)
          select.dispatchEvent(new FocusEvent('focusout', { bubbles: true, relatedTarget: null }))
        original(...nodes)
      }
    }
    select.value = '\u0000other'
    select.dispatchEvent(new Event('change', { bubbles: true }))
    await settle()
    const input = cell(host, 'S10', 'machineTool').querySelector('input')
    expect(input).not.toBeNull()
    expect(document.activeElement).toBe(input)
  })

  it('takes a machine type, a stitch class and a phase typed outside the lists; a typed phase joins the sequence\'s phases', async () => {
    const editor = await mountEditor()
    mounted = editor
    const { host } = editor
    await other(host, 'S10', 'machineTool', ' Walking foot ')
    await other(host, 'S10', 'stitchClass', 'overlock')
    await other(host, 'S10', 'phase', 'Top stitching')
    expect([cell(host, 'S10', 'machineTool').textContent, cell(host, 'S10', 'phase').textContent]).toEqual(['Walking foot', 'Top stitching'])
    // A typed name that is an entry's goes in as that entry; here "overlock" is no stitch class, so it stays as typed.
    // A cell holding a typed value opens as its text box.
    await type(host, 'S10', 'machineTool', 'MESA MANUAL')
    expect(cell(host, 'S10', 'machineTool').textContent).toBe('Manual table')
    const content = await sentContent(host)
    expect(content.phases).toEqual([{ key: 'assembly', name: 'Assembly' }, { key: 'top_stitching', name: 'Top stitching' }])
    expect(content.operations[0]).toMatchObject({ phase: 'top_stitching', machine_tool: 'Manual table', stitch_class: 'overlock' })
  })

  it('a cell holding a value outside its list opens as a text box holding it', async () => {
    const editor = await mountEditor({ ...opened, operations: [{ ...opened.operations[0]!, machine_tool: 'Walking foot' }] })
    mounted = editor
    const { host } = editor
    await open(host, 'S10', 'machineTool')
    expect(cell(host, 'S10', 'machineTool').querySelector('input')!.value).toBe('Walking foot')
  })

  // The backend works the starter step's basic minutes back from its SMV with the allowances typed in the editor.
  function starterBackend() {
    const base = opening()
    return vi.fn(async (path: string, init?: RequestInit) => {
      if (path !== '/api/starter-steps/basic')
        return base(path, init)
      const body = JSON.parse(String(init!.body))
      if (body.settings.personal_fatigue_percent === 'x')
        return new Response(JSON.stringify({ errors: ['the version\'s personal fatigue percent "x" must be a number from 0 to 100'] }), { status: 422 })
      return new Response(JSON.stringify({ smv: '0.3', allowance_factor: '1.15', smv_is_allowed: true, basic_min: '0.26087', basic_time_min: 0.26087, allowed_min: '0.3000005' }), { status: 200 })
    })
  }
  const withAllowances: SequenceFile = { ...opened, settings: { settings_version: 1, allowance_form: 'add-on', personal_fatigue_percent: 15, machine_delay_percent: 5 } }

  it('adds a starter step as a step timed by estimate, its basic minutes worked back from its SMV, with its phase, kind, machine type and source', async () => {
    i18n.global.locale.value = 'es'
    const backend = starterBackend()
    const editor = await mountEditor(withAllowances, () => {}, backend)
    mounted = editor
    const { host } = editor
    const picker = host.querySelector<HTMLSelectElement>('[data-testid="starter-add"] select')!
    expect([...picker.querySelectorAll('optgroup')].map(group => group.label)).toEqual(['Someone (2020)', 'Agregado en esta instalación, estimación'])
    expect([...picker.querySelectorAll('option')].slice(1).map(option => option.textContent?.trim())).toEqual(['Unir los hombros, 0,336 SMV', 'Cortar hilos, 0,3 SMV', 'Doblar la playera, 0,25 SMV'])
    picker.value = 's2'
    picker.dispatchEvent(new Event('change'))
    await nextTick()
    button(host, 'Agregar de la biblioteca inicial').click()
    await settle()
    const asked = backend.mock.calls.find(call => call[0] === '/api/starter-steps/basic')!
    expect(JSON.parse(String(asked[1]!.body))).toEqual({ smv: 0.3, kind: 'manual', settings: withAllowances.settings })
    expect(['operation', 'phase', 'kind', 'method', 'machineTool', 'basic'].map(col => cell(host, 'S20', col).textContent)).toEqual(['Cortar hilos', 'Dobladillo', 'Manual', 'Estimación', 'Mesa manual', '0,26087'])
    const content = await sentContent(host)
    expect(content.phases).toEqual([{ key: 'assembly', name: 'Assembly' }, { key: 'hemming', name: 'Dobladillo' }])
    expect(content.operations[1]).toEqual({ op_id: 'S20', step: 20, phase: 'hemming', operation: 'Cortar hilos', kind: 'manual', predecessors: [], method: 'estimate', basic_time_min: 0.26087, time_basis: 'per_piece', source: 'estimated', machine_tool: 'Manual table', notes: 'Starter step: Someone 2020, MJ 1(1), estimate' })
  })

  it('shows the backend\'s refusal and adds no step when an allowance typed is not a number', async () => {
    const editor = await mountEditor(withAllowances, () => {}, starterBackend())
    mounted = editor
    const { host } = editor
    const allowance = host.querySelector<HTMLInputElement>('[data-testid="allowance-fields"] input')!
    allowance.value = 'x'
    allowance.dispatchEvent(new Event('input'))
    await nextTick()
    const picker = host.querySelector<HTMLSelectElement>('[data-testid="starter-add"] select')!
    picker.value = 's2'
    picker.dispatchEvent(new Event('change'))
    await nextTick()
    button(host, 'Add from starter library').click()
    await settle()
    expect(host.querySelector('[data-testid="editor-errors"]')!.textContent).toContain('The starter step was not added:')
    expect(host.querySelector('[data-testid="editor-errors"]')!.textContent).toContain('the version\'s personal fatigue percent "x" must be a number from 0 to 100')
    expect(host.querySelector('[row-id="S20"]')).toBeNull()
  })
})
