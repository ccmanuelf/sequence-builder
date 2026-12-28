import type { SelfDocStudy } from '@/lib/api'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { createApp, h } from 'vue'
import { i18n } from '@/i18n'
import { videoTypeOf } from '@/lib/api'
import { marksNeeded, missingStills, RATINGS, sizeText, withCycleRating, withMark } from '@/lib/study'
import StudyPanel from '@/screens/StudyPanel.vue'
import { SOLO, sessionAs } from './sessionFixture'

// The Self-doc study screen mounted with Vue, in jsdom (SPEC S4, AC5). Only fetch and the still taken from the video
// are replaced: jsdom draws no video frames. The backend's own answers, the readings, the spread check and the basic
// minutes, are checked in backend/tests/test_studies.py and through the browser in tests/e2e/self-doc.spec.ts; the page
// works none of them out, so the figures here are the backend's, written as it gives them.

vi.mock('@/lib/still', () => ({ captureStill: vi.fn(async () => new Blob(['still'], { type: 'image/jpeg' })) }))

const operations = [
  { op_id: 'S10', step: 10, phase: 'assembly', operation: 'Join shoulders', kind: 'machine_held' as const, predecessors: [], method: 'typed', basic_time_min: 0.4, time_basis: 'per_piece' as const, source: 'entered' },
  { op_id: 'S20', step: 20, phase: 'assembly', operation: 'Embroider', kind: 'machine_held' as const, predecessors: [], method: 'calculator', basic_time_min: 2, time_basis: 'per_piece' as const, source: 'derived', calculator: { name: 'embroidery-calculator', version: '0.1.0' } },
]

const EVEN = [0, 30, 61, 90, 120, 152, 180, 210, 241, 270, 300]
const seconds = ['30', '31', '29', '30', '32', '28', '30', '31', '29', '30']

function study(over: Partial<SelfDocStudy> = {}): SelfDocStudy {
  return {
    id: 1, product_key: 'tee', version: 1, op_id: 'S10', operation: 'Join shoulders', created_at: '2027-01-05T10:00:00Z',
    video: true, cycles: 10, marks: [], rating: 'normal', cycle_ratings: {}, status: 'open', approved_version: null,
    approved_at: null, wide_spread: false, stills: [], marks_needed: 11, readings: [], complete: false, spread: null,
    basic: null, ...over,
  }
}

const complete = (over: Partial<SelfDocStudy> = {}) => study({
  marks: EVEN,
  rating: 'fast',
  stills: [1, 2, 3, 4, 5, 6, 7, 8, 9, 10],
  readings: seconds.map((s, i) => ({ cycle: i + 1, seconds: s, minutes: String(Number(s) / 60), rating: 110, rated_apart: false })),
  complete: true,
  spread: { factor: 40, confidence_percent: 95, accuracy_percent: 5, n: 10, sum: '300', sum_of_squares: '9012', required: '2.13333', wide: false, offer_cycles: null },
  basic: { rated_sum: '330', n: 10, basic_min: '0.55' },
  ...over,
})

const wide = () => complete({
  rating: 'normal',
  spread: { factor: 40, confidence_percent: 95, accuracy_percent: 5, n: 10, sum: '300', sum_of_squares: '9450', required: '80', wide: true, offer_cycles: 80 },
  basic: { rated_sum: '300', n: 10, basic_min: '0.5' },
})

const settle = () => new Promise(resolve => setTimeout(resolve, 30))
const clean = (element: Element | null) => element?.textContent?.replace(/\s+/g, ' ').trim()

// Answers a stand-in route gives in turn, one per request, the last one again after that.
class InTurn {
  constructor(readonly answers: unknown[]) {}
  next() {
    return this.answers.length > 1 ? this.answers.shift() : this.answers[0]
  }
}
const inTurn = (...answers: unknown[]) => new InTurn(answers)

// A stand-in backend: the answers given, by method and path; every request is recorded with its body.
function backend(answers: Record<string, unknown>) {
  return vi.fn(async (path: string, init?: RequestInit) => {
    const key = `${init?.method ?? 'GET'} ${path}`
    if (!(key in answers))
      return new Response(JSON.stringify({ detail: `no answer for ${key}` }), { status: 404 })
    const answer = answers[key]
    return new Response(JSON.stringify(answer instanceof InTurn ? answer.next() : answer), { status: 200 })
  })
}

let unmount: (() => void) | undefined
afterEach(() => {
  unmount?.()
  vi.unstubAllGlobals()
  i18n.global.locale.value = 'en'
})

