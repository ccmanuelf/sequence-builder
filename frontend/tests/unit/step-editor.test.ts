import type { SequenceFile } from '@/lib/api'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { createApp, h, nextTick } from 'vue'
import { i18n } from '@/i18n'
import StepEditor from '@/screens/StepEditor.vue'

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

async function mountEditor(source: SequenceFile = opened, onCancel: () => void = () => {}) {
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
    const withSettings: SequenceFile = { ...three, settings: { settings_version: 1, pace_level: 'MTM100', allowance_form: 'add-on', personal_fatigue_percent: 15, machine_delay_percent: 5 } }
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
