import type { Session } from '@/lib/api'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { createApp, h } from 'vue'
import App from '@/App.vue'
import { i18n } from '@/i18n'
import { resetDemoCopy } from '@/lib/demo'
import { setSession } from '@/lib/session'
import { withLists } from './listsFixture'
import { SOLO } from './sessionFixture'

// The public demo's line (SPEC D1; DemoNotice.vue), mounted in the real app with Vue in jsdom. Only fetch is replaced,
// by a stand-in that answers by method and path; the backend's own copies and their header are in
// backend/tests/test_demo.py.

const settle = () => new Promise(resolve => setTimeout(resolve, 30))
const clean = (element: Element | null) => element?.textContent?.replace(/\s+/g, ' ').trim()
const features = { video_upload: false, max_video_bytes: 1024 ** 3, video_types: ['video/mp4'], picture_upload: true, max_picture_bytes: 1024, picture_types: ['image/png'], ai_draft: { demo: true, on: false, cli_found: false, notice_confirmed_at: null } }
const DEMO: Session = { ...SOLO, demo: true }

function backend(session: Session, copy: (path: string) => string | null = () => null) {
  return vi.fn(withLists(async (path: string, init?: RequestInit) => {
    const key = `${init?.method ?? 'GET'} ${path}`
    const answers: Record<string, unknown> = { 'GET /api/health': { status: 'ok' }, 'GET /api/session': session, 'GET /api/features': features, 'GET /api/released': [], 'GET /api/products': [] }
    const headers: Record<string, string> = {}
    const made = copy(key)
    if (made !== null)
      headers['x-demo-copy'] = made
    // The backend's refusals that name the visitor's copy (backend/app/demo.py): no room for one, or one at its limit.
    if (made === 'full')
      return new Response(JSON.stringify({ detail: 'The public demo is full right now; try again in a few minutes.' }), { status: 503, headers })
    if (made === 'copy-full')
      return new Response(JSON.stringify({ detail: 'your copy of the public demo is full: a copy holds at most 50 MB. Run the app on your own machine for more' }), { status: 507, headers })
    if (!(key in answers))
      return new Response(JSON.stringify({ detail: `no answer for ${key}` }), { status: 404, headers })
    return new Response(JSON.stringify(answers[key]), { status: 200, headers })
  }))
}

let unmount: (() => void) | undefined
afterEach(() => {
  unmount?.()
  unmount = undefined
  vi.unstubAllGlobals()
  setSession(null)
  resetDemoCopy()
  i18n.global.locale.value = 'en'
  window.location.hash = ''
})

async function mountApp(fetched: ReturnType<typeof backend>) {
  vi.stubGlobal('fetch', fetched)
  const host = document.createElement('div')
  document.body.append(host)
  const app = createApp({ render: () => h(App) }).use(i18n)
  app.mount(host)
  unmount = () => app.unmount()
  await settle()
  return host
}

