import type { StarterVersion } from '@/lib/api'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createApp, h, nextTick } from 'vue'
import { i18n } from '@/i18n'
import ListsPanel from '@/screens/ListsPanel.vue'
import { LISTS, withLists } from './listsFixture'
import { setSession } from '@/lib/session'
import { SOLO } from './sessionFixture'

// The lists panel mounted with Vue, in jsdom: only fetch is replaced, answered from tests/unit/listsFixture.ts (made
// up). The backend's own checks of a list's next version are in backend/tests/test_lists.py.

const settle = () => new Promise(resolve => setTimeout(resolve, 30))

type Backend = (path: string, init?: RequestInit) => Promise<Response>

let unmount: (() => void) | undefined
// The one user of solo mode, Admin, as the app reads it before any screen shows (App.vue).
beforeEach(() => setSession(SOLO))
afterEach(() => {
  unmount?.()
  unmount = undefined
  vi.unstubAllGlobals()
  i18n.global.locale.value = 'en'
})

async function mountPanel(rest: Backend = async () => new Response('{}', { status: 404 })) {
  const fetched = vi.fn(withLists(rest))
  vi.stubGlobal('fetch', fetched)
  const host = document.createElement('div')
  document.body.append(host)
  const app = createApp({ render: () => h(ListsPanel) }).use(i18n)
  app.mount(host)
  unmount = () => app.unmount()
  await settle()
  return { host, fetched }
}

function button(host: HTMLElement, name: string) {
  const found = [...host.querySelectorAll('button')].find(b => b.textContent?.trim() === name)
  if (!found)
    throw new Error(`no button ${name}`)
  return found
}

async function change(element: HTMLInputElement | HTMLSelectElement, value: string) {
  element.value = value
  element.dispatchEvent(new Event('input'))
  element.dispatchEvent(new Event('change'))
  await settle()
}

const row = (host: HTMLElement, key: string) => host.querySelector<HTMLElement>(`[data-testid="list-table"] [data-key="${key}"]`)!
const rowInputs = (host: HTMLElement, key: string) => [...row(host, key).querySelectorAll('input')]
const addInputs = (host: HTMLElement) => [...host.querySelectorAll<HTMLInputElement>('[data-testid="list-add"] input')]
const posts = (fetched: ReturnType<typeof vi.fn>) => fetched.mock.calls.filter(call => call[1]?.method === 'POST')
  .map(call => [call[0], JSON.parse(String(call[1].body))])

function savedAs(version: number): Backend {
  return async (_path, init) => new Response(JSON.stringify({ ...LISTS[0], version, based_on_version: version - 1, content: JSON.parse(String(init!.body)).content }), { status: 201 })
}