async function mountPanel(answers: Record<string, unknown>, locale: 'en' | 'es' = 'en') {
  i18n.global.locale.value = locale
  const fetched = backend({ 'GET /api/session': SOLO, ...answers })
  vi.stubGlobal('fetch', fetched)
  const saved: number[] = []
  const host = document.createElement('div')
  document.body.append(host)
  const app = createApp({ render: () => h(StudyPanel, { productKey: 'tee', version: 1, operations, next: 2, onSaved: (n: number) => saved.push(n) }) }).use(i18n)
  app.mount(host)
  unmount = () => app.unmount()
  await settle()
  return { host, fetched, saved }
}

const features = (on: boolean) => ({ video_upload: on, max_video_bytes: 1024 ** 3, video_types: ['video/mp4', 'video/quicktime', 'video/webm'] })
const sent = (fetched: ReturnType<typeof backend>, key: string) => fetched.mock.calls
  .filter(([path, init]) => `${init?.method ?? 'GET'} ${path}` === key)
  .map(([, init]) => init?.body)

describe('the Self-doc study screen', () => {
  it('says video upload is off and offers no study when the install has it off', async () => {
    const { host } = await mountPanel({ 'GET /api/features': features(false), 'GET /api/products/tee/studies': [] })
    expect(clean(host.querySelector('[data-testid="study-off"]'))).toBe(i18n.global.t('study.off'))
    expect(host.querySelector('[data-testid="study-start"]')).toBeNull()
  })

  it('offers the version\'s steps but a calculator\'s, and starts a study of the one picked', async () => {
    const { host, fetched } = await mountPanel({
      'GET /api/features': features(true),
      'GET /api/products/tee/studies': [],
      'POST /api/products/tee/studies': study({ video: false }),
    })
    const options = [...host.querySelectorAll('[data-testid="study-step"] option')].map(clean)
    expect(options).toEqual(['S10 · Join shoulders'])
    const start = host.querySelector<HTMLButtonElement>('[data-testid="study-start"]')!
    expect(clean(start)).toBe('Start a study of this step, version 1')
    start.click()
    await settle()
    expect(sent(fetched, 'POST /api/products/tee/studies')).toEqual([JSON.stringify({ version: 1, op_id: 'S10' })])
    expect(host.querySelector('[data-testid="study-file"]')?.getAttribute('accept')).toBe('video/mp4,video/quicktime,video/webm')
  })

  it('marks a cycle start at the video\'s time and keeps that cycle\'s still', async () => {
    const { host, fetched } = await mountPanel({
      'GET /api/features': features(true),
      'GET /api/products/tee/studies': [study({ marks: [0, 30] })],
      'PUT /api/studies/1': study({ marks: [0, 30, 61.5] }),
      'PUT /api/studies/1/stills/3': study({ marks: [0, 30, 61.5], stills: [3] }),
    })
    host.querySelector<HTMLButtonElement>('[data-study="1"] button')!.click()
    await settle()
    const player = host.querySelector<HTMLVideoElement>('[data-testid="study-video"]')!
    expect(player.getAttribute('src')).toBe('/api/studies/1/video')
    Object.defineProperty(player, 'currentTime', { value: 61.5, configurable: true })
    host.querySelector<HTMLButtonElement>('[data-testid="study-mark"]')!.click()
    await settle()
    expect(sent(fetched, 'PUT /api/studies/1')).toEqual([JSON.stringify({ cycles: 10, marks: [0, 30, 61.5], rating: 'normal', cycle_ratings: {} })])
    expect(sent(fetched, 'PUT /api/studies/1/stills/3')).toHaveLength(1)
    expect(clean(host.querySelector('[data-testid="study-marks"]'))).toBe('Marks: 3 of 11. 10 cycles take 11 marks: one at each cycle start, the last one ending cycle 10.')

    // A mark not after the last one is refused here, with nothing sent.
    Object.defineProperty(player, 'currentTime', { value: 10, configurable: true })
    host.querySelector<HTMLButtonElement>('[data-testid="study-mark"]')!.click()
    await settle()
    expect(sent(fetched, 'PUT /api/studies/1')).toHaveLength(1)
    expect(clean(host.querySelector('[data-testid="study-errors"]'))).toBe(i18n.global.t('study.notAfter'))
  })

  it('shows the backend\'s readings, spread check and basic minutes, and approves with no tag', async () => {
    const approved = complete({ status: 'approved', video: false, approved_version: 2 })
    const { host, fetched, saved } = await mountPanel({
      'GET /api/features': features(true),
      'GET /api/products/tee/studies': [complete()],
      'POST /api/studies/1/approve': { version: { sequence: { version: 2 } }, study: approved },
    })
    host.querySelector<HTMLButtonElement>('[data-study="1"] button')!.click()
    await settle()
    const rows = [...host.querySelectorAll('[data-testid="study-readings"] tbody tr')].map(tr => clean(tr.children[2]!))
    expect(rows).toEqual(seconds)
    expect(clean(host.querySelector('[data-testid="study-required"]'))).toBe('Required cycles = ((40 × √((10 × 9012) − (300 × 300))) ÷ (300))² = 2.13333')
    expect(host.querySelector('[data-testid="study-wide"]')).toBeNull()
    expect(clean(host.querySelector('[data-testid="study-basic"]'))).toBe('Basic minutes = (((330) ÷ (10)) ÷ (60)) = 0.55')
    const approve = host.querySelector<HTMLButtonElement>('[data-testid="study-approve"]')!
    expect(clean(approve)).toBe('Approve and save version 2')
    approve.click()
    await settle()
    expect(sent(fetched, 'POST /api/studies/1/approve')).toEqual([JSON.stringify({ wide_spread: false })])
    expect(saved).toEqual([2])
    expect(clean(host.querySelector('[data-testid="study-approved"]'))).toBe('Approved: saved as version 2, the step measured. The video was deleted; the marks, ratings and stills are kept.')
    expect(host.querySelector('[data-testid="study-video"]')).toBeNull()
  })

  it('warns when the readings spread widely, offers more cycles, and approves only tagged wide spread', async () => {
    const { host, fetched } = await mountPanel({
      'GET /api/features': features(true),
      'GET /api/products/tee/studies': [wide()],
      'PUT /api/studies/1': wide(),
      'POST /api/studies/1/approve': { version: { sequence: { version: 2 } }, study: { ...wide(), status: 'approved', wide_spread: true, approved_version: 2 } },
    })
    host.querySelector<HTMLButtonElement>('[data-study="1"] button')!.click()
    await settle()
    expect(clean(host.querySelector('[data-testid="study-wide"]'))).toBe('The readings spread widely: for 95% confidence and ±5% accuracy they ask for 80 cycles, more than the 10 taken. Take more cycles, or approve the study tagged wide spread.')
    host.querySelector<HTMLButtonElement>('[data-testid="study-more"]')!.click()
    await settle()
    expect(sent(fetched, 'PUT /api/studies/1')).toEqual([JSON.stringify({ cycles: 80, marks: EVEN, rating: 'normal', cycle_ratings: {} })])
    const approve = host.querySelector<HTMLButtonElement>('[data-testid="study-approve"]')!
    expect(clean(approve)).toBe('Approve tagged wide spread and save version 2')
    approve.click()
    await settle()
    expect(sent(fetched, 'POST /api/studies/1/approve')).toEqual([JSON.stringify({ wide_spread: true })])
  })

  it('keeps a still at the mark ending the last cycle, so more cycles find it there and marking goes on', async () => {
    const ten = [0, 20, 60, 90, 120, 145, 180, 210, 240, 260]
    const marked = wide()
    const raised = { ...marked, cycles: 80, marks_needed: 81, complete: false, spread: null, basic: null, stills: [...marked.stills, 11] }
    const { host, fetched } = await mountPanel({
      'GET /api/features': features(true),
      'GET /api/products/tee/studies': [study({ marks: ten, stills: [1, 2, 3, 4, 5, 6, 7, 8, 9, 10] })],
      'PUT /api/studies/1': inTurn(marked, raised, { ...raised, marks: [...raised.marks, 330] }),
      'PUT /api/studies/1/stills/11': { ...marked, stills: [...marked.stills, 11] },
      'PUT /api/studies/1/stills/12': { ...raised, marks: [...raised.marks, 330], stills: [...raised.stills, 12] },
    })
    host.querySelector<HTMLButtonElement>('[data-study="1"] button')!.click()
    await settle()
    const player = () => host.querySelector<HTMLVideoElement>('[data-testid="study-video"]')!
    Object.defineProperty(player(), 'currentTime', { value: 300, configurable: true })
    host.querySelector<HTMLButtonElement>('[data-testid="study-mark"]')!.click()
    await settle()
    // The mark ending cycle 10 keeps its still, numbered 11.
    expect(sent(fetched, 'PUT /api/studies/1/stills/11')).toHaveLength(1)

    host.querySelector<HTMLButtonElement>('[data-testid="study-more"]')!.click()
    await settle()
    const raisedTo = sent(fetched, 'PUT /api/studies/1').at(-1)
    expect(JSON.parse(raisedTo as string).cycles).toBe(80)

    // Cycle 11's start is that mark, with its still; the next mark keeps still 12.
    Object.defineProperty(player(), 'currentTime', { value: 330, configurable: true })
    host.querySelector<HTMLButtonElement>('[data-testid="study-mark"]')!.click()
    await settle()
    expect(sent(fetched, 'PUT /api/studies/1/stills/12')).toHaveLength(1)
    expect(clean(host.querySelector('[data-testid="study-marks"]'))).toBe('Marks: 12 of 81. 80 cycles take 81 marks: one at each cycle start, the last one ending cycle 80.')
  })

  it('says why approval is not offered when a cycle has no still', async () => {
    const { host } = await mountPanel({
      'GET /api/features': features(true),
      'GET /api/products/tee/studies': [complete({ stills: [1, 2, 3, 4, 5, 6, 7, 8, 9] })],
    })
    host.querySelector<HTMLButtonElement>('[data-study="1"] button')!.click()
    await settle()
    expect(host.querySelector('[data-testid="study-approve"]')).toBeNull()
    expect(clean(host.querySelector('[data-testid="study-approve-why"]'))).toBe('Cycles 10 have no still yet, so the study can\'t be approved: undo back to them and mark them again.')
  })

  it('says why approval is not offered when the session may not approve', async () => {
    const { host } = await mountPanel({
      'GET /api/session': sessionAs('reader'),
      'GET /api/features': features(true),
      'GET /api/products/tee/studies': [complete()],
    })
    host.querySelector<HTMLButtonElement>('[data-study="1"] button')!.click()
    await settle()
    expect(host.querySelector('[data-testid="study-approve"]')).toBeNull()
    expect(clean(host.querySelector('[data-testid="study-approve-why"]'))).toBe(i18n.global.t('study.approveOwner'))
  })

  it('names the supervisor as the study\'s owner, and the engineer too once that position is on (SPEC S4)', async () => {
    const off = await mountPanel({ 'GET /api/features': features(true), 'GET /api/products/tee/studies': [] })
    expect(clean(off.host.querySelector('[data-testid="study-owner"]'))).toBe('The study\'s default owner: the supervisor.')
    unmount?.()
    const on = await mountPanel({ 'GET /api/session': { ...SOLO, engineer_role: true }, 'GET /api/features': features(true), 'GET /api/products/tee/studies': [] }, 'es')
    expect(clean(on.host.querySelector('[data-testid="study-owner"]'))).toBe('Responsable por omisión del estudio: el supervisor, o el ingeniero.')
  })

  it('discards an open study after one question, and offers no discard once it is approved', async () => {
    const { host, fetched } = await mountPanel({
      'GET /api/features': features(true),
      'GET /api/products/tee/studies': [study({ marks: [0, 30] }), complete({ id: 2, status: 'approved', video: false, approved_version: 2 })],
      'DELETE /api/studies/1': { discarded: 1 },
    })
    host.querySelector<HTMLButtonElement>('[data-study="2"] button')!.click()
    await settle()
    expect(host.querySelector('[data-testid="study-discard"]')).toBeNull()

    host.querySelector<HTMLButtonElement>('[data-study="1"] button')!.click()
    await settle()
    host.querySelector<HTMLButtonElement>('[data-testid="study-discard"]')!.click()
    await settle()
    expect(sent(fetched, 'DELETE /api/studies/1')).toHaveLength(0)
    expect(clean(host.querySelector('#study-discard-question'))).toBe('Discard study 1? Its video, marks, ratings and stills are deleted, and it can\'t be undone. The version studied stays as it is.')
    host.querySelector<HTMLButtonElement>('[data-testid="study-discard-yes"]')!.click()
    await settle()
    expect(sent(fetched, 'DELETE /api/studies/1')).toHaveLength(1)
    expect(host.querySelector('[data-study="1"]')).toBeNull()
    expect(host.querySelector('[data-testid="current-study"]')).toBeNull()
    expect(clean(host.querySelector('[data-testid="study-discarded"]'))).toBe('Study 1 was discarded: its video, marks, ratings and stills were deleted.')
  })

  it('rates the study and a single cycle apart through the backend, and writes figures with a decimal comma in Spanish', async () => {
    const { host, fetched } = await mountPanel({
      'GET /api/features': features(true),
      'GET /api/products/tee/studies': [complete()],
      'PUT /api/studies/1': complete(),
    }, 'es')
    host.querySelector<HTMLButtonElement>('[data-study="1"] button')!.click()
    await settle()
    expect(clean(host.querySelector('[data-testid="study-required"]'))).toBe('Ciclos necesarios = ((40 × √((10 × 9012) − (300 × 300))) ÷ (300))² = 2,13333')
    expect(clean(host.querySelector('[data-testid="study-basic"]'))).toBe('Minutos básicos = (((330) ÷ (10)) ÷ (60)) = 0,55')
    const buttons = [...host.querySelectorAll<HTMLButtonElement>('fieldset .seg button')]
    expect(buttons.map(clean)).toEqual(['Lento (90)', 'Normal (100)', 'Rápido (110)'])
    buttons[0]!.click()
    await settle()
    const select = host.querySelector<HTMLSelectElement>('[data-cycle="3"] select')!
    expect(select.getAttribute('aria-label')).toBe('Calificación del ciclo 3')
    select.value = 'slow'
    select.dispatchEvent(new Event('change'))
    await settle()
    expect(sent(fetched, 'PUT /api/studies/1')).toEqual([
      JSON.stringify({ cycles: 10, marks: EVEN, rating: 'slow', cycle_ratings: {} }),
      JSON.stringify({ cycles: 10, marks: EVEN, rating: 'fast', cycle_ratings: { 3: 'slow' } }),
    ])
  })
})