describe('the public demo\'s line', () => {
  it('says on the front door that nothing is kept, and where what a visitor loads goes, in English and in Spanish', async () => {
    const host = await mountApp(backend(DEMO))
    expect(host.querySelector('[data-testid="front-door"]')).not.toBeNull()
    expect(clean(host.querySelector('[data-testid="demo-line"]'))).toBe('Public demo: nothing is kept. Run and export as many times as you like.')
    expect(clean(host.querySelector('[data-testid="demo-sent"]'))).toBe('What you load or type goes to this demo\'s server; other visitors don\'t see it.')
    expect(host.querySelector('[data-testid="demo-restarted"]')).toBeNull()
    i18n.global.locale.value = 'es'
    await settle()
    expect(clean(host.querySelector('[data-testid="demo-line"]'))).toBe('Demostración pública: no se guarda nada. Calcule y exporte cuantas veces quiera.')
    expect(clean(host.querySelector('[data-testid="demo-sent"]'))).toBe('Lo que cargue o escriba se envía al servidor de esta demostración; otros visitantes no lo ven.')
  })

  it('stays on every screen: the products screen and the guide', async () => {
    const host = await mountApp(backend(DEMO))
    host.querySelector<HTMLButtonElement>('[data-testid="guide-button"]')!.click()
    await settle()
    expect(host.querySelector('[data-testid="demo-line"]')).not.toBeNull()
    expect(host.querySelector('[data-testid="demo-sent"]')).not.toBeNull()
    host.querySelector<HTMLButtonElement>('[data-testid="guide-button"]')!.click()
    window.location.hash = '#products'
    window.dispatchEvent(new HashChangeEvent('hashchange'))
    await settle()
    expect(host.querySelector('[data-testid="to-front-door"]')).not.toBeNull()
    expect(host.querySelector('[data-testid="demo-line"]')).not.toBeNull()
    expect(host.querySelector('[data-testid="demo-sent"]')).not.toBeNull()
  })

  it('says plainly when the visitor\'s copy was discarded and a fresh one started', async () => {
    const host = await mountApp(backend(DEMO, key => key === 'GET /api/released' ? 'restarted' : null))
    expect(clean(host.querySelector('[data-testid="demo-restarted"]'))).toBe('Your earlier copy of the demo was discarded, so this is a fresh one with the two sample sequences. A copy you changed is discarded after 30 minutes without use, and when the demo restarts. Reload the page to see it.')
    expect(host.querySelector('[data-testid="demo-restarted"]')?.getAttribute('role')).toBe('status')
    i18n.global.locale.value = 'es'
    await settle()
    expect(clean(host.querySelector('[data-testid="demo-restarted"]'))).toBe('Su copia anterior de la demostración se descartó, así que esta es una nueva con las dos secuencias de muestra. Una copia que usted cambió se descarta tras 30 minutos sin uso, y cuando la demostración se reinicia. Recargue la página para verla.')
  })

  it('says, in English and in Spanish, when the demo has no room for a new copy, though the session was refused too', async () => {
    const host = await mountApp(backend(DEMO, key => key === 'GET /api/health' ? null : 'full'))
    expect(host.querySelector('[data-testid="demo-line"]')).toBeNull()
    expect(clean(host.querySelector('[data-testid="demo-full"]'))).toBe('The public demo is full right now; try again in a few minutes.')
    expect(host.querySelector('[data-testid="demo-full"]')?.getAttribute('role')).toBe('status')
    i18n.global.locale.value = 'es'
    await settle()
    expect(clean(host.querySelector('[data-testid="demo-full"]'))).toBe('La demostración pública está llena en este momento; inténtelo de nuevo en unos minutos.')
  })

  it('names the limit, in English and in Spanish, when the visitor\'s copy is full', async () => {
    const host = await mountApp(backend(DEMO, key => key === 'GET /api/released' ? 'copy-full' : null))
    expect(host.querySelector('[data-testid="demo-line"]')).not.toBeNull()
    expect(host.querySelector('[data-testid="demo-full"]')).toBeNull()
    expect(clean(host.querySelector('[data-testid="demo-copy-full"]'))).toBe('Your copy of the demo is full: a copy holds at most 50 MB, and takes no more changes. Run the app on your own machine for more.')
    i18n.global.locale.value = 'es'
    await settle()
    expect(clean(host.querySelector('[data-testid="demo-copy-full"]'))).toBe('Su copia de la demostración está llena: una copia guarda como máximo 50 MB y no acepta más cambios. Corra la aplicación en su propia máquina para más.')
  })

  it('does not count a first visit\'s fresh copy as a discarded one', async () => {
    const host = await mountApp(backend(DEMO, key => key === 'GET /api/session' ? 'new' : null))
    expect(host.querySelector('[data-testid="demo-line"]')).not.toBeNull()
    expect(host.querySelector('[data-testid="demo-restarted"]')).toBeNull()
  })

  it('does not show outside the demo', async () => {
    const host = await mountApp(backend(SOLO))
    expect(host.querySelector('[data-testid="front-door"]')).not.toBeNull()
    expect(host.querySelector('[data-testid="demo-notice"]')).toBeNull()
  })
})
