import type { Anatomy, AnatomyPart, Features } from '@/lib/api'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { createApp, h } from 'vue'
import { i18n } from '@/i18n'
import { boxFromDrag, formOf, partsOf, percentOf, PICTURE_QUALITY, PICTURE_SIDE, pictureSize, pickName, shrinkPicture, withPercent } from '@/lib/anatomy'
import { DEFAULT_SETTINGS } from '@/lib/api'
import AiSettings from '@/screens/AiSettings.vue'
import AnatomyPanel from '@/screens/AnatomyPanel.vue'
import { SOLO } from './sessionFixture'

// The Anatomy reveal screen and the install's AI setting, mounted with Vue, in jsdom (SPEC S6, D8). Only fetch is
// replaced. The backend's own answers, each pick's basic minutes and the part's, the save, the AI draft's conditions
// and its strict reading, are checked in backend/tests/test_anatomy.py and test_anatomy_ai.py, and through the browser
// in tests/e2e/anatomy.spec.ts; the page works none of them out, so the figures here are the backend's, written as it
// gives them.

const BOX = { x: 0.1, y: 0.2, w: 0.3, h: 0.25 }
const hem: AnatomyPart = {
  n: 1,
  name: 'Hem',
  phase: 'finishing',
  picture: 1,
  box: BOX,
  picks: ['starter:r04'],
  ai: false,
  figures: { errors: [], basic_min: '0.20957', picks: [{ id: 'starter:r04', from: 'starter', key: 'r04', en: 'Trim threads', es: 'Cortar hilos', smv: '0.241', allowance_factor: '1.15', basic_min: '0.20957' }] },
}

function anatomy(over: Partial<Anatomy> = {}): Anatomy {
  return {
    id: 1, product_key: 'tee', version: 1, product_name: null, created_at: '2027-01-05T10:00:00Z', parts: [], ai_draft: null,
    ai_drafted_at: null, status: 'open', saved_version: null, saved_at: null, pictures: [], corrections: [], missing: [], complete: false,
    settings: { pace_level: 'MTM100', speed_term: 'banded_rpm', personal_fatigue_percent: 15, machine_delay_percent: 5 },
    phases: [{ key: 'finishing', en: 'Finishing', es: 'Acabado' }],
    options: [
      { id: 'starter:r04', from: 'starter', key: 'r04', en: 'Trim threads', es: 'Cortar hilos', kind: 'manual', smv: 0.241 },
      { id: 'MTM-SD:XY1', from: 'library', system: 'MTM-SD', key: 'XY1', en: 'Test reach XY1', es: 'Test reach XY1', library: { name: 'Test', version: '1' } },
    ],
    ...over,
  }
}

const settle = () => new Promise(resolve => setTimeout(resolve, 30))
const clean = (element: Element | null) => element?.textContent?.replace(/\s+/g, ' ').trim()

function backend(answers: Record<string, unknown>) {
  return vi.fn(async (path: string, init?: RequestInit) => {
    const key = `${init?.method ?? 'GET'} ${path}`
    if (!(key in answers))
      return new Response(JSON.stringify({ detail: `no answer for ${key}` }), { status: 404 })
    return new Response(JSON.stringify(answers[key]), { status: 200 })
  })
}
const sent = (fetched: ReturnType<typeof backend>, key: string) => fetched.mock.calls
  .filter(([path, init]) => `${init?.method ?? 'GET'} ${path}` === key)
  .map(([, init]) => init?.body)

function features(over: Partial<Features> = {}, ai: Partial<Features['ai_draft']> = {}): Features {
  return {
    video_upload: true, max_video_bytes: 1024 ** 3, video_types: [], picture_upload: true, max_picture_bytes: 10 * 1024 ** 2,
    picture_types: ['image/png', 'image/jpeg'], ai_draft: { demo: false, on: false, cli_found: false, notice_confirmed_at: null, ...ai }, ...over,
  }
}