describe('the study\'s marks, on the page', () => {
  it('takes one mark more than the cycles, each after the one before it', () => {
    expect(marksNeeded(10)).toBe(11)
    expect(withMark([0, 30], 61, 10)).toEqual([0, 30, 61])
    expect(withMark([0, 30], 30, 10)).toBeNull()
    expect(withMark([0, 30], 12, 10)).toBeNull()
    expect(withMark(EVEN, 400, 10)).toBeNull()
    expect(withMark([], -1, 10)).toBeNull()
    expect(withMark([], 0, 10)).toEqual([0])
  })

  it('names the cycles of the count with no still yet', () => {
    expect(missingStills(10, [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11])).toEqual([])
    expect(missingStills(12, [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 12])).toEqual([11])
    expect(missingStills(10, [])).toHaveLength(10)
  })

  it('says a size limit in gigabytes where it is one, as the backend does', () => {
    expect([sizeText(1024 ** 3), sizeText(2 * 1024 ** 2), sizeText(4096)]).toEqual(['1 GB', '2 MB', '4096 bytes'])
  })

  it('rates a cycle apart and takes it back to the study\'s rating', () => {
    expect(withCycleRating({}, 3, 'slow')).toEqual({ 3: 'slow' })
    expect(withCycleRating({ 3: 'slow', 4: 'fast' }, 3, null)).toEqual({ 4: 'fast' })
  })

  it('reads the ratings as the backend does (SPEC D6)', () => {
    const backendSource = readFileSync(resolve(__dirname, '../../../backend/app/studies.py'), 'utf8')
    expect(backendSource).toContain(`RATINGS = ${JSON.stringify(RATINGS).replace(/,/g, ', ').replace(/:/g, ': ')}`)
  })
})

