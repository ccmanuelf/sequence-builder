import type { ReleasedRow, SequenceFile, VersionMinutes } from '@/lib/api'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createApp, h, nextTick } from 'vue'
import { i18n } from '@/i18n'
import FrontDoor from '@/screens/FrontDoor.vue'
import { setSession } from '@/lib/session'
import { SOLO } from './sessionFixture'

// The front door mounted with Vue, in jsdom (SPEC S1, AC8). Only fetch is replaced, answering as the backend does; the
// backend's own answers are checked in backend/tests/test_front_door.py and through the browser in
// tests/e2e/front-door.spec.ts. Every figure on screen is the minutes route's, and the slowest steps are the ones it
// names.

const file: SequenceFile = {
  created_at: '2027-01-05T10:00:00Z',
  sequence: { key: 'tee', product_name: 'Tee', status: 'released', version: 2, based_on_version: 1 },
  settings: { settings_version: 1, pace_level: 'MTM100', speed_term: 'banded_rpm', allowance_form: 'add-on', personal_fatigue_percent: 15, machine_delay_percent: 5, figure_name: 'SAM' },
  phases: [{ key: 'assembly', name: 'Assembly' }],
  operations: [
    { op_id: 'S10', step: 10, phase: 'assembly', operation: 'Join shoulders', kind: 'machine_held', predecessors: [], method: 'typed', basic_time_min: 0.5, time_basis: 'per_piece', source: 'entered' },
    { op_id: 'S20', step: 20, phase: 'assembly', operation: 'Trim threads', kind: 'manual', predecessors: [], method: 'MTM-SD', basic_time_min: 0.2, time_basis: 'per_piece', source: 'table' },
    { op_id: 'S30', step: 30, phase: 'assembly', operation: 'Tie the bundle', kind: 'bundle_handling', predecessors: [], method: 'typed', basic_time_min: 0.5, time_basis: 'per_bundle', source: 'entered' },
  ],
}

const minutes: VersionMinutes = {
  allowance_form: 'add-on',
  personal_fatigue_percent: '15',
  machine_delay_percent: '5',
  personal_fatigue_decimal: '0.15',
  machine_delay_decimal: '0.05',
  steps: [
    { op_id: 'S10', kind: 'machine_held', time_basis: 'per_piece', basic_min: '0.5', machine_run_min: null, machine_delay_applies: true, allowance_factor: '1.2', allowed_min: '0.6' },
    { op_id: 'S20', kind: 'manual', time_basis: 'per_piece', basic_min: '0.2', machine_run_min: null, machine_delay_applies: false, allowance_factor: '1.15', allowed_min: '0.23' },
    { op_id: 'S30', kind: 'bundle_handling', time_basis: 'per_bundle', basic_min: '0.5', machine_run_min: null, machine_delay_applies: false, allowance_factor: '1.15', allowed_min: '0.575' },
  ],
  per_piece_total: { op_ids: ['S10', 'S20'], basic_min: '0.7', allowed_min: '0.83' },
  slowest: ['S10'],
  coded: {},
}

const released: ReleasedRow[] = [
  { key: 'tee', product_name: 'Tee', category: null, version: 2 },
  { key: 'other', product_name: 'Other', category: null, version: 1 },
]

const settle = () => new Promise(resolve => setTimeout(resolve, 30))

// The backend: released products (none until the samples load, when `empty`), the samples route, and the tee's
// version 2.
function backend(empty = false) {
  let loaded = !empty
  return vi.fn(async (path: string, init?: RequestInit) => {
    if (path === '/api/samples' && init?.method === 'POST') {
      loaded = true
      return new Response(JSON.stringify({ loaded: ['tee'], present: [] }), { status: 201 })
    }
    const answers: Record<string, unknown> = {
      '/api/released': loaded ? released : [],
      '/api/products/tee/versions/2': file,
      '/api/products/tee/versions/2/minutes': minutes,
    }
    return path in answers ? new Response(JSON.stringify(answers[path]), { status: 200 }) : new Response('{}', { status: 404 })
  })
}

let unmount: (() => void) | undefined
// The one user of solo mode, Admin, as the app reads it before any screen shows (App.vue).
beforeEach(() => setSession(SOLO))
afterEach(() => {
  unmount?.()
  vi.unstubAllGlobals()
  i18n.global.locale.value = 'en'
})

async function mountScreen(locale: 'en' | 'es' = 'en', empty = false) {
  i18n.global.locale.value = locale
  const fetched = backend(empty)
  vi.stubGlobal('fetch', fetched)
  const toProducts = vi.fn()
  const host = document.createElement('div')
  document.body.append(host)
  const app = createApp({ render: () => h(FrontDoor, { onProducts: toProducts }) }).use(i18n)
  app.mount(host)
  unmount = () => app.unmount()
  await settle()
  return { host, fetched, toProducts }
}

const clean = (element: Element | null) => element!.textContent!.replace(/\s+/g, ' ').trim()

async function pick(host: HTMLElement, key: string) {
  const select = host.querySelector<HTMLSelectElement>('[data-testid="front-pick"]')!
  select.value = key
  select.dispatchEvent(new Event('change'))
  await settle()
}

