import { afterEach, describe, expect, it, vi } from 'vitest'
import { createApp, h } from 'vue'
import App from '@/App.vue'
import { i18n } from '@/i18n'
import { withLists } from './listsFixture'
import { SOLO } from './sessionFixture'

// The app's screens, mounted whole in jsdom: the front door first (SPEC S1), the engineer screens one tap away, and
// "#products" in the address keeping that screen on a reload. Only fetch is replaced: no product is saved or released.
const settle = () => new Promise(resolve => setTimeout(resolve, 30))

let unmount: (() => void) | undefined
afterEach(() => {
  unmount?.()
  vi.unstubAllGlobals()
  window.location.hash = ''
})

async function mountApp() {
  vi.stubGlobal('fetch', vi.fn(withLists(async (path: string) => new Response(
    path === '/api/session' ? JSON.stringify(SOLO) : path === '/api/health' ? '{"status":"ok"}' : '[]',
    { status: 200 },
  ))))
  const host = document.createElement('div')
  document.body.append(host)
  const app = createApp({ render: () => h(App) }).use(i18n)
  app.mount(host)
  unmount = () => app.unmount()
  await settle()
  return host
}

describe('the app\'s screens', () => {
  it('open on the front door, and the engineer screens are one tap away and back', async () => {
    const host = await mountApp()
    expect(host.querySelector('[data-testid="front-door"]')).not.toBeNull()
    expect(host.querySelector('[data-testid="product-table"], [data-testid="no-products"]')).toBeNull()

    host.querySelector<HTMLButtonElement>('[data-testid="to-products"]')!.click()
    await settle()
    expect(window.location.hash).toBe('#products')
    expect(host.querySelector('[data-testid="front-door"]')).toBeNull()
    expect(host.querySelector('[data-testid="no-products"]')).not.toBeNull()

    host.querySelector<HTMLButtonElement>('[data-testid="to-front-door"]')!.click()
    await settle()
    expect(window.location.hash).toBe('')
    expect(host.querySelector('[data-testid="front-door"]')).not.toBeNull()
  })

  it('open on the engineer screens when the address says #products', async () => {
    window.location.hash = '#products'
    const host = await mountApp()
    expect(host.querySelector('[data-testid="front-door"]')).toBeNull()
    expect(host.querySelector('[data-testid="no-products"]')).not.toBeNull()
  })
})
