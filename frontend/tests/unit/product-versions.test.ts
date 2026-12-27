import type { SequenceFile, VersionMinutes } from '@/lib/api'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { createApp, h } from 'vue'
import { i18n } from '@/i18n'
import ProductVersions from '@/screens/ProductVersions.vue'

// The product screen mounted with Vue, in jsdom. Only fetch is replaced, answering as the backend does; the backend's
// own answers are checked in backend/tests/test_allowances.py and through the browser in tests/e2e/allowances.spec.ts.
// Allowed minutes on screen are the backend's figures, read from the minutes route: the page works none out.

const file: SequenceFile = {
  created_at: '2027-01-05T10:00:00Z',
  sequence: { key: 'tee', product_name: 'Tee', status: 'draft', version: 1, based_on_version: null },
  settings: { settings_version: 1, pace_level: 'MTM100', speed_term: 'banded_rpm', allowance_form: 'add-on', personal_fatigue_percent: 15, machine_delay_percent: 5, figure_name: 'SAM' },
  phases: [{ key: 'assembly', name: 'Assembly' }],
  operations: [
    { op_id: 'S10', step: 10, phase: 'assembly', operation: 'Join shoulders', kind: 'machine_held', predecessors: [], method: 'typed', basic_time_min: 0.5, machine_run_min: 0.25, time_basis: 'per_piece', source: 'entered' },
    { op_id: 'S20', step: 20, phase: 'assembly', operation: 'Trim threads', kind: 'manual', predecessors: ['S10'], method: 'typed', basic_time_min: 0.2, time_basis: 'per_piece', source: 'entered' },
    { op_id: 'S30', step: 30, phase: 'assembly', operation: 'Tie the bundle', kind: 'bundle_handling', predecessors: ['S20'], method: 'typed', basic_time_min: 0.5, time_basis: 'per_bundle', source: 'entered' },
  ],
}

const minutes: VersionMinutes = {
  allowance_form: 'add-on',
  personal_fatigue_percent: '15',
  machine_delay_percent: '5',
  personal_fatigue_decimal: '0.15',
  machine_delay_decimal: '0.05',
  steps: [
    { op_id: 'S10', kind: 'machine_held', time_basis: 'per_piece', basic_min: '0.5', machine_run_min: '0.25', machine_delay_applies: true, allowance_factor: '1.2', allowed_min: '0.6' },
    { op_id: 'S20', kind: 'manual', time_basis: 'per_piece', basic_min: '0.2', machine_run_min: null, machine_delay_applies: false, allowance_factor: '1.15', allowed_min: '0.23' },
    { op_id: 'S30', kind: 'bundle_handling', time_basis: 'per_bundle', basic_min: '0.5', machine_run_min: null, machine_delay_applies: false, allowance_factor: '1.15', allowed_min: '0.575' },
  ],
  per_piece_total: { op_ids: ['S10', 'S20'], basic_min: '0.7', allowed_min: '0.83' },
  coded: {},
}

const settle = () => new Promise(resolve => setTimeout(resolve, 30))

function backend() {
  return vi.fn(async (path: string) => {
    const answers: Record<string, unknown> = {
      '/api/products/tee/versions': [{ version: 1, based_on_version: null, status: 'draft', note: null, saved_at: file.created_at }],
      '/api/products/tee/versions/1': file,
      '/api/products/tee/versions/1/minutes': minutes,
    }
    return path in answers ? new Response(JSON.stringify(answers[path]), { status: 200 }) : new Response('{}', { status: 404 })
  })
}

let unmount: (() => void) | undefined
afterEach(() => {
  unmount?.()
  vi.unstubAllGlobals()
  i18n.global.locale.value = 'en'
})

async function mountScreen(locale: 'en' | 'es' = 'en') {
  i18n.global.locale.value = locale
  const fetched = backend()
  vi.stubGlobal('fetch', fetched)
  const host = document.createElement('div')
  document.body.append(host)
  const app = createApp({ render: () => h(ProductVersions, { productKey: 'tee' }) }).use(i18n)
  app.mount(host)
  unmount = () => app.unmount()
  await settle()
  return { host, fetched }
}

const clean = (element: Element) => element.textContent!.replace(/\s+/g, ' ').trim()
const row = (host: HTMLElement, opId: string) => [...host.querySelectorAll(`[data-testid="step-table"] [data-op="${opId}"] td`)].map(clean)

describe('the product screen\'s minutes', () => {
  it('shows each step\'s basic, machine run and allowed minutes, the allowed ones from the minutes route', async () => {
    const { host, fetched } = await mountScreen()
    expect(fetched.mock.calls.map(call => call[0])).toContain('/api/products/tee/versions/1/minutes')
    expect(row(host, 'S10')).toEqual(['10', 'Join shoulders', 'Machine', 'Per piece', '0.5', '0.25', '0.6'])
    expect(row(host, 'S20')).toEqual(['20', 'Trim threads', 'Manual', 'Per piece', '0.2', '', '0.23'])
    expect(row(host, 'S30')).toEqual(['30', 'Tie the bundle', 'Bundle handling', 'Per bundle', '0.5', '', '0.575'])
    expect(clean(host.querySelector('[data-testid="allowances"]')!))
      .toBe('Allowances, added on: personal and fatigue 15% on every step; machine delay 5% on machine steps.')
  })

  it('shows the total per piece with the step whose time basis is per bundle apart, not added in', async () => {
    const { host } = await mountScreen()
    const totals = [...host.querySelectorAll('[data-testid="totals"] tbody tr')].map(tr => [...tr.children].map(clean))
    expect(totals).toEqual([
      ['Total per piece', '0.7', '0.83'],
      ['S30, per bundle (not in the total)', '0.5', '0.575'],
    ])
  })

  it('opens the math view with one tap and closes it with another', async () => {
    const { host } = await mountScreen()
    expect(host.querySelector('[data-testid="math-view"]')).toBeNull()
    const button = host.querySelector<HTMLButtonElement>('[data-testid="math-button"]')!
    expect(clean(button)).toBe('See the math')
    button.click()
    await settle()
    expect(host.querySelector('[data-testid="math-view"] [data-step="S10"]')).not.toBeNull()
    expect(button.getAttribute('aria-pressed')).toBe('true')
    button.click()
    await settle()
    expect(host.querySelector('[data-testid="math-view"]')).toBeNull()
  })

  it('shows the figures with a decimal comma in Spanish', async () => {
    const { host } = await mountScreen('es')
    expect(row(host, 'S10').slice(3)).toEqual(['Por pieza', '0,5', '0,25', '0,6'])
    expect(clean(host.querySelector('[data-testid="math-button"]')!)).toBe('Ver el cálculo')
  })
})
