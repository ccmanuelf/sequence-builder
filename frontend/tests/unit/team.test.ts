import type { Component } from 'vue'
import type { Role, SequenceFile, Session, VersionMinutes } from '@/lib/api'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { createApp, h } from 'vue'
import App from '@/App.vue'
import { i18n } from '@/i18n'
import { setSession } from '@/lib/session'
import en from '@/locales/en.json'
import FrontDoor from '@/screens/FrontDoor.vue'
import LibraryPanel from '@/screens/LibraryPanel.vue'
import ListsPanel from '@/screens/ListsPanel.vue'
import ProductList from '@/screens/ProductList.vue'
import ProductVersions from '@/screens/ProductVersions.vue'
import TeamPanel from '@/screens/TeamPanel.vue'
import { withLists } from './listsFixture'
import { SIGNED_OUT, SOLO, sessionAs } from './sessionFixture'

// Team mode and roles on the page (SPEC AC7), mounted with Vue in jsdom. Only fetch is replaced, by a stand-in that
// answers by method and path and records each request; the backend's own guard and its role matrix are in
// backend/tests/test_team.py. The page hides what a role may not use; the backend is the guard.

const settle = () => new Promise(resolve => setTimeout(resolve, 30))
const clean = (element: Element | null) => element?.textContent?.replace(/\s+/g, ' ').trim()

type Answer = unknown | ((init?: RequestInit) => Response | unknown)
const features = { video_upload: true, max_video_bytes: 1024 ** 3, video_types: ['video/mp4'], picture_upload: true, max_picture_bytes: 1024, picture_types: ['image/png'], ai_draft: { demo: false, on: false, cli_found: false, notice_confirmed_at: null } }
// What every stand-in answers unless a test says otherwise.
const DEFAULTS: Record<string, unknown> = { 'GET /api/health': { status: 'ok' }, 'GET /api/features': features }

function backend(answers: Record<string, Answer>) {
  return vi.fn(withLists(async (path: string, init?: RequestInit) => {
    const key = `${init?.method ?? 'GET'} ${path}`
    const answer = key in answers ? answers[key] : DEFAULTS[key]
    if (answer === undefined)
      return new Response(JSON.stringify({ detail: `no answer for ${key}` }), { status: 404 })
    const given = typeof answer === 'function' ? (answer as (init?: RequestInit) => unknown)(init) : answer
    return given instanceof Response ? given : new Response(JSON.stringify(given), { status: 200 })
  }))
}
const sent = (fetched: ReturnType<typeof backend>, key: string) => fetched.mock.calls
  .filter(([path, init]) => `${init?.method ?? 'GET'} ${path}` === key)
  .map(([, init]) => JSON.parse(String(init?.body ?? 'null')))

let unmount: (() => void) | undefined
afterEach(() => {
  unmount?.()
  unmount = undefined
  vi.unstubAllGlobals()
  setSession(null)
  i18n.global.locale.value = 'en'
  window.location.hash = ''
})

async function mount(component: Component, fetched: ReturnType<typeof backend>, props: Record<string, unknown> = {}) {
  vi.stubGlobal('fetch', fetched)
  const host = document.createElement('div')
  document.body.append(host)
  const app = createApp({ render: () => h(component, props) }).use(i18n)
  app.mount(host)
  unmount = () => app.unmount()
  await settle()
  return host
}

function type(host: HTMLElement, label: string, value: string) {
  const id = [...host.querySelectorAll('label')].find(item => item.textContent?.trim() === label)?.getAttribute('for')
  const input = (id ? host.querySelector(`#${CSS.escape(id)}`) : null) as HTMLInputElement | null
  expect(input, label).not.toBeNull()
  input!.value = value
  input!.dispatchEvent(new Event('input'))
  return input!
}

function button(host: HTMLElement, name: string) {
  return [...host.querySelectorAll('button')].find(item => item.textContent?.trim() === name) ?? null
}

