import type { HandoffRead, SequenceFile, VersionMinutes } from '@/lib/api'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { createApp, h, nextTick } from 'vue'
import { i18n } from '@/i18n'
import { buildContent, droppedMaterials, removeStep, setField, toRows } from '@/lib/steps'
import ProductVersions from '@/screens/ProductVersions.vue'
import StepEditor from '@/screens/StepEditor.vue'
import { withLists } from './listsFixture'

// Calculator imports and the material list on the page (SPEC S7). The editor and the product screen are mounted with
// Vue and the real grid, in jsdom; only fetch is replaced, answering as the backend does. The backend's own reading of
// the three calculators' files, its placements and its refusals are checked over HTTP in backend/tests/test_imports.py.

const calculator = { name: 'embroidery-calculator', version: '0.1.0' }
const opened: SequenceFile = {
  created_at: '2027-01-05T10:00:00Z',
  sequence: { key: 'tee', product_name: 'Tee', status: 'draft', version: 2, based_on_version: 1 },
  settings: { settings_version: 1, pace_level: 'MTM100', speed_term: 'banded_rpm', allowance_form: 'add-on', personal_fatigue_percent: 15, machine_delay_percent: 5, figure_name: 'SAM' },
  phases: [{ key: 'assembly', name: 'Assembly' }, { key: 'embroidery', name: 'Embroidery' }],
  operations: [
    { op_id: 'S10', step: 10, phase: 'assembly', operation: 'Join shoulders', kind: 'machine_held', predecessors: [], method: 'typed', basic_time_min: 0.25, time_basis: 'per_piece', source: 'entered' },
    { op_id: 'S20', step: 20, phase: 'embroidery', operation: 'Embroider', kind: 'machine_held', predecessors: [], method: 'calculator', basic_time_min: 2.2777777777777777, time_basis: 'per_piece', calculator, source: 'derived', notes: 'Embroidery · Machine 2' },
  ],
  materials: [
    { item: 'Bobbin thread (Type L)', unit: 'lb', quantity_per_piece: 0.00214289318843701, source: 'derived', calculator, op_id: 'S20' },
    { item: 'Backing, pre-cut sheet', unit: 'each', quantity_per_piece: 1.05, source: 'estimated', calculator },
  ],
}

const read: HandoffRead = {
  calculator: { name: 'embroidery-calculator', version: '0.1.1' },
  purpose: 'bom',
  created_at: '2026-12-16T12:00:00Z',
  order: { name: 'Example order 1', quantity: 1500, unit: 'pieces' },
  work_lines: [
    { line: 1, area: 'Embroidery', step: 'Embroider', resource: 'Machine 2', driver: 'pieces', count: 1500, minutes_per_unit: 2.5, minutes: 3750, source: 'derived', taken: 'minutes_per_unit', minutes_per_piece: 2.5, allowance_included: false },
    { line: 2, area: 'Embroidery', step: 'Tend heads', resource: 'Operator', driver: 'pieces', count: 1500, minutes_per_unit: 3.4, minutes: 5100, source: 'derived', taken: 'minutes_per_unit', minutes_per_piece: 3.4, allowance_included: false },
  ],
  material_lines: [
    { line: 1, item: 'Bobbin thread (Type L)', unit: 'lb', quantity: 3.214339782655515, source: 'derived', divided_by: 1500, quantity_per_piece: 0.00214289318843701 },
  ],
  flags: ['Estimated until verified: Handling per piece'],
}

const settle = () => new Promise(resolve => setTimeout(resolve, 60))

describe('an imported step in the editor\'s rows', () => {
  it('keeps its minutes, machine run time, time system and time basis, and takes the rest', () => {
    const rows = toRows(opened.operations)
    expect(rows[1]!.calculator).toBe('embroidery-calculator 0.1.0')
    let edited = rows
    for (const [field, value] of [['basic', '9'], ['machineRun', '1'], ['method', 'typed'], ['timeBasis', 'per_bundle'], ['codes', 'KA']])
      edited = setField(edited, 'S20', field, value)
    expect(edited[1]).toEqual(rows[1])
    edited = setField(edited, 'S20', 'operation', 'Embroider front logo')
    const sent = buildContent(opened, edited, 'Renamed', key => key).operations[1]!
    expect(sent).toEqual({ ...opened.operations[1], operation: 'Embroider front logo' })
  })

  it('names the material lines a removed step takes with it, and only those', () => {
    expect(droppedMaterials(opened, toRows(opened.operations))).toEqual([])
    expect(droppedMaterials(opened, removeStep(toRows(opened.operations), 'S20'))).toEqual([opened.materials![0]])
  })
})

