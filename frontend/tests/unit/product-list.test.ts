import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createApp, h, nextTick } from 'vue'
import { i18n } from '@/i18n'
import ProductList from '@/screens/ProductList.vue'
import { withLists } from './listsFixture'
import { setSession } from '@/lib/session'
import { SOLO } from './sessionFixture'

// The new product form, mounted with Vue in jsdom. Only fetch is replaced: the product list loads empty.
const settle = () => new Promise(resolve => setTimeout(resolve, 20))

let unmount: (() => void) | undefined
// The one user of solo mode, Admin, as the app reads it before any screen shows (App.vue).
beforeEach(() => setSession(SOLO))
afterEach(() => {
  unmount?.()
  vi.unstubAllGlobals()
  i18n.global.locale.value = 'en'
})

async function mountList(fetched = vi.fn(withLists(async () => new Response('[]', { status: 200 })))) {
  vi.stubGlobal('fetch', fetched)
  const host = document.createElement('div')
  document.body.append(host)
  const app = createApp({ render: () => h(ProductList) }).use(i18n)
  app.mount(host)
  unmount = () => app.unmount()
  await settle()
  return host
}

function field(host: HTMLElement, label: string) {
  const found = [...host.querySelectorAll('label')].find(l => l.textContent?.trim() === label)
  return host.querySelector<HTMLInputElement>(`#${found!.getAttribute('for')}`)!
}

async function fill(input: HTMLInputElement | HTMLSelectElement, value: string) {
  input.value = value
  input.dispatchEvent(new Event(input instanceof HTMLSelectElement ? 'change' : 'input'))
  await nextTick()
}

describe('the new product form\'s minutes', () => {
  it('refuses a comma before exactly three digits in words naming the first step, and the save waits', async () => {
    const host = await mountList()
    await fill(field(host, 'Product name'), 'Tee')
    await fill(host.querySelector('select')!, 'assembly')
    await fill(field(host, 'First step'), 'Join shoulders')
    ;[...host.querySelectorAll('button')].find(b => b.textContent?.trim() === 'Machine')!.click()
    await nextTick()
    const save = [...host.querySelectorAll('button')].find(b => b.textContent?.trim() === 'Save version 1')!
    const minutes = field(host, 'Basic minutes')

    await fill(minutes, '1,000')
    expect(save.disabled).toBe(true)
    expect(host.querySelector('[data-testid="basic-ambiguous"]')!.textContent)
      .toBe('First step: "1,000" could be thousands or a decimal. Type it with a point for a decimal, or with no comma for thousands.')

    await fill(minutes, '1,5')
    expect(save.disabled).toBe(false)
    expect(host.querySelector('[data-testid="basic-ambiguous"]')).toBeNull()
  })

  it('says so in Spanish', async () => {
    i18n.global.locale.value = 'es'
    const host = await mountList()
    await fill(field(host, 'Minutos básicos'), '8,749')
    expect(host.querySelector('[data-testid="basic-ambiguous"]')!.textContent)
      .toBe('Primer paso: "8,749" puede ser miles o un decimal. Escríbalo con punto si es decimal, o sin coma si son miles.')
  })
})

describe('the new product form\'s first phase', () => {
  it('offers the phase lists\' newest versions by domain, in the language on screen, and saves the name shown', async () => {
    i18n.global.locale.value = 'es'
    const saved: RequestInit[] = []
    const fetched = vi.fn(withLists(async (path, init) => {
      if (init?.method === 'POST')
        saved.push(init)
      return new Response(path === '/api/products' ? '[]' : JSON.stringify({ sequence: { version: 1 } }), { status: init?.method === 'POST' ? 201 : 200 })
    }))
    const host = await mountList(fetched)
    const phase = field(host, 'Primera fase') as unknown as HTMLSelectElement
    expect([...phase.querySelectorAll('optgroup')].map(group => [group.label, [...group.querySelectorAll('option')].map(option => option.textContent)]))
      .toEqual([['Fases de costura', ['Ensamble', 'Pegado', 'Dobladillo']], ['Fases de arnés o ensamble', ['Kiteo']]])
    await fill(field(host, 'Nombre del producto'), 'Playera')
    await fill(phase, 'attachment')
    await fill(field(host, 'Primer paso'), 'Pegar cuello')
    await fill(field(host, 'Minutos básicos'), '0,3')
    ;[...host.querySelectorAll('button')].find(b => b.textContent?.trim() === 'Manual')!.click()
    await nextTick()
    host.querySelector('form')!.dispatchEvent(new Event('submit'))
    await settle()
    expect(JSON.parse(String(saved[0]!.body)).content.phases).toEqual([{ key: 'attachment', name: 'Pegado' }])
  })
})