describe('the sign-in screen of team mode', () => {
  it('is all the app shows until an account signs in, and the backend\'s refusal is shown as said', async () => {
    let signedIn: Session = SIGNED_OUT
    const fetched = backend({
      'GET /api/session': () => signedIn,
      'POST /api/session': (init?: RequestInit) => {
        const body = JSON.parse(String(init?.body))
        if (body.password !== 'reader-pass-phrase-1')
          return new Response(JSON.stringify({ detail: 'the account name or the password is wrong' }), { status: 401 })
        signedIn = sessionAs('reader', 'team', 'line-lead')
        return signedIn
      },
      'DELETE /api/session': () => (signedIn = SIGNED_OUT),
      'GET /api/released': [],
    })
    const host = await mount(App, fetched)
    expect(host.querySelector('[data-testid="sign-in"]')).not.toBeNull()
    expect(host.querySelector('[data-testid="front-door"]')).toBeNull()
    expect(clean(host.querySelector('[data-testid="session"]'))).toBe('Team mode')
    expect(host.querySelector('[data-testid="sign-out"]')).toBeNull()

    type(host, 'Account name', ' line-lead ')
    const password = type(host, 'Password', 'wrong-pass-phrase-1')
    expect(password.type).toBe('password')
    expect(password.autocomplete).toBe('current-password')
    await settle()
    host.querySelector<HTMLButtonElement>('[data-testid="sign-in-submit"]')!.click()
    await settle()
    expect(clean(host.querySelector('[data-testid="sign-in-errors"]'))).toBe('the account name or the password is wrong')
    expect(password.value).toBe('')
    expect(host.querySelector('[data-testid="front-door"]')).toBeNull()

    type(host, 'Password', 'reader-pass-phrase-1')
    await settle()
    host.querySelector<HTMLButtonElement>('[data-testid="sign-in-submit"]')!.click()
    await settle()
    expect(sent(fetched, 'POST /api/session')).toEqual([{ name: 'line-lead', password: 'wrong-pass-phrase-1' }, { name: 'line-lead', password: 'reader-pass-phrase-1' }])
    expect(host.querySelector('[data-testid="sign-in"]')).toBeNull()
    expect(host.querySelector('[data-testid="front-door"]')).not.toBeNull()
    expect(clean(host.querySelector('[data-testid="session"]'))).toBe('Team mode · line-lead · Reader')

    host.querySelector<HTMLButtonElement>('[data-testid="sign-out"]')!.click()
    await settle()
    expect(sent(fetched, 'DELETE /api/session')).toHaveLength(1)
    expect(host.querySelector('[data-testid="sign-in"]')).not.toBeNull()
  })

  it('comes back when the backend refuses a call for want of a sign-in, a session that expired say', async () => {
    let calls = 0
    const fetched = backend({
      'GET /api/session': () => (calls++ === 0 ? sessionAs('reader') : SIGNED_OUT),
      'GET /api/released': new Response(JSON.stringify({ detail: 'sign in first: this install is in team mode' }), { status: 401 }),
    })
    const host = await mount(App, fetched)
    await settle()
    expect(calls).toBe(2)
    expect(host.querySelector('[data-testid="sign-in"]')).not.toBeNull()
  })

  it('never shows in solo mode, whose one user is Admin', async () => {
    const host = await mount(App, backend({ 'GET /api/session': SOLO, 'GET /api/released': [] }))
    expect(host.querySelector('[data-testid="sign-in"]')).toBeNull()
    expect(clean(host.querySelector('[data-testid="session"]'))).toBe('Solo mode · Admin')
    expect(host.querySelector('[data-testid="sign-out"]')).toBeNull()
  })
})