function backend(answer: (path: string, init?: RequestInit) => Response | undefined) {
  return vi.fn(async (path: string, init?: RequestInit) => answer(path, init)
    ?? new Response(path === '/api/libraries' ? '[]' : '{}', { status: path === '/api/libraries' ? 200 : 404 }))
}

async function mountEditor(sent: ReturnType<typeof backend>, onSaved: (version: number) => void = () => {}) {
  vi.stubGlobal('fetch', vi.fn(withLists(sent as (path: string, init?: RequestInit) => Promise<Response>)))
  const host = document.createElement('div')
  document.body.append(host)
  const app = createApp({ render: () => h(StepEditor, { productKey: 'tee', opened, next: 3, onSaved }) }).use(i18n)
  app.mount(host)
  await settle()
  return { host, unmount: () => app.unmount() }
}

function cell(host: HTMLElement, opId: string, col: string) {
  return host.querySelector<HTMLElement>(`[row-id="${opId}"] [col-id="${col}"]`)!
}

async function chooseFile(host: HTMLElement, text: string) {
  const input = host.querySelector<HTMLInputElement>('[data-testid="import-file"]')!
  Object.defineProperty(input, 'files', { configurable: true, value: [new File([text], 'handoff.json', { type: 'application/json' })] })
  input.dispatchEvent(new Event('change'))
  await settle()
}

function choose(element: HTMLSelectElement, value: string) {
  element.value = value
  element.dispatchEvent(new Event('change'))
}

let mounted: { unmount: () => void } | undefined
afterEach(() => {
  mounted?.unmount()
  mounted = undefined
  vi.unstubAllGlobals()
  i18n.global.locale.value = 'en'
})

