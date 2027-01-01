import { afterEach, describe, expect, it } from 'vitest'
import { createApp, h, nextTick } from 'vue'
import { i18n } from '@/i18n'
import { CORE_APPS } from '@/lib/coreApps'
import en from '@/locales/en.json'
import es from '@/locales/es.json'
import WorksWith from '@/screens/WorksWith.vue'

// "Works with the other apps" (SPEC › Expectations, the owner's rule of 2027-01-01), mounted with Vue in jsdom, in both
// languages: each other app with what it adds and which file goes where; a released app links to its own public
// repository, opened in a new tab, and a planned one shows "planned" and no link. The labels its file lines quote are
// the page's own, so renaming one alone fails here.

const languages = { en, es } as const

// The public repositories that exist today, and the apps that are planned, not released.
const RELEASED = {
  albSam: 'https://github.com/ccmanuelf/alb-sam',
  embroidery: 'https://github.com/ccmanuelf/embroidery-calculator',
  thread: 'https://github.com/ccmanuelf/thread-consumption-calculator',
  harness: 'https://github.com/ccmanuelf/panel-harness-calculator',
  cutting: 'https://github.com/ccmanuelf/cutting-room-calculator',
}
const PLANNED = ['vsm', 'layout', 'simulator']

let unmount: (() => void) | undefined
afterEach(() => {
  unmount?.()
  i18n.global.locale.value = 'en'
})

async function mountIn(locale: 'en' | 'es') {
  i18n.global.locale.value = locale
  const host = document.createElement('div')
  document.body.append(host)
  const app = createApp({ render: () => h(WorksWith) }).use(i18n)
  app.mount(host)
  unmount = () => app.unmount()
  await nextTick()
  return host
}

const clean = (element: Element | null) => element?.textContent?.replace(/\s+/g, ' ').trim()
const quotes = (text: string) => [...text.matchAll(/"([^"]+)"/g)].map(match => match[1])

describe('the list of other apps', () => {
  it('names the chain in order, then the calculators, each released app with its repository and the planned ones with none', () => {
    expect(CORE_APPS.map(app => app.id)).toEqual(['albSam', 'vsm', 'layout', 'simulator', 'embroidery', 'thread', 'harness', 'cutting'])
    expect(Object.fromEntries(CORE_APPS.filter(app => app.url).map(app => [app.id, app.url]))).toEqual(RELEASED)
    expect(CORE_APPS.filter(app => !app.url).map(app => app.id)).toEqual(PLANNED)
  })
})

describe.each(Object.entries(languages))('"Works with the other apps", in %s', (locale, messages) => {
  const words = messages.worksWith

  it('shows each app with what it adds and which file goes where, in its group', async () => {
    const host = await mountIn(locale as 'en' | 'es')
    expect(clean(host.querySelector('h3'))).toBe(words.heading)
    expect(clean(host.querySelector('[data-testid="works-with-precedence"]'))).toBe(words.precedence)
    for (const group of ['chain', 'calculators'] as const) {
      const shown = host.querySelector(`[data-testid="works-with-${group}"]`)!
      expect(clean(shown.querySelector('h4'))).toBe(words.group[group])
      const ids = [...shown.querySelectorAll('li')].map(item => item.getAttribute('data-app'))
      expect(ids).toEqual(CORE_APPS.filter(app => app.group === group).map(app => app.id))
    }
    for (const app of CORE_APPS) {
      const item = host.querySelector(`[data-app="${app.id}"]`)!
      const text = words.apps[app.id]
      expect(clean(item.querySelector('b'))).toBe(text.name)
      expect(clean(item)).toContain(text.adds)
      expect(clean(item.querySelector('[data-testid="works-with-file"]'))).toBe(text.file)
    }
  })

  it('links each released app to its repository in a new tab, and marks each planned app with no link', async () => {
    const host = await mountIn(locale as 'en' | 'es')
    for (const [id, url] of Object.entries(RELEASED)) {
      const link = host.querySelector<HTMLAnchorElement>(`[data-app="${id}"] a`)!
      expect(link.getAttribute('href'), id).toBe(url)
      expect(link.getAttribute('target'), id).toBe('_blank')
      expect(link.getAttribute('rel'), id).toBe('noopener noreferrer')
      expect(link.getAttribute('aria-label'), id).toBe(words.getNamed.replace('{name}', words.apps[id as keyof typeof RELEASED].name))
      expect(clean(link), id).toBe(words.get.replace('{name}', words.apps[id as keyof typeof RELEASED].name))
      expect(link.getAttribute('aria-label')!.startsWith(clean(link) ?? ''), id).toBe(true)
      expect(host.querySelector(`[data-app="${id}"] [data-testid="works-with-planned"]`), id).toBeNull()
    }
    for (const id of PLANNED) {
      expect(host.querySelector(`[data-app="${id}"] a`), id).toBeNull()
      expect(clean(host.querySelector(`[data-app="${id}"] [data-testid="works-with-planned"]`)), id).toBe(words.planned)
    }
    expect(host.querySelectorAll('a')).toHaveLength(Object.keys(RELEASED).length)
  })

  it('quotes in its file lines the labels the page shows', () => {
    expect(quotes(words.apps.albSam.file)).toEqual([messages.exports.heading])
    for (const id of ['embroidery', 'thread', 'harness'] as const)
      expect(quotes(words.apps[id].file), id).toEqual([messages.imports.heading, messages.editor.open])
  })
})