// One version, a draft, with one step: enough for the product screen's buttons.
const file: SequenceFile = {
  created_at: '2027-01-05T10:00:00Z',
  sequence: { key: 'tee', product_name: 'Tee', status: 'draft', version: 1, based_on_version: null },
  settings: { settings_version: 1, pace_level: 'MTM100', speed_term: 'banded_rpm', allowance_form: 'add-on', personal_fatigue_percent: 15, machine_delay_percent: 5, figure_name: 'SAM' },
  phases: [{ key: 'assembly', name: 'Assembly' }],
  operations: [{ op_id: 'S10', step: 10, phase: 'assembly', operation: 'Trim threads', kind: 'manual', predecessors: [], method: 'typed', basic_time_min: 0.2, time_basis: 'per_piece', source: 'entered' }],
}
const minutes: VersionMinutes = {
  allowance_form: 'add-on',
  personal_fatigue_percent: '15',
  machine_delay_percent: '5',
  personal_fatigue_decimal: '0.15',
  machine_delay_decimal: '0.05',
  steps: [{ op_id: 'S10', kind: 'manual', time_basis: 'per_piece', basic_min: '0.2', machine_run_min: null, machine_delay_applies: false, allowance_factor: '1.15', allowed_min: '0.23' }],
  per_piece_total: { op_ids: ['S10'], basic_min: '0.2', allowed_min: '0.23' },
  slowest: [],
  coded: {},
}

describe('each role sees only the controls it may use', () => {
  const shown = (host: HTMLElement, ids: string[]) => ids.filter(id => host.querySelector(`[data-testid="${id}"]`) !== null)

  it.each([
    ['reader', []],
    ['creator', ['edit', 'study-button', 'teardown-button', 'anatomy-button']],
    ['poweruser', ['edit', 'study-button', 'teardown-button', 'anatomy-button', 'release-button']],
    ['admin', ['edit', 'study-button', 'teardown-button', 'anatomy-button', 'release-button']],
  ] as [Role, string[]][])('on a product\'s versions, as a %s', async (role, expected) => {
    setSession(sessionAs(role))
    const host = await mount(ProductVersions, backend({
      'GET /api/products/tee/versions': [{ version: 1, based_on_version: null, status: 'draft', note: null, saved_at: file.created_at }],
      'GET /api/products/tee/versions/1': file,
      'GET /api/products/tee/versions/1/minutes': minutes,
    }), { productKey: 'tee' })
    expect(host.querySelector('[data-testid="product-heading"]')).not.toBeNull()
    const edit = button(host, en.editor.open) ? ['edit'] : []
    expect([...edit, ...shown(host, ['study-button', 'teardown-button', 'anatomy-button', 'release-button'])]).toEqual(expected)
    // Every role reads the math and the exports.
    expect(shown(host, ['math-button', 'export-links'])).toEqual(['math-button', 'export-links'])
  })

  it.each([
    ['reader', [], en.settings.ownerOnly],
    ['creator', ['new-heading', 'new-teardown-button', 'new-anatomy-button'], en.settings.ownerOnly],
    ['poweruser', ['new-heading', 'new-teardown-button', 'new-anatomy-button', 'ai-settings-switch'], null],
    ['admin', ['new-heading', 'new-teardown-button', 'new-anatomy-button', 'ai-settings-switch', 'team-panel'], null],
  ] as [Role, string[], string | null][])('on the product list, as a %s', async (role, expected, note) => {
    setSession(sessionAs(role))
    const host = await mount(ProductList, backend({ 'GET /api/products': [], 'GET /api/features': features, 'GET /api/accounts': [] }))
    expect(host.querySelector('[data-testid="no-products"]')).not.toBeNull()
    const ids = ['new-teardown-button', 'new-anatomy-button', 'ai-settings-switch', 'team-panel']
    expect([...(host.querySelector('#new-heading') ? ['new-heading'] : []), ...shown(host, ids)]).toEqual(expected)
    const owner = [...host.querySelectorAll('[data-testid="ai-settings"] p')].map(clean)
    expect(owner.includes(en.settings.ownerOnly)).toBe(note !== null)
  })

  it.each([['creator', false], ['poweruser', true]] as [Role, boolean][])('the samples on the front door, as a %s', async (role, offered) => {
    setSession(sessionAs(role))
    const host = await mount(FrontDoor, backend({ 'GET /api/released': [] }))
    expect(host.querySelector('[data-testid="none-released"]')).not.toBeNull()
    expect(host.querySelector('[data-testid="load-samples"]') !== null).toBe(offered)
  })

  it.each([['creator', false], ['poweruser', true]] as [Role, boolean][])('the built-in lists and the libraries, as a %s', async (role, edits) => {
    setSession(sessionAs(role))
    const lists = await mount(ListsPanel, backend({}))
    expect(lists.querySelector('[data-testid="list-table"]')).not.toBeNull()
    expect(lists.querySelector('[data-testid="list-add"]') !== null).toBe(edits)
    expect(lists.querySelector('[data-testid="list-save"]') !== null).toBe(edits)
    expect(lists.querySelectorAll('[data-testid="list-table"] input').length > 0).toBe(edits)
    unmount?.()
    const libraries = await mount(LibraryPanel, backend({ 'GET /api/libraries': [] }))
    expect(libraries.querySelector('[data-testid="libraries"]')).not.toBeNull()
    expect(libraries.querySelector('[data-testid="library-file"]') !== null).toBe(edits)
  })
})