describe('the step editor with an imported step', () => {
  it('shows the step\'s calculator, and its minutes are not typed', async () => {
    mounted = await mountEditor(backend(() => undefined))
    const { host } = mounted as { host: HTMLElement, unmount: () => void }
    expect(cell(host, 'S20', 'method').textContent).toBe('Calculator: embroidery-calculator 0.1.0')
    expect(cell(host, 'S20', 'basic').textContent).toBe('2.2777777777777777')
    for (const col of ['basic', 'machineRun', 'method', 'timeBasis']) {
      const target = cell(host, 'S20', col)
      target.dispatchEvent(new MouseEvent('mousedown', { bubbles: true, detail: 1 }))
      target.dispatchEvent(new MouseEvent('click', { bubbles: true, detail: 1 }))
      await settle()
      expect(target.querySelector('input, select'), col).toBeNull()
    }
  })

  it('reads a hand-off file, places its lines as picked and saves the import as the next version', async () => {
    const file = '{"calculator": "embroidery-calculator"}'
    let sent: { path: string, body: unknown } | undefined
    const saved = vi.fn()
    const answers = backend((path, init) => {
      if (path === '/api/handoff')
        return new Response(JSON.stringify(read), { status: 200 })
      if (path === '/api/products/tee/imports') {
        sent = { path, body: JSON.parse(String(init!.body)) }
        return new Response(JSON.stringify({ sequence: { version: 3 } }), { status: 201 })
      }
      return undefined
    })
    mounted = await mountEditor(answers, saved)
    const { host } = mounted as { host: HTMLElement, unmount: () => void }
    await chooseFile(host, file)
    // The file as sent, then what it holds: its calculator, its order and lines, its notes, the division per piece.
    const asked = answers.mock.calls.find(call => call[0] === '/api/handoff')!
    expect(await (asked[1]!.body as Blob).text()).toBe(file)
    expect(host.querySelector('[data-testid="import-summary"]')!.textContent!.trim())
      .toBe('embroidery-calculator 0.1.1, order Example order 1 (1500 pieces): 2 work lines, 1 material lines.')
    expect(host.querySelector('[data-testid="import-flags"]')!.textContent).toContain('Estimated until verified')
    expect(host.querySelector('[data-testid="divided"]')!.textContent!.trim()).toBe('(3.214339782655515 ÷ 1500 pieces)')

    // Line 1 replaces S20, the one step imported from this calculator; line 2 lands as a new manual step, and the
    // material line belongs to it.
    const lands = host.querySelectorAll<HTMLSelectElement>('[data-testid="work-lands"]')
    expect([...lands[0]!.options].map(option => option.textContent!.trim()))
      .toEqual(['Pick where it lands', 'A new step', 'New minutes for S20 · Embroider', 'Not imported'])
    choose(lands[0]!, 'replace:S20')
    choose(lands[1]!, 'new')
    await nextTick()
    choose(host.querySelector<HTMLSelectElement>('[data-testid="work-kind"]')!, 'manual')
    await nextTick()
    choose(host.querySelector<HTMLSelectElement>('[data-testid="material-belongs"]')!, 'new:2')
    await nextTick()
    host.querySelector<HTMLButtonElement>('[data-testid="import-save"]')!.click()
    await settle()

    const body = sent!.body as Record<string, any>
    expect(body.based_on_version).toBe(2)
    expect(body.file).toBe(file)
    expect(body.work).toEqual([{ line: 1, replace: 'S20' }, { line: 2, new: { kind: 'manual' } }])
    expect(body.materials).toEqual([{ line: 1, new_step_of: 2 }])
    expect(body.content.operations.map((op: { op_id: string }) => op.op_id)).toEqual(['S10', 'S20'])
    expect(body.content).not.toHaveProperty('materials')
    expect(saved).toHaveBeenCalledWith(3)
  })

  it('places every line at once from the pickers above each table', async () => {
    let body: Record<string, any> | undefined
    mounted = await mountEditor(backend((path, init) => {
      if (path === '/api/handoff')
        return new Response(JSON.stringify(read), { status: 200 })
      if (path === '/api/products/tee/imports') {
        body = JSON.parse(String(init!.body))
        return new Response(JSON.stringify({ sequence: { version: 3 } }), { status: 201 })
      }
      return undefined
    }))
    const { host } = mounted as { host: HTMLElement, unmount: () => void }
    await chooseFile(host, '{}')
    const labelled = (text: string) => {
      const label = [...host.querySelectorAll('label')].find(l => l.textContent?.trim() === text)!
      return host.querySelector<HTMLSelectElement>(`#${CSS.escape(label.htmlFor)}`)!
    }
    choose(labelled('Every work line lands as'), 'new')
    await nextTick()
    choose(labelled('Kind of every new step'), 'bundle_handling')
    await nextTick()
    choose(labelled('Every material line belongs to'), 'step:S10')
    await nextTick()
    host.querySelector<HTMLButtonElement>('[data-testid="import-save"]')!.click()
    await settle()
    expect(body!.work).toEqual([{ line: 1, new: { kind: 'bundle_handling' } }, { line: 2, new: { kind: 'bundle_handling' } }])
    expect(body!.materials).toEqual([{ line: 1, step: 'S10' }])
  })

  it('leaves a line out when "Not imported" is picked, and sends it as skipped', async () => {
    let body: Record<string, any> | undefined
    mounted = await mountEditor(backend((path, init) => {
      if (path === '/api/handoff')
        return new Response(JSON.stringify(read), { status: 200 })
      if (path === '/api/products/tee/imports') {
        body = JSON.parse(String(init!.body))
        return new Response(JSON.stringify({ sequence: { version: 3 } }), { status: 201 })
      }
      return undefined
    }))
    const { host } = mounted as { host: HTMLElement, unmount: () => void }
    await chooseFile(host, '{}')
    // Nothing is preselected: every line's picker starts on its prompt.
    expect([...host.querySelectorAll<HTMLSelectElement>('[data-testid="work-lands"], [data-testid="material-belongs"]')]
      .map(select => select.selectedIndex)).toEqual([0, 0, 0])
    const lands = host.querySelectorAll<HTMLSelectElement>('[data-testid="work-lands"]')
    choose(lands[0]!, 'replace:S20')
    choose(lands[1]!, 'skip')
    await nextTick()
    // A skipped work line asks for no kind.
    expect(host.querySelector('[data-work-line="2"] [data-testid="work-kind"]')).toBeNull()
    const belongs = host.querySelector<HTMLSelectElement>('[data-testid="material-belongs"]')!
    expect([...belongs.options].at(-1)!.textContent!.trim()).toBe('Not imported')
    choose(belongs, 'skip')
    await nextTick()
    host.querySelector<HTMLButtonElement>('[data-testid="import-save"]')!.click()
    await settle()
    expect(body!.work).toEqual([{ line: 1, replace: 'S20' }, { line: 2, skip: true }])
    expect(body!.materials).toEqual([{ line: 1, skip: true }])
  })

  it('says when a file\'s minutes already hold the calculator\'s allowance', async () => {
    const harness: HandoffRead = { ...read, calculator: { name: 'panel-harness-calculator', version: '1.0.0' }, work_lines: read.work_lines.map(line => ({ ...line, allowance_included: true })) }
    mounted = await mountEditor(backend(path => path === '/api/handoff' ? new Response(JSON.stringify(harness), { status: 200 }) : undefined))
    const { host } = mounted as { host: HTMLElement, unmount: () => void }
    await chooseFile(host, '{}')
    expect(host.querySelector('[data-testid="allowance-included"]')!.textContent!.trim())
      .toBe('These minutes already hold the calculator\'s own allowance: each lands as the step\'s allowed minutes, and its basic minutes are worked back under this sequence\'s allowances.')
  })

  it('marks the embroidery file\'s whole-count lines as rounded up for the order', async () => {
    const counted: HandoffRead = { ...read, material_lines: [...read.material_lines, { line: 2, item: 'Backing, pre-cut sheet', unit: 'each', quantity: 1575, source: 'estimated', divided_by: 1500, quantity_per_piece: 1.05 }] }
    mounted = await mountEditor(backend(path => path === '/api/handoff' ? new Response(JSON.stringify(counted), { status: 200 }) : undefined))
    const { host } = mounted as { host: HTMLElement, unmount: () => void }
    await chooseFile(host, '{}')
    expect(host.querySelector('[data-material-line="1"] [data-testid="rounded-up"]')).toBeNull()
    expect(host.querySelector('[data-material-line="2"] [data-testid="rounded-up"]')!.textContent!.trim())
      .toBe('Rounded up for the whole order, so it reads high per piece.')
  })

  it('shows the backend\'s refusal of a file, message by message, and offers no import', async () => {
    const answers = backend(path => path === '/api/handoff'
      ? new Response(JSON.stringify({ errors: ['work_lines.0.rate: a hand-off file carries minutes and quantities only, never a rate or a cost'] }), { status: 422 })
      : undefined)
    mounted = await mountEditor(answers)
    const { host } = mounted as { host: HTMLElement, unmount: () => void }
    await chooseFile(host, '{}')
    expect([...host.querySelectorAll('[data-testid="import-errors"] li')].map(li => li.textContent))
      .toEqual(['work_lines.0.rate: a hand-off file carries minutes and quantities only, never a rate or a cost'])
    expect(host.querySelector('[data-testid="import-save"]')).toBeNull()
  })

  it('says which material lines go when their step is removed', async () => {
    mounted = await mountEditor(backend(() => undefined))
    const { host } = mounted as { host: HTMLElement, unmount: () => void }
    cell(host, 'S20', 'step').click()
    await settle()
    ;[...host.querySelectorAll('button')].find(b => b.textContent?.trim() === 'Remove step')!.click()
    await settle()
    expect(host.querySelector('[data-testid="dropped-materials"] li')!.textContent!.trim())
      .toBe('Bobbin thread (Type L), 0.00214289318843701 lb per piece (step S20)')
  })
})