function type(element: HTMLInputElement | HTMLSelectElement, value: string) {
  element.value = value
  element.dispatchEvent(new Event(element instanceof HTMLSelectElement ? 'change' : 'input'))
}

let unmount: (() => void) | undefined
afterEach(() => {
  unmount?.()
  vi.unstubAllGlobals()
  i18n.global.locale.value = 'en'
})

async function mountWith(component: typeof AnatomyPanel | typeof AiSettings, answers: Record<string, unknown>, props: Record<string, unknown> = {}) {
  const fetched = backend({ 'GET /api/session': SOLO, ...answers })
  vi.stubGlobal('fetch', fetched)
  const saved: [string, number][] = []
  const host = document.createElement('div')
  document.body.append(host)
  const app = createApp({ render: () => h(component, { ...props, onSaved: (key: string, n: number) => saved.push([key, n]) }) }).use(i18n)
  app.mount(host)
  unmount = () => app.unmount()
  await settle()
  return { host, fetched, saved }
}
const mountPanel = (answers: Record<string, unknown>, props: Record<string, unknown> = { productKey: 'tee', version: 1, next: 2 }) =>
  mountWith(AnatomyPanel, answers, props)

describe('the anatomy helpers', () => {
  it('turn a drag into a box inside the picture, in either direction, and a click into none', () => {
    expect(boxFromDrag({ x: 20, y: 40 }, { x: 80, y: 90 }, 200, 200)).toEqual({ x: 0.1, y: 0.2, w: 0.3, h: 0.25 })
    expect(boxFromDrag({ x: 80, y: 90 }, { x: 20, y: 40 }, 200, 200)).toEqual({ x: 0.1, y: 0.2, w: 0.3, h: 0.25 })
    expect(boxFromDrag({ x: -50, y: 150 }, { x: 260, y: 250 }, 200, 200)).toEqual({ x: 0, y: 0.75, w: 1, h: 0.25 })
    expect(boxFromDrag({ x: 20, y: 40 }, { x: 21, y: 90 }, 200, 200)).toBeNull()
    expect(boxFromDrag({ x: 20, y: 40 }, { x: 80, y: 90 }, 0, 0)).toBeNull()
  })

  it('show a box by its percentages and take a typed one, never a blank', () => {
    expect(percentOf(BOX)).toEqual({ left: '10%', top: '20%', width: '30%', height: '25%' })
    expect(withPercent(BOX, 'w', '40,5')).toEqual({ ...BOX, w: 0.405 })
    expect(withPercent(BOX, 'w', ' ')).toBeNull()
    expect(withPercent(BOX, 'w', 'wide')).toBeNull()
  })

  it('draw a picture down to 1600 px on its longest side, never up', () => {
    expect(PICTURE_SIDE).toBe(1600)
    expect(pictureSize(4000, 3000)).toEqual({ width: 1600, height: 1200 })
    expect(pictureSize(1200, 4800)).toEqual({ width: 400, height: 1600 })
    expect(pictureSize(320, 240)).toEqual({ width: 320, height: 240 })
  })

  it('upload a small picture as it is, shrink a large one to a JPEG, and leave a file it cannot read to the backend', async () => {
    const small = new File([new Uint8Array(10)], 'small.png', { type: 'image/png' })
    const decoded = (width: number, height: number) => async () => ({ width, height, draw: vi.fn(), close: vi.fn() })
    expect(await shrinkPicture(small, 1024, decoded(320, 240))).toBe(small)
    expect(await shrinkPicture(small, 1024, async () => null)).toBe(small)
    expect(await shrinkPicture(small, 1024, async () => { throw new Error('not a picture') })).toBe(small)

    const drawn: { width: number, height: number, type: string, quality: number }[] = []
    const canvas = document.createElement('canvas')
    vi.spyOn(document, 'createElement').mockImplementation(() => canvas)
    vi.spyOn(canvas, 'getContext').mockReturnValue({ createImageData: () => ({ data: new Uint8ClampedArray(4) }), putImageData: vi.fn() } as unknown as CanvasRenderingContext2D)
    vi.spyOn(canvas, 'toBlob').mockImplementation((done, type, quality) => {
      drawn.push({ width: canvas.width, height: canvas.height, type: type!, quality: quality as number })
      done(new Blob(['jpeg'], { type: 'image/jpeg' }))
    })
    const large = decoded(4000, 3000)
    const shrunk = await shrinkPicture(small, 1024, large)
    expect(shrunk.type).toBe('image/jpeg')
    expect(drawn).toEqual([{ width: 1600, height: 1200, type: 'image/jpeg', quality: PICTURE_QUALITY }])
    // Within the side but over the limit, it is drawn again as a JPEG too.
    expect((await shrinkPicture(small, 5, decoded(800, 600))).type).toBe('image/jpeg')
    vi.restoreAllMocks()
  })

  it('send a blank phase as none and name a pick in the language on screen', () => {
    expect(partsOf([{ ...formOf(hem), phase: '' }])).toEqual([{ name: 'Hem', phase: null, picture: 1, box: BOX, picks: ['starter:r04'], ai: false }])
    const [starter, code] = anatomy().options
    expect(pickName(starter, 'starter:r04', 'es')).toBe('Cortar hilos')
    expect(pickName(code, 'MTM-SD:XY1', 'en')).toBe('MTM-SD XY1 · Test reach XY1')
    expect(pickName(undefined, 'starter:gone', 'en')).toBe('starter:gone')
  })
})