describe('the Admin\'s team screen', () => {
  const accounts = [
    { id: 1, name: 'boss', role: 'admin', disabled: false, created_at: 'x', changed_at: 'x' },
    { id: 2, name: 'worker', role: 'reader', disabled: false, created_at: 'x', changed_at: 'x' },
  ]

  it('turns team mode on only after the Admin names their own account and password, typed twice, and asks once', async () => {
    setSession(SOLO)
    const fetched = backend({ 'PUT /api/team': sessionAs('admin', 'team', 'boss'), 'GET /api/accounts': accounts.slice(0, 1) })
    const host = await mount(TeamPanel, fetched)
    expect(host.querySelector('input[type="password"]')).toBeNull()
    host.querySelector<HTMLButtonElement>('[data-testid="team-setup"]')!.click()
    await settle()
    const on = host.querySelector<HTMLButtonElement>('[data-testid="team-on"]')!
    expect(on.disabled).toBe(true)
    type(host, 'Your account name', 'boss')
    type(host, 'Your password', 'boss-pass-phrase-1')
    type(host, 'Repeat the password', 'boss-pass-2')
    await settle()
    expect(clean(host.querySelector('[data-testid="team-mismatch"]'))).toBe('The two passwords differ.')
    expect(on.disabled).toBe(true)
    type(host, 'Repeat the password', 'boss-pass-phrase-1')
    await settle()
    on.click()
    await settle()
    expect(clean(host.querySelector('#team-on-question'))).toBe('Turn team mode on? From then on everyone signs in, and you sign in as boss, an Admin.')
    expect(sent(fetched, 'PUT /api/team')).toEqual([])
    host.querySelector<HTMLButtonElement>('[data-testid="team-on-yes"]')!.click()
    await settle()
    expect(sent(fetched, 'PUT /api/team')).toEqual([{ on: true, name: 'boss', password: 'boss-pass-phrase-1' }])
    expect([...host.querySelectorAll('[data-account]')].map(row => row.getAttribute('data-account'))).toEqual(['boss'])
  })

  it('creates an account, changes a role, resets a password, disables an account and turns team mode off', async () => {
    setSession(sessionAs('admin', 'team', 'boss'))
    const fetched = backend({
      'GET /api/accounts': accounts,
      'POST /api/accounts': { id: 3, name: 'cutter', role: 'creator', disabled: false, created_at: 'x', changed_at: 'x' },
      'PUT /api/accounts/2': (init?: RequestInit) => ({ ...accounts[1], ...JSON.parse(String(init?.body)) }),
      'PUT /api/accounts/2/password': accounts[1],
      'PUT /api/team': SOLO,
    })
    const host = await mount(TeamPanel, fetched)
    expect([...host.querySelectorAll('[data-account]')].map(row => row.getAttribute('data-account'))).toEqual(['boss', 'worker'])

    type(host, 'Account name', 'cutter')
    host.querySelector<HTMLSelectElement>('[data-testid="account-new"] select')!.value = 'creator'
    host.querySelector<HTMLSelectElement>('[data-testid="account-new"] select')!.dispatchEvent(new Event('change'))
    type(host, 'Password', 'cutter-pass-phrase-1')
    await settle()
    host.querySelector<HTMLButtonElement>('[data-testid="account-create"]')!.click()
    await settle()
    expect(sent(fetched, 'POST /api/accounts')).toEqual([{ name: 'cutter', role: 'creator', password: 'cutter-pass-phrase-1' }])
    expect(clean(host.querySelector('[data-testid="team-message"]'))).toBe('Account cutter created, as Creator.')

    const role = host.querySelector<HTMLSelectElement>('select[aria-label="Role of worker"]')!
    role.value = 'creator'
    role.dispatchEvent(new Event('change'))
    await settle()
    expect(sent(fetched, 'PUT /api/accounts/2')).toEqual([{ role: 'creator' }])

    const fresh = host.querySelector<HTMLInputElement>('input[aria-label="New password for worker"]')!
    fresh.value = 'worker-pass-2'
    fresh.dispatchEvent(new Event('input'))
    await settle()
    host.querySelector<HTMLButtonElement>('button[aria-label="Reset the password of worker"]')!.click()
    await settle()
    expect(sent(fetched, 'PUT /api/accounts/2/password')).toEqual([{ password: 'worker-pass-2' }])
    expect(clean(host.querySelector('[data-testid="team-message"]'))).toBe('The password of worker is reset, and its sessions ended.')

    host.querySelector<HTMLButtonElement>('button[aria-label="Disable worker"]')!.click()
    await settle()
    expect(sent(fetched, 'PUT /api/accounts/2').at(-1)).toEqual({ disabled: true })
    expect(clean(host.querySelector('[data-account="worker"] td:nth-child(3) span'))).toBe('Disabled')

    host.querySelector<HTMLButtonElement>('[data-testid="team-off"]')!.click()
    await settle()
    expect(sent(fetched, 'PUT /api/team')).toEqual([])
    host.querySelector<HTMLButtonElement>('[data-testid="team-off-yes"]')!.click()
    await settle()
    expect(sent(fetched, 'PUT /api/team')).toEqual([{ on: false }])
    expect(host.querySelector('[data-testid="team-setup"]')).not.toBeNull()
  })

  it('offers no way to turn team mode on in the public demo, which stays in solo mode', async () => {
    setSession(SOLO)
    const host = await mount(TeamPanel, backend({ 'GET /api/features': { ...features, ai_draft: { ...features.ai_draft, demo: true } } }))
    expect(clean(host.querySelector('[data-testid="team-demo"]'))).toBe('The public demo stays in solo mode.')
    expect(host.querySelector('[data-testid="team-on"]')).toBeNull()
    expect(host.querySelector('[data-testid="team-setup"]')).toBeNull()
  })

  it('switches the engineer position on, which the session then says', async () => {
    setSession(SOLO)
    const fetched = backend({ 'PUT /api/settings/engineer-role': { engineer_role: true }, 'GET /api/session': { ...SOLO, engineer_role: true } })
    const host = await mount(TeamPanel, fetched)
    expect(clean(host.querySelector('[data-testid="engineer-state"]'))).toBe('The engineer position is off.')
    host.querySelector<HTMLButtonElement>('[data-testid="engineer-switch"]')!.click()
    await settle()
    expect(sent(fetched, 'PUT /api/settings/engineer-role')).toEqual([{ on: true }])
    expect(clean(host.querySelector('[data-testid="engineer-state"]'))).toBe('The engineer position is on.')
  })

  it('shows the backend\'s refusal as said', async () => {
    setSession(sessionAs('admin', 'team', 'boss'))
    const host = await mount(TeamPanel, backend({
      'GET /api/accounts': accounts,
      'PUT /api/accounts/1': new Response(JSON.stringify({ detail: 'boss is the last enabled Admin: make another Admin first' }), { status: 409 }),
    }))
    host.querySelector<HTMLButtonElement>('button[aria-label="Disable boss"]')!.click()
    await settle()
    expect(clean(host.querySelector('[data-testid="team-errors"]'))).toBe('boss is the last enabled Admin: make another Admin first')
  })
})
