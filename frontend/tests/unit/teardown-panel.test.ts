import type { Teardown, TeardownSeam } from '@/lib/api'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { createApp, h } from 'vue'
import { i18n } from '@/i18n'
import { DEFAULT_SETTINGS } from '@/lib/api'
import { detailsOf, formOf, seamsWithoutStill, withSeamMark } from '@/lib/teardown'
import TeardownPanel from '@/screens/TeardownPanel.vue'
import { SOLO } from './sessionFixture'

// The table-mode teardown screen mounted with Vue, in jsdom (SPEC S5, AC6). Only fetch and the still taken from the video
// are replaced: jsdom draws no video frames. The backend's own answers, each seam's GSD figures, handling and basic
// minutes, are checked in backend/tests/test_teardowns.py and through the browser in tests/e2e/table-teardown.spec.ts; the
// page works none of them out, so the figures here are the backend's, written as it gives them.

vi.mock('@/lib/still', () => ({ captureStill: vi.fn(async () => new Blob(['still'], { type: 'image/jpeg' })) }))

const filledSeam: TeardownSeam = {
  n: 1,
  mark: 1.5,
  operation: 'Close the side seam',
  phase: 'assembly',
  length: { value: 20, unit: 'in' },
  rpm: 4000,
  stitches_per_length: 12,
  guide: 'M',
  stop: 'A',
  handling: [{ from: 'starter', key: 'r04' }],
  figures: {
    codes: 'S20MA',
    errors: [],
    gsd: {
      system: 'GSD',
      pace_level: 'MTM100',
      library: null,
      codes: [],
      tmu_sum: '140.6',
      minutes_per_tmu: '0.0006',
      basic_min: '0.08436',
      speed_term: 'banded_rpm',
      bursts: [{ code: 'S20MA', count: 1, length: '20', unit: 'in', guide: 'M', guide_factor: '1.2', stop: 'A', stop_tmu: '0', rpm: '4000', stitches_per_length: '12', mst: '5', speed: { mode: 'banded_rpm', factor: '1.03' }, sewing_term: '123.6', start_stop_tmu: '17', tmu: '140.6', tmu_total: '140.6', minutes: '0.08436' }],
    },
    starter: [{ key: 'r04', en: 'Trim threads', es: 'Cortar hilos', kind: 'manual', study: 'rahman-2023', machine_type: 'manual_table', smv: '0.241', allowance_factor: '1.15', basic_min: '0.20957', stored: 0.20957 }],
    gsd_basic_min: '0.08436',
    basic_min: '0.29393',
    stored: 0.08436,
  },
}

function teardown(over: Partial<Teardown> = {}): Teardown {
  return {
    id: 1, product_key: 'tee', version: 1, product_name: null, created_at: '2027-01-05T10:00:00Z', video: true,
    seams: [], status: 'open', saved_version: null, saved_at: null, stills: [], complete: false,
    settings: { pace_level: 'MTM100', speed_term: 'banded_rpm', personal_fatigue_percent: 15, machine_delay_percent: 5 },
    phases: [{ key: 'assembly', en: 'Assembly', es: 'Assembly' }],
    gsd_library: null,
    starter_steps: [{ key: 'r04', en: 'Trim threads', es: 'Cortar hilos', kind: 'manual', smv: 0.241 }],
    parts_map: null,
    ...over,
  }
}

const settle = () => new Promise(resolve => setTimeout(resolve, 30))
const clean = (element: Element | null) => element?.textContent?.replace(/\s+/g, ' ').trim()

// A stand-in backend: the answers given, by method and path; every request is recorded with its body.
function backend(answers: Record<string, unknown>) {
  return vi.fn(async (path: string, init?: RequestInit) => {
    const key = `${init?.method ?? 'GET'} ${path}`
    if (!(key in answers))
      return new Response(JSON.stringify({ detail: `no answer for ${key}` }), { status: 404 })
    return new Response(JSON.stringify(answers[key]), { status: 200 })
  })
}

let unmount: (() => void) | undefined
afterEach(() => {
  unmount?.()
  vi.unstubAllGlobals()
  i18n.global.locale.value = 'en'
})

async function mountPanel(answers: Record<string, unknown>, props: Record<string, unknown> = { productKey: 'tee', version: 1, next: 2 }) {
  const fetched = backend({ 'GET /api/session': SOLO, ...answers })
  vi.stubGlobal('fetch', fetched)
  const saved: [string, number][] = []
  const host = document.createElement('div')
  document.body.append(host)
  const app = createApp({ render: () => h(TeardownPanel, { ...props, onSaved: (key: string, n: number) => saved.push([key, n]) }) }).use(i18n)
  app.mount(host)
  unmount = () => app.unmount()
  await settle()
  return { host, fetched, saved }
}