describe('the material list on the product screen', () => {
  it('shows each line with its quantity per piece, its step and its calculator', async () => {
    const minutes: VersionMinutes = { allowance_form: 'add-on', personal_fatigue_percent: '15', machine_delay_percent: '5', personal_fatigue_decimal: '0.15', machine_delay_decimal: '0.05', steps: [], per_piece_total: null, slowest: [], coded: {} }
    const answers: Record<string, unknown> = {
      '/api/products/tee/versions': [{ version: 2, based_on_version: 1, status: 'draft', note: null, saved_at: opened.created_at }],
      '/api/products/tee/versions/2': opened,
      '/api/products/tee/versions/2/minutes': minutes,
    }
    vi.stubGlobal('fetch', vi.fn(async (path: string) => new Response(JSON.stringify(answers[path] ?? {}), { status: path in answers ? 200 : 404 })))
    const host = document.createElement('div')
    document.body.append(host)
    const app = createApp({ render: () => h(ProductVersions, { productKey: 'tee' }) }).use(i18n)
    app.mount(host)
    mounted = { unmount: () => app.unmount() }
    await settle()
    const rows = [...host.querySelectorAll('[data-testid="material-list"] tbody tr')]
      .map(row => [...row.querySelectorAll('td')].map(td => td.textContent!.trim()))
    expect(rows).toEqual([
      ['Bobbin thread (Type L)', '0.00214289318843701', 'lb', 'S20', 'embroidery-calculator 0.1.0', 'derived'],
      ['Backing, pre-cut sheet Rounded up for the whole order, so it reads high per piece.', '1.05', 'each', 'None', 'embroidery-calculator 0.1.0', 'estimated'],
    ])
    // Only the whole-count line (unit each, rounded up for the order by the embroidery calculator) carries the note.
    expect(host.querySelectorAll('[data-testid="material-list"] [data-testid="rounded-up"]')).toHaveLength(1)
  })
})