const steps = (host: HTMLElement) => [...host.querySelectorAll('[data-testid="front-steps"] tbody tr')]
  .map(tr => [tr.getAttribute('data-op'), ...[...tr.querySelectorAll('td')].map(clean)])

describe('the front door', () => {
  it('offers only the released products, each at its newest released version, and shows nothing until one is picked', async () => {
    const { host, fetched } = await mountScreen()
    expect(fetched.mock.calls.map(call => call[0])).toEqual(['/api/released'])
    const options = [...host.querySelectorAll('[data-testid="front-pick"] option')].map(option => clean(option))
    expect(options).toEqual(['Pick a product', 'Tee · version 2', 'Other · version 1'])
    expect(host.querySelector('[data-testid="answer-card"]')).toBeNull()
  })

  it('names the other apps at its foot, with no product picked and with none released', async () => {
    for (const empty of [false, true]) {
      unmount?.()
      const { host } = await mountScreen('en', empty)
      expect(clean(host.querySelector('[data-testid="works-with"] h3'))).toBe('Works with the other apps')
    }
  })

  it('shows the picked product\'s allowed minutes per piece and its steps in order, the slowest marked', async () => {
    const { host, fetched } = await mountScreen()
    await pick(host, 'tee')
    expect(fetched.mock.calls.map(call => call[0])).toContain('/api/products/tee/versions/2/minutes')
    expect(clean(host.querySelector('[data-testid="answer-value"]'))).toBe('0.83')
    expect(clean(host.querySelector('[data-testid="answer-second"]'))).toBe('Tee, version 2, 3 steps')
    expect(steps(host)).toEqual([
      ['S10', '10', 'Join shoulders Slowest', '0.6'],
      ['S20', '20', 'Trim threads', '0.23'],
      ['S30', '30', 'Tie the bundle Per bundle, not in the total per piece', '0.575'],
    ])
    expect(host.querySelectorAll('[data-testid="slowest-mark"]')).toHaveLength(1)
  })

  it('opens the math view with one tap and closes it with another', async () => {
    const { host } = await mountScreen()
    await pick(host, 'tee')
    const button = host.querySelector<HTMLButtonElement>('[data-testid="front-math"]')!
    expect(clean(button)).toBe('See the math')
    button.click()
    await nextTick()
    expect(host.querySelector('[data-testid="math-view"] [data-step="S10"]')).not.toBeNull()
    button.click()
    await nextTick()
    expect(host.querySelector('[data-testid="math-view"]')).toBeNull()
  })

  it('links the four exports of the version shown, with headings in the language on screen', async () => {
    const { host } = await mountScreen()
    await pick(host, 'tee')
    const links = [...host.querySelectorAll<HTMLAnchorElement>('[data-testid="export-links"] a')]
      .map(link => [link.getAttribute('aria-label'), link.getAttribute('href')])
    expect(links).toEqual([
      ['Export version 2 as CSV', '/api/products/tee/versions/2/export/csv?lang=en'],
      ['Export version 2 as XLSX', '/api/products/tee/versions/2/export/xlsx?lang=en'],
      ['Export version 2 as PDF', '/api/products/tee/versions/2/export/pdf?lang=en'],
      ['Export version 2 as JSON', '/api/products/tee/versions/2/file'],
    ])
  })

  it('says when nothing is released, and loads the samples in one tap', async () => {
    const { host, fetched } = await mountScreen('en', true)
    expect(clean(host.querySelector('[data-testid="none-released"]'))).toContain('No product is released yet.')
    host.querySelector<HTMLButtonElement>('[data-testid="load-samples"]')!.click()
    await settle()
    expect(fetched.mock.calls.some(call => call[0] === '/api/samples' && call[1]?.method === 'POST')).toBe(true)
    // The first sample loaded is picked and shown.
    expect(host.querySelector('[data-testid="none-released"]')).toBeNull()
    expect(host.querySelector<HTMLSelectElement>('[data-testid="front-pick"]')!.value).toBe('tee')
    expect(clean(host.querySelector('[data-testid="answer-value"]'))).toBe('0.83')
  })

  it('opens the engineer screens with one tap', async () => {
    const { host, toProducts } = await mountScreen()
    host.querySelector<HTMLButtonElement>('[data-testid="to-products"]')!.click()
    expect(toProducts).toHaveBeenCalledOnce()
  })

  it('shows the figures with a decimal comma in Spanish, and asks for Spanish headings', async () => {
    const { host } = await mountScreen('es')
    await pick(host, 'tee')
    expect(clean(host.querySelector('[data-testid="answer-value"]'))).toBe('0,83')
    expect(steps(host)[0]).toEqual(['S10', '10', 'Join shoulders Más lento', '0,6'])
    expect(host.querySelector('[data-export="pdf"]')!.getAttribute('href')).toBe('/api/products/tee/versions/2/export/pdf?lang=es')
    expect(clean(host.querySelector('[data-testid="to-products"]'))).toBe('Productos y editor de pasos')
  })
})