const features = (on: boolean) => ({ video_upload: on, max_video_bytes: 1024 ** 3, video_types: ['video/mp4', 'video/quicktime', 'video/webm'] })
const sent = (fetched: ReturnType<typeof backend>, key: string) => fetched.mock.calls
  .filter(([path, init]) => `${init?.method ?? 'GET'} ${path}` === key)
  .map(([, init]) => init?.body)

function type(element: HTMLInputElement | HTMLSelectElement, value: string) {
  element.value = value
  element.dispatchEvent(new Event(element instanceof HTMLSelectElement ? 'change' : 'input'))
}

describe('the teardown screen', () => {
  it('says video upload is off and offers no teardown when the install has it off', async () => {
    const { host } = await mountPanel({ 'GET /api/features': features(false), 'GET /api/products/tee/teardowns': [] })
    expect(clean(host.querySelector('[data-testid="teardown-off"]'))).toBe(i18n.global.t('teardown.off'))
    expect(host.querySelector('[data-testid="teardown-start"]')).toBeNull()
  })

  it('starts a teardown of the version shown and offers the upload the study uses', async () => {
    const { host, fetched } = await mountPanel({
      'GET /api/features': features(true),
      'GET /api/products/tee/teardowns': [],
      'POST /api/products/tee/teardowns': teardown({ video: false }),
    })
    const start = host.querySelector<HTMLButtonElement>('[data-testid="teardown-start"]')!
    expect(clean(start)).toBe('Start a teardown of version 1')
    start.click()
    await settle()
    expect(sent(fetched, 'POST /api/products/tee/teardowns')).toEqual([JSON.stringify({ version: 1 })])
    expect(host.querySelector('[data-testid="teardown-file"]')?.getAttribute('accept')).toBe('video/mp4,video/quicktime,video/webm')
  })

  it('starts a new product\'s teardown with its name and the default settings', async () => {
    const { host, fetched } = await mountPanel({
      'GET /api/features': features(true),
      'GET /api/teardowns': [],
      'POST /api/products/new-tee/teardowns': teardown({ product_key: 'new-tee', version: null, product_name: 'New tee', video: false }),
    }, {})
    const start = host.querySelector<HTMLButtonElement>('[data-testid="teardown-start"]')!
    expect(start.disabled).toBe(true)
    type(host.querySelector<HTMLInputElement>('[data-testid="teardown-name"]')!, 'New tee')
    await settle()
    start.click()
    await settle()
    expect(sent(fetched, 'POST /api/products/new-tee/teardowns')).toEqual([JSON.stringify({ product_name: 'New tee', settings: DEFAULT_SETTINGS })])
    expect(clean(host.querySelector('#current-teardown'))).toBe('Teardown 1, new product New tee')
  })

  it('marks a seam at the video\'s time and keeps its still', async () => {
    const marked = teardown({ seams: [{ n: 1, mark: 2.5, figures: null }] })
    const { host, fetched } = await mountPanel({
      'GET /api/features': features(true),
      'GET /api/products/tee/teardowns': [teardown()],
      'POST /api/teardowns/1/seams': marked,
      'PUT /api/teardowns/1/stills/1': { ...marked, stills: [1] },
    })
    host.querySelector<HTMLButtonElement>('[data-testid="teardown-list"] tbody button')!.click()
    await settle()
    const player = host.querySelector<HTMLVideoElement>('[data-testid="teardown-video"]')!
    expect(player.getAttribute('src')).toBe('/api/teardowns/1/video')
    Object.defineProperty(player, 'currentTime', { value: 2.5, configurable: true })
    host.querySelector<HTMLButtonElement>('[data-testid="teardown-mark"]')!.click()
    await settle()
    expect(sent(fetched, 'POST /api/teardowns/1/seams')).toEqual([JSON.stringify({ mark: 2.5 })])
    expect(sent(fetched, 'PUT /api/teardowns/1/stills/1')).toHaveLength(1)
    expect(clean(host.querySelector('[data-testid="teardown-marks"]'))).toBe('Seams marked: 1. Each mark keeps a still; fill in each seam below.')
    expect(host.querySelector('[data-seam="1"] img')?.getAttribute('alt')).toBe('Still of seam 1')

    // A mark not after the last one is refused here, with nothing sent.
    Object.defineProperty(player, 'currentTime', { value: 1, configurable: true })
    host.querySelector<HTMLButtonElement>('[data-testid="teardown-mark"]')!.click()
    await settle()
    expect(sent(fetched, 'POST /api/teardowns/1/seams')).toHaveLength(1)
    expect(clean(host.querySelector('[data-testid="teardown-errors"]'))).toBe(i18n.global.t('teardown.notAfter'))
  })

  it('offers the parts of the version\'s parts map and sends the part a seam corrects', async () => {
    const marked = teardown({ seams: [{ ...filledSeam, figures: null }], stills: [1], parts_map: { anatomy_id: 4, parts: [{ n: 2, name: 'Side seam' }] } })
    const { host, fetched } = await mountPanel({
      'GET /api/features': features(true),
      'GET /api/products/tee/teardowns': [marked],
      'PUT /api/teardowns/1/seams/1': marked,
    })
    host.querySelector<HTMLButtonElement>('[data-testid="teardown-list"] tbody button')!.click()
    await settle()
    const seam = host.querySelector('[data-seam="1"]')!
    const part = seam.querySelector<HTMLSelectElement>('select[aria-label="Part it corrects, seam 1"]')!
    expect([...part.options].map(clean)).toEqual(['None', 'Part 2, Side seam'])
    type(part, '2')
    await settle()
    seam.querySelector<HTMLButtonElement>('[data-testid="seam-save-1"]')!.click()
    await settle()
    expect(JSON.parse(sent(fetched, 'PUT /api/teardowns/1/seams/1')[0] as string).part).toBe(2)
  })

  it('sends a seam\'s details as typed, a blank left out, and the starter handling picked', async () => {
    const marked = teardown({ seams: [{ n: 1, mark: 1.5, figures: null }], stills: [1] })
    const { host, fetched } = await mountPanel({
      'GET /api/features': features(true),
      'GET /api/products/tee/teardowns': [marked],
      'PUT /api/teardowns/1/seams/1': marked,
    })
    host.querySelector<HTMLButtonElement>('[data-testid="teardown-list"] tbody button')!.click()
    await settle()
    const seam = host.querySelector('[data-seam="1"]')!
    const [name, length, rpm, density] = [...seam.querySelectorAll<HTMLInputElement>('input')]
    const [phase, unit, guide, stop, gsdCode, starter] = [...seam.querySelectorAll<HTMLSelectElement>('select')]
    // Each field is named with its seam, so two seams' fields never share a name.
    expect([...seam.querySelectorAll('input, select')].map(field => field.getAttribute('aria-label'))).toEqual([
      'Step name, seam 1', 'Phase, seam 1', 'Measured length, seam 1', 'Unit, seam 1', 'RPM, seam 1', 'Stitches per unit, seam 1',
      'Guide, seam 1', 'Stop, seam 1', 'Handling from the GSD library, seam 1', 'Handling from the starter library, seam 1',
    ])
    expect(gsdCode!.disabled).toBe(true)
    expect(clean(gsdCode!.options[0]!)).toBe('No GSD library is loaded')
    expect([...unit!.options].map(option => option.value)).toEqual(['', 'in', 'cm'])
    type(name!, 'Close the side seam')
    type(phase!, 'assembly')
    type(length!, '20,5')
    type(rpm!, '4000')
    type(density!, '')
    type(guide!, 'M')
    type(stop!, 'A')
    type(starter!, 'r04')
    await settle()
    const add = [...seam.querySelectorAll('button')].find(button => clean(button) === 'Add the starter step to seam 1')!
    add.click()
    await settle()
    expect(clean(seam.querySelector('li span'))).toBe('Starter step Trim threads')
    // The same starter step picked twice: each "Remove" button names its position, so no two share a name.
    add.click()
    await settle()
    const removes = () => [...seam.querySelectorAll<HTMLButtonElement>('li button')]
    expect(removes().map(clean)).toEqual(['Remove handling 1, Starter step Trim threads, from seam 1', 'Remove handling 2, Starter step Trim threads, from seam 1'])
    removes()[1]!.click()
    await settle()
    expect(removes().map(clean)).toEqual(['Remove handling 1, Starter step Trim threads, from seam 1'])
    seam.querySelector<HTMLButtonElement>('[data-testid="seam-save-1"]')!.click()
    await settle()
    expect(sent(fetched, 'PUT /api/teardowns/1/seams/1')).toEqual([JSON.stringify({
      operation: 'Close the side seam',
      phase: 'assembly',
      guide: 'M',
      stop: 'A',
      handling: [{ from: 'starter', key: 'r04' }],
      length: { value: 20.5 },
      rpm: 4000,
    })])
  })

  it('shows the backend\'s figures for each seam, bracketed, and saves the next version', async () => {
    const done = teardown({ seams: [filledSeam], stills: [1], complete: true })
    const kept = { ...done, status: 'saved' as const, video: false, saved_version: 2 }
    const { host, fetched, saved } = await mountPanel({
      'GET /api/features': features(true),
      'GET /api/products/tee/teardowns': [done],
      'POST /api/teardowns/1/save': { version: { sequence: { key: 'tee', version: 2 } }, teardown: kept },
    })
    host.querySelector<HTMLButtonElement>('[data-testid="teardown-list"] tbody button')!.click()
    await settle()
    const lines = [...host.querySelectorAll('[data-testid="seam-figures-1"] p')].map(clean)
    expect(lines).toEqual([
      'Codes: S20MA',
      'MST = ((12) ÷ ((4000) × (0.0006))) = 5',
      'Sewing term = ((5) × (20) × (1.2) × (1.03)) = 123.6',
      'TMU = ((123.6) + (17) + (0)) = 140.6',
      'GSD minutes = ((140.6) × (0.0006)) = 0.08436',
      'Trim threads = ((0.241) ÷ (1.15)) = 0.20957',
      'Basic minutes = ((0.08436) + (0.20957)) = 0.29393',
    ])
    const save = host.querySelector<HTMLButtonElement>('[data-testid="teardown-save"]')!
    expect(clean(save)).toBe('Save version 2 with these seams')
    save.click()
    await settle()
    expect(sent(fetched, 'POST /api/teardowns/1/save')).toEqual([JSON.stringify({ lang: 'en' })])
    expect(saved).toEqual([['tee', 2]])
    expect(clean(host.querySelector('[data-testid="teardown-saved"]'))).toBe('Version 2 saved with 2 draft steps (seams: 1); the video was deleted.')
    expect(host.querySelector('[data-testid="teardown-video"]')).toBeNull()
  })

  it('writes the figures with a decimal comma in Spanish', async () => {
    i18n.global.locale.value = 'es'
    const { host } = await mountPanel({
      'GET /api/features': features(true),
      'GET /api/products/tee/teardowns': [teardown({ seams: [filledSeam], stills: [1], complete: true })],
    })
    host.querySelector<HTMLButtonElement>('[data-testid="teardown-list"] tbody button')!.click()
    await settle()
    expect(clean(host.querySelector('[data-testid="seam-basic-1"]'))).toBe('Minutos básicos = ((0,08436) + (0,20957)) = 0,29393')
  })

  it('discards an open teardown after one question', async () => {
    const { host, fetched } = await mountPanel({
      'GET /api/features': features(true),
      'GET /api/products/tee/teardowns': [teardown()],
      'DELETE /api/teardowns/1': { discarded: 1 },
    })
    host.querySelector<HTMLButtonElement>('[data-testid="teardown-list"] tbody button')!.click()
    await settle()
    host.querySelector<HTMLButtonElement>('[data-testid="teardown-discard"]')!.click()
    await settle()
    expect(clean(host.querySelector('#teardown-discard-question'))).toBe(i18n.global.t('teardown.discardConfirm', { n: 1 }))
    host.querySelector<HTMLButtonElement>('[data-testid="teardown-discard-yes"]')!.click()
    await settle()
    expect(sent(fetched, 'DELETE /api/teardowns/1')).toHaveLength(1)
    expect(clean(host.querySelector('[data-testid="teardown-discarded"]'))).toBe('Teardown 1 was discarded with its video, seams and stills.')
    expect(host.querySelector('[data-testid="current-teardown"]')).toBeNull()
  })
})