describe('the math view of an imported step', () => {
  it('shows its basic minutes as taken from its calculator, by name and version', async () => {
    const { default: MathView } = await import('@/screens/MathView.vue')
    const answer: VersionMinutes = {
      allowance_form: 'add-on', personal_fatigue_percent: '15', machine_delay_percent: '5', personal_fatigue_decimal: '0.15', machine_delay_decimal: '0.05',
      steps: [{ op_id: 'S20', kind: 'machine_held', time_basis: 'per_piece', basic_min: '2.2777777777777777', machine_run_min: null, machine_delay_applies: true, allowance_factor: '1.2', allowed_min: '2.73333333333333324' }],
      per_piece_total: null,
      slowest: [],
      coded: {},
    }
    const host = document.createElement('div')
    document.body.append(host)
    const app = createApp({ render: () => h(MathView, { answer, operations: opened.operations }) }).use(i18n)
    app.mount(host)
    mounted = { unmount: () => app.unmount() }
    await nextTick()
    expect(host.querySelector('[data-step="S20"] [data-testid="calculator-note"]')!.textContent!.trim())
      .toBe('Basic minutes 2.2777777777777777, taken from embroidery-calculator 0.1.0: imported, not worked out here.')
  })

  it('shows a harness step\'s allowed minutes as taken from its calculator, and its basic minutes as worked back', async () => {
    const { default: MathView } = await import('@/screens/MathView.vue')
    const harness = { name: 'panel-harness-calculator', version: '1.0.0' }
    const operations = [{ ...opened.operations[1]!, op_id: 'S30', kind: 'manual' as const, basic_time_min: 0.9, calculator: harness }]
    const answer: VersionMinutes = {
      allowance_form: 'add-on', personal_fatigue_percent: '15', machine_delay_percent: '5', personal_fatigue_decimal: '0.15', machine_delay_decimal: '0.05',
      steps: [{ op_id: 'S30', kind: 'manual', time_basis: 'per_piece', basic_min: '0.9', machine_run_min: null, machine_delay_applies: false, allowance_factor: '1.15', allowed_min: '1.035' }],
      per_piece_total: null,
      slowest: [],
      coded: {},
      imported: { S30: { calculator: harness, allowance_included: true } },
    }
    const host = document.createElement('div')
    document.body.append(host)
    const app = createApp({ render: () => h(MathView, { answer, operations }) }).use(i18n)
    app.mount(host)
    mounted = { unmount: () => app.unmount() }
    await nextTick()
    expect(host.querySelector('[data-step="S30"] [data-testid="calculator-note"]')!.textContent!.trim())
      .toBe('Allowed minutes 1.035, taken from panel-harness-calculator 1.0.0 with its own allowance included; basic minutes 0.9 are worked back from them: allowed minutes ÷ allowance factor.')
  })
})