describe('the type a video is sent as', () => {
  it('is the browser\'s where it gives one, else the one its extension says', () => {
    expect(videoTypeOf(new File(['x'], 'line.mov', { type: 'video/quicktime' }))).toBe('video/quicktime')
    expect(videoTypeOf(new File(['x'], 'LINE.MOV'))).toBe('video/quicktime')
    expect(videoTypeOf(new File(['x'], 'line.mp4'))).toBe('video/mp4')
    expect(videoTypeOf(new File(['x'], 'line.webm'))).toBe('video/webm')
    // With neither, a type the backend refuses by name.
    expect(videoTypeOf(new File(['x'], 'line.avi'))).toBe('application/octet-stream')
    expect(videoTypeOf(new Blob(['x']))).toBe('application/octet-stream')
  })

  it('goes with the upload, from the file picked', async () => {
    const fetched = vi.fn(async () => new Response(JSON.stringify(study()), { status: 200 }))
    vi.stubGlobal('fetch', fetched)
    const { api } = await import('@/lib/api')
    await api.uploadVideo(1, new File(['x'], 'line.MOV'))
    const [[path, init]] = fetched.mock.calls as unknown as [[string, RequestInit]]
    expect([path, init.method, (init.headers as Record<string, string>)['content-type']]).toEqual(['/api/studies/1/video', 'PUT', 'video/quicktime'])
  })
})