describe('the teardown helpers', () => {
  it('take a mark only after the last one', () => {
    expect(withSeamMark([], 0)).toEqual([0])
    expect(withSeamMark([1], 2)).toEqual([1, 2])
    expect(withSeamMark([1], 1)).toBeNull()
    expect(withSeamMark([1], Number.NaN)).toBeNull()
  })

  it('send a seam as typed, never reading a blank as 0 or picking a unit', () => {
    const form = { ...formOf({ n: 1, mark: 1, figures: null }), length: ' ', rpm: '3,5', density: 'ten' }
    expect(detailsOf(form)).toEqual({ operation: '', phase: '', guide: '', stop: '', handling: [], length: {}, rpm: 3.5, stitches_per_length: 'ten' })
    expect(formOf(filledSeam)).toEqual({ operation: 'Close the side seam', phase: 'assembly', length: '20', unit: 'in', rpm: '4000', density: '12', guide: 'M', stop: 'A', handling: [{ from: 'starter', key: 'r04' }], part: '' })
    // A seam that names the part it corrects sends its number; none sends no part.
    expect(formOf({ ...filledSeam, part: 2 }).part).toBe('2')
    expect(detailsOf({ ...formOf(filledSeam), part: '2' }).part).toBe(2)
    expect('part' in detailsOf(formOf(filledSeam))).toBe(false)
  })

  it('name the seams with no still', () => {
    expect(seamsWithoutStill(3, [1, 3])).toEqual([2])
  })
})