describe('the lists panel', () => {
  it('renames, removes and adds entries, then saves them as the list\'s next version and loads the lists again', async () => {
    const { host, fetched } = await mountPanel(savedAs(2))
    expect([...host.querySelectorAll('[data-testid="list-table"] tbody tr')].map(tr => tr.getAttribute('data-key'))).toEqual(['assembly', 'attachment', 'hemming'])
    await change(rowInputs(host, 'attachment')[1]!, 'Pegado de piezas')
    row(host, 'hemming').querySelector('button')!.click()
    await nextTick()
    const [en, es] = addInputs(host)
    await change(en!, 'Bartacking')
    await change(es!, 'Presillado')
    button(host, 'Add').click()
    await settle()
    const before = fetched.mock.calls.filter(call => call[0] === '/api/lists').length
    button(host, 'Save the sewing phases as version 2').click()
    await settle()
    expect(posts(fetched)).toEqual([['/api/lists/phases_sewing/versions', { based_on_version: 1, content: { entries: [
      { key: 'assembly', en: 'Assembly', es: 'Ensamble' },
      { key: 'attachment', en: 'Attachment', es: 'Pegado de piezas' },
      { key: 'bartacking', en: 'Bartacking', es: 'Presillado' },
    ] } }]])
    expect(host.querySelector('[data-testid="list-message"]')!.textContent).toBe('Saved: Sewing phases, version 2.')
    expect(fetched.mock.calls.filter(call => call[0] === '/api/lists').length).toBe(before + 1)
  })

  it('names the list it saves in its save button, in both languages, so it is never the step editor\'s "Save as version"', async () => {
    i18n.global.locale.value = 'es'
    const { host } = await mountPanel()
    const save = () => host.querySelector('[data-testid="list-save"]')!.textContent?.trim()
    expect(save()).toBe('Guardar las fases de costura como versión 2')
    await change(host.querySelector<HTMLSelectElement>('[data-testid="list-pick"]')!, 'machine_types')
    expect(save()).toBe('Guardar los tipos de máquina como versión 3')
    i18n.global.locale.value = 'en'
    await settle()
    expect(save()).toBe('Save the machine types as version 3')
  })

  it('shows the backend\'s refusal message by message and keeps the changes', async () => {
    const refusing: Backend = async () => new Response(JSON.stringify({ errors: ['"Assembly": the English name appears twice in this list'] }), { status: 422 })
    const { host } = await mountPanel(refusing)
    const [en, es] = addInputs(host)
    await change(en!, 'Assembly')
    await change(es!, 'Armado')
    button(host, 'Add').click()
    await settle()
    button(host, 'Save the sewing phases as version 2').click()
    await settle()
    const errors = host.querySelector('[data-testid="list-errors"]')!
    expect(errors.querySelector('p')!.textContent).toBe('Version 2 of the list was not saved:')
    expect([...errors.querySelectorAll('li')].map(li => li.textContent)).toEqual(['"Assembly": the English name appears twice in this list'])
    expect(host.querySelectorAll('[data-testid="list-table"] tbody tr')).toHaveLength(4)
  })

  it('shows the starter library with each step\'s SMV and source, marks a study step\'s phase and kind as estimates, and saves a retimed step keeping its study\'s SMV', async () => {
    const { host, fetched } = await mountPanel(savedAs(2))
    await change(host.querySelector<HTMLSelectElement>('[data-testid="list-pick"]')!, 'starter_steps')
    expect(host.querySelector('[data-testid="list-studies"]')!.textContent).toContain('Someone (2020), A made-up journal: 2 of its 2 operations are here, and their printed SMVs sum to 0.577 minutes; the study prints 0.577. Retrieved 2026-12-27.')
    const cells = (key: string) => [...row(host, key).querySelectorAll('td')].slice(3, 8).map(td => td.textContent)
    expect(cells('s1')).toEqual(['Someone (2020) SMV, estimate; basic minutes are worked back from it', 'Assembly, estimate', 'Overlock', 'Estimate', 'Machine, estimate'])
    expect(cells('s2')[0]).toBe('Changed on this install, estimate; the study prints 0.241; basic minutes are worked back from it')
    expect(cells('own')).toEqual(['Added on this install, estimate; basic minutes are worked back from it', 'Kitting', '—', '—', 'Manual'])
    expect(host.textContent).toContain('Each starter time is an SMV, which already holds its allowances.')
    await change(rowInputs(host, 's1')[2]!, '0,4')
    button(host, 'Save the starter step library as version 2').click()
    await settle()
    const [[path, body]] = posts(fetched) as [[string, { content: { steps: unknown[] } }]]
    expect(path).toBe('/api/lists/starter_steps/versions')
    expect(body.content.steps[0]).toEqual({ ...(LISTS[4] as StarterVersion).content.steps[0], smv: 0.4 })
  })

  it('shows an older version as it was saved, with nothing to change', async () => {
    const older = { ...LISTS[2], version: 1, based_on_version: null, content: { entries: [{ key: 'overlock', en: 'Overlock', es: 'Overlock' }] } }
    const { host, fetched } = await mountPanel(async path => (path === '/api/lists/machine_types/versions/1'
      ? new Response(JSON.stringify(older), { status: 200 })
      : new Response('{}', { status: 404 })))
    await change(host.querySelector<HTMLSelectElement>('[data-testid="list-pick"]')!, 'machine_types')
    const versions = host.querySelector<HTMLSelectElement>('[data-testid="list-version"]')!
    expect([...versions.options].map(option => option.textContent?.trim())).toEqual(['Version 2, in use, saved 2027-01-05 10:00:00 UTC', 'Version 1, saved 2027-01-05 10:00:00 UTC'])
    await change(versions, '1')
    expect(fetched.mock.calls.some(call => call[0] === '/api/lists/machine_types/versions/1')).toBe(true)
    expect(host.querySelector('[data-testid="list-older"]')).not.toBeNull()
    expect([...host.querySelectorAll('[data-testid="list-table"] tbody td')].map(td => td.textContent)).toEqual(['Overlock', 'Overlock'])
    expect(host.querySelector('[data-testid="list-table"] input')).toBeNull()
    expect(host.querySelector('[data-testid="list-save"]')).toBeNull()
  })
})