describe('the Anatomy reveal screen', () => {
  it('maps parts by hand in the public demo, where only the AI draft is off', async () => {
    const open = anatomy({ pictures: [{ n: 1, media: 'image/png' }] })
    const { host } = await mountPanel({ 'GET /api/features': features({ video_upload: false }, { demo: true, on: true, cli_found: true }), 'GET /api/products/tee/anatomies': [open] })
    expect(host.querySelector('[data-testid="anatomy-start"]')).not.toBeNull()
    host.querySelector<HTMLButtonElement>('[data-testid="anatomy-list"] tbody button')!.click()
    await settle()
    expect(host.querySelector('[data-testid="anatomy-file"]')).not.toBeNull()
    expect(host.querySelector('[data-testid="anatomy-draw"]')).not.toBeNull()
    expect(host.querySelector('[data-testid="anatomy-ai"]')).toBeNull()
  })

  it('starts a new product\'s map with its name and the default settings', async () => {
    const { host, fetched } = await mountPanel({
      'GET /api/features': features(),
      'GET /api/anatomies': [],
      'POST /api/products/new-tee/anatomies': anatomy({ product_key: 'new-tee', version: null, product_name: 'New tee' }),
    }, {})
    type(host.querySelector<HTMLInputElement>('[data-testid="anatomy-name"]')!, 'New tee')
    await settle()
    host.querySelector<HTMLButtonElement>('[data-testid="anatomy-start"]')!.click()
    await settle()
    expect(sent(fetched, 'POST /api/products/new-tee/anatomies')).toEqual([JSON.stringify({ product_name: 'New tee', settings: DEFAULT_SETTINGS })])
    expect(clean(host.querySelector('#current-anatomy'))).toBe('Parts map 1, new product New tee')
  })

  it('uploads a picture, marks a part on it, picks its steps, saves the parts and the version', async () => {
    const withPicture = anatomy({ pictures: [{ n: 1, media: 'image/png' }] })
    const kept = anatomy({ pictures: [{ n: 1, media: 'image/png' }], parts: [{ ...hem, box: { x: 0, y: 0, w: 1, h: 1 } }], complete: true })
    const savedMap = { ...kept, status: 'saved', saved_version: 2, parts: [{ ...kept.parts[0]!, op_ids: ['A1-1-1'] }] }
    const { host, fetched, saved } = await mountPanel({
      'GET /api/features': features(),
      'GET /api/products/tee/anatomies': [],
      'POST /api/products/tee/anatomies': anatomy(),
      'POST /api/anatomies/1/pictures': withPicture,
      'PUT /api/anatomies/1/parts': kept,
      'POST /api/anatomies/1/save': { version: { sequence: { key: 'tee', version: 2 } }, anatomy: savedMap },
    })
    host.querySelector<HTMLButtonElement>('[data-testid="anatomy-start"]')!.click()
    await settle()
    const input = host.querySelector<HTMLInputElement>('[data-testid="anatomy-file"]')!
    expect(input.getAttribute('accept')).toBe('image/png,image/jpeg')
    const file = new File([new Uint8Array([0x89, 0x50, 0x4E, 0x47])], 'front.png', { type: 'image/png' })
    Object.defineProperty(input, 'files', { value: [file] })
    input.dispatchEvent(new Event('change'))
    await settle()
    host.querySelector<HTMLButtonElement>('[data-testid="anatomy-upload"]')!.click()
    await settle()
    const [call] = fetched.mock.calls.filter(([path]) => path === '/api/anatomies/1/pictures')
    expect((call![1]!.headers as Record<string, string>)['content-type']).toBe('image/png')
    expect(host.querySelector('[data-testid="anatomy-frame"] img')?.getAttribute('src')).toBe('/api/anatomies/1/pictures/1')

    host.querySelector<HTMLButtonElement>('[data-testid="anatomy-whole"]')!.click()
    await settle()
    const part = host.querySelector('[data-part="1"]')!
    expect(document.activeElement?.id).toBe('part-name-1')
    expect(host.querySelector<HTMLElement>('[data-testid="anatomy-box-1"]')!.style.width).toBe('100%')
    type(part.querySelector<HTMLInputElement>('input[aria-label="Part name, part 1"]')!, 'Hem')
    type(part.querySelector<HTMLSelectElement>('select[aria-label="Phase, part 1"]')!, 'finishing')
    type(part.querySelector<HTMLSelectElement>('select[aria-label="Library step, part 1"]')!, 'starter:r04')
    await settle()
    ;[...part.querySelectorAll('button')].find(button => clean(button) === 'Add the step to part 1')!.click()
    await settle()
    expect(clean(part.querySelector('li span'))).toBe('Trim threads')
    expect(clean(host.querySelector('[data-testid="anatomy-unsaved"]'))).toBe(i18n.global.t('anatomy.unsaved'))
    host.querySelector<HTMLButtonElement>('[data-testid="anatomy-save-parts"]')!.click()
    await settle()
    expect(JSON.parse(sent(fetched, 'PUT /api/anatomies/1/parts')[0] as string)).toEqual({
      parts: [{ name: 'Hem', phase: 'finishing', picture: 1, box: { x: 0, y: 0, w: 1, h: 1 }, picks: ['starter:r04'], ai: false }],
    })
    // The backend's figures, every group bracketed.
    expect(clean(host.querySelector('[data-testid="part-figures-1"] p'))).toBe('Trim threads = ((0.241) ÷ (1.15)) = 0.20957')
    expect(clean(host.querySelector('[data-testid="part-basic-1"]'))).toBe('Part 1\'s basic minutes = ((0.20957)) = 0.20957')
    const save = host.querySelector<HTMLButtonElement>('[data-testid="anatomy-save"]')!
    expect(clean(save)).toBe('Save version 2 with these parts')
    save.click()
    await settle()
    expect(sent(fetched, 'POST /api/anatomies/1/save')).toEqual([JSON.stringify({ lang: 'en' })])
    expect(saved).toEqual([['tee', 2]])
    expect(clean(host.querySelector('[data-testid="anatomy-saved"]'))).toBe('Version 2 saved: draft steps tagged estimated, 1; parts, 1.')
  })

  it('asks for the parts to be saved before the version, and names what the save still needs', async () => {
    const kept = anatomy({ pictures: [{ n: 1, media: 'image/png' }], parts: [{ ...hem, phase: null, picks: [], figures: { errors: [], basic_min: '0', picks: [] } }], missing: ['part 1: pick its phase', 'part 1: pick at least one library step'] })
    const { host } = await mountPanel({ 'GET /api/features': features(), 'GET /api/products/tee/anatomies': [kept] })
    host.querySelector<HTMLButtonElement>('[data-testid="anatomy-list"] tbody button')!.click()
    await settle()
    expect(host.querySelector('[data-testid="anatomy-save"]')).toBeNull()
    expect(clean(host.querySelector('[data-testid="anatomy-save-why"]'))).toBe('part 1: pick its phase part 1: pick at least one library step')
    type(host.querySelector<HTMLInputElement>('input[aria-label="Part name, part 1"]')!, 'Hem 2')
    await settle()
    expect(clean(host.querySelector('[data-testid="anatomy-save-why"]'))).toBe(i18n.global.t('anatomy.saveParts'))
  })

  it('shows no AI draft while it is off, and says when the claude executable is missing', async () => {
    const open = anatomy({ pictures: [{ n: 1, media: 'image/png' }] })
    let mounted = await mountPanel({ 'GET /api/features': features(), 'GET /api/products/tee/anatomies': [open] })
    mounted.host.querySelector<HTMLButtonElement>('[data-testid="anatomy-list"] tbody button')!.click()
    await settle()
    expect(mounted.host.querySelector('[data-testid="anatomy-ai"]')).toBeNull()
    expect(mounted.host.querySelector('[data-testid="anatomy-ai-missing"]')).toBeNull()
    unmount!()
    mounted = await mountPanel({ 'GET /api/features': features({}, { on: true }), 'GET /api/products/tee/anatomies': [open] })
    mounted.host.querySelector<HTMLButtonElement>('[data-testid="anatomy-list"] tbody button')!.click()
    await settle()
    expect(mounted.host.querySelector('[data-testid="anatomy-ai"]')).toBeNull()
    expect(clean(mounted.host.querySelector('[data-testid="anatomy-ai-missing"]'))).toBe(i18n.global.t('anatomy.aiMissing'))
  })

  it('shows the notice, records its confirmation, then drafts parts for review that it does not keep', async () => {
    const open = anatomy({ pictures: [{ n: 1, media: 'image/png' }] })
    const draftPart = { name: 'Sleeve', phase: null, picture: 1, box: BOX, picks: ['starter:r04'], ai: true }
    const { host, fetched } = await mountPanel({
      'GET /api/features': features({}, { on: true, cli_found: true }),
      'GET /api/products/tee/anatomies': [open],
      'POST /api/settings/ai-notice': { ai_draft: true, ai_notice_confirmed_at: '2027-01-05T10:00:00Z' },
      'POST /api/anatomies/1/ai-draft': { draft: [draftPart], anatomy: { ...open, ai_draft: [draftPart] } },
      'PUT /api/anatomies/1/parts': { ...open, ai_draft: [draftPart] },
    })
    host.querySelector<HTMLButtonElement>('[data-testid="anatomy-list"] tbody button')!.click()
    await settle()
    // The AI draft comes first (SPEC D8): its block stands before the manual marking hint.
    const aiBlock = host.querySelector('[data-testid="anatomy-ai"]')!
    const hint = [...host.querySelectorAll('p.note')].find(note => clean(note) === i18n.global.t('anatomy.drawHint'))!
    expect(aiBlock.compareDocumentPosition(hint) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect(clean(host.querySelector('[data-testid="anatomy-ai-notice"]'))).toBe(i18n.global.t('anatomy.aiNotice'))
    expect(host.querySelector('[data-testid="anatomy-ai-draft"]')).toBeNull()
    const confirm = host.querySelector<HTMLButtonElement>('[data-testid="anatomy-ai-confirm"]')!
    expect(confirm.disabled).toBe(true)
    const read = host.querySelector<HTMLInputElement>('[data-testid="anatomy-ai-read"]')!
    read.checked = true
    read.dispatchEvent(new Event('change'))
    await settle()
    confirm.click()
    await settle()
    expect(sent(fetched, 'POST /api/settings/ai-notice')).toEqual([JSON.stringify({ confirmed: true })])
    expect(sent(fetched, 'POST /api/anatomies/1/ai-draft')).toEqual([])
    host.querySelector<HTMLButtonElement>('[data-testid="anatomy-ai-draft"]')!.click()
    await settle()
    expect(sent(fetched, 'POST /api/anatomies/1/ai-draft')).toHaveLength(1)
    // The drafted part is in the editor, marked as from the AI draft, and nothing is kept until the parts are saved.
    expect(clean(host.querySelector('#part-1'))).toBe('Part 1, on picture 1 · from the AI draft')
    expect(sent(fetched, 'PUT /api/anatomies/1/parts')).toEqual([])
    expect(clean(host.querySelector('[data-testid="anatomy-ai-drafted"]'))).toBe(i18n.global.t('anatomy.aiDrafted'))
    host.querySelector<HTMLButtonElement>('[data-testid="anatomy-save-parts"]')!.click()
    await settle()
    expect(JSON.parse(sent(fetched, 'PUT /api/anatomies/1/parts')[0] as string).parts[0].ai).toBe(true)
  })

  it('lists the corrections later teardowns made to a saved map', async () => {
    const savedMap = anatomy({ status: 'saved', saved_version: 2, pictures: [{ n: 1, media: 'image/png' }], parts: [{ ...hem, op_ids: ['A1-1-1'] }], corrections: [{ part: 1, teardown_id: 7, version: 3, replaced: ['A1-1-1'], added: ['T7-1'], corrected_at: '2027-01-06T10:00:00Z' }] })
    const { host } = await mountPanel({ 'GET /api/features': features(), 'GET /api/products/tee/anatomies': [savedMap] })
    host.querySelector<HTMLButtonElement>('[data-testid="anatomy-list"] tbody button')!.click()
    await settle()
    expect(clean(host.querySelector('[data-testid="anatomy-corrections"] li'))).toBe('Part 1 corrected by teardown 7 in version 3')
    expect(host.querySelector('[data-testid="anatomy-draw"]')).toBeNull()
    expect(host.querySelector('[data-testid="anatomy-save-parts"]')).toBeNull()
  })
})

describe('the install\'s AI setting', () => {
  it('switches the AI draft on for the owner, saying what it sends first', async () => {
    const { host, fetched } = await mountWith(AiSettings, {
      'GET /api/features': features(),
      'PUT /api/settings/ai-draft': { ai_draft: true, ai_notice_confirmed_at: null },
    })
    expect(clean(host.querySelector('[data-testid="ai-settings"] p'))).toBe(i18n.global.t('settings.aiWhat'))
    expect(clean(host.querySelector('[data-testid="ai-settings-state"]'))).toBe(i18n.global.t('settings.aiOff'))
    host.querySelector<HTMLButtonElement>('[data-testid="ai-settings-switch"]')!.click()
    await settle()
    expect(sent(fetched, 'PUT /api/settings/ai-draft')).toEqual([JSON.stringify({ on: true })])
    expect(clean(host.querySelector('[data-testid="ai-settings-state"]'))).toBe(i18n.global.t('settings.aiOnMissing'))
  })

  it('offers no switch in the public demo', async () => {
    const { host } = await mountWith(AiSettings, { 'GET /api/features': features({}, { demo: true }) })
    expect(clean(host.querySelector('[data-testid="ai-settings-demo"]'))).toBe(i18n.global.t('settings.demo'))
    expect(host.querySelector('[data-testid="ai-settings-switch"]')).toBeNull()
  })
})
