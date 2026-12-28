import type { ChildProcess } from 'node:child_process'
import type { AddressInfo } from 'node:net'
import type { Page } from '@playwright/test'
import { spawn } from 'node:child_process'
import { mkdtempSync, rmSync } from 'node:fs'
import { createServer } from 'node:net'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { expect, test } from '@playwright/test'

// Team mode and roles through the real wiring (SPEC AC7): the Admin turns team mode on, creates a Reader and a Creator,
// and each signs in and sees only their controls, in English on a desktop and in Spanish at 390 px. Team mode changes
// the whole install, so these tests run on a backend of their own, with its own empty database, started the way the
// README starts it (`npm run backend`); every other browser test runs in solo mode on the shared one. The web server
// for the other tests has already built frontend/dist, which this backend serves.
const script = fileURLToPath(new URL('../../scripts/backend.js', import.meta.url))
const ADMIN = { name: 'boss', password: 'boss-pass-phrase-1' }
const READER = { name: 'line-reader', password: 'reader-pass-phrase-1' }
const CREATOR = { name: 'line-creator', password: 'creator-pass-phrase-1' }
const PRODUCT = 'Team tee'

let started: ChildProcess | undefined
let folder = ''
let base = ''

async function freePort() {
  const server = createServer()
  await new Promise<void>(resolve => server.listen(0, '127.0.0.1', resolve))
  const { port } = server.address() as AddressInfo
  await new Promise(resolve => server.close(resolve))
  return port
}

async function answers(url: string) {
  try {
    return (await fetch(`${url}/api/health`)).ok
  }
  catch {
    return false
  }
}

test.describe.configure({ mode: 'serial' })

test.beforeAll(async () => {
  folder = mkdtempSync(join(tmpdir(), 'sequence-builder-team-'))
  const port = await freePort()
  base = `http://127.0.0.1:${port}`
  // Its own process group, so the end of the run stops uvicorn too.
  started = spawn(process.execPath, [script], {
    env: { ...process.env, BACKEND_PORT: String(port), SEQUENCE_BUILDER_DB: join(folder, 'team.db') },
    detached: true,
    stdio: 'ignore',
  })
  await expect.poll(() => answers(base), { timeout: 20_000 }).toBe(true)
})

test.afterAll(() => {
  try {
    if (started?.pid)
      process.kill(-started.pid, 'SIGTERM')
  }
  catch {
    // The group has already gone: nothing is left to stop.
  }
  started = undefined
  rmSync(folder, { recursive: true, force: true })
})

const WORDS = {
  en: { name: 'Account name', password: 'Password', submit: 'Sign in' },
  es: { name: 'Nombre de la cuenta', password: 'Contraseña', submit: 'Iniciar sesión' },
}

async function signIn(page: Page, account: { name: string, password: string }, lang: 'en' | 'es') {
  const form = page.getByTestId('sign-in')
  await expect(form).toBeVisible()
  await form.getByLabel(WORDS[lang].name, { exact: true }).fill(account.name)
  await form.getByLabel(WORDS[lang].password, { exact: true }).fill(account.password)
  await form.getByRole('button', { name: WORDS[lang].submit, exact: true }).click()
  await expect(page.getByTestId('sign-in')).toHaveCount(0)
  await expect(page.getByTestId('front-door')).toBeVisible()
}

async function signOut(page: Page) {
  await page.getByTestId('sign-out').click()
  await expect(page.getByTestId('sign-in')).toBeVisible()
}

const sideways = (page: Page) => page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)

test('in English: the Admin turns team mode on and creates a Reader and a Creator, who each see only their controls', async ({ page }) => {
  await page.goto(`${base}/`)
  await expect(page.getByTestId('session')).toHaveText('Solo mode · Admin')
  await page.getByTestId('load-samples').click()
  await expect(page.getByTestId('front-pick')).toBeVisible()
  await page.getByTestId('to-products').click()

  const team = page.getByTestId('team-panel')
  await team.getByRole('button', { name: 'Set up team mode', exact: true }).click()
  await team.getByLabel('Your account name', { exact: true }).fill(ADMIN.name)
  await team.getByLabel('Your password', { exact: true }).fill(ADMIN.password)
  await team.getByLabel('Repeat the password', { exact: true }).fill(ADMIN.password)
  await team.getByRole('button', { name: 'Turn team mode on', exact: true }).click()
  await expect(team.getByTestId('team-on-confirm')).toContainText('you sign in as boss, an Admin')
  await team.getByRole('button', { name: 'Yes, turn it on', exact: true }).click()
  await expect(page.getByTestId('session')).toHaveText('Team mode · boss · Admin')

  for (const [account, role] of [[READER, 'Reader'], [CREATOR, 'Creator']] as const) {
    await team.getByLabel('Account name', { exact: true }).fill(account.name)
    await team.getByLabel('Role', { exact: true }).selectOption({ label: role })
    await team.getByLabel('Password', { exact: true }).fill(account.password)
    await team.getByRole('button', { name: 'Create the account', exact: true }).click()
    await expect(team.getByTestId('team-message')).toHaveText(`Account ${account.name} created, as ${role}.`)
  }
  await expect(team.locator('[data-account]')).toHaveCount(3)
  await signOut(page)

  // The Reader opens and reviews: no product to start, no editing, no capture, no release, no accounts.
  await signIn(page, READER, 'en')
  await expect(page.getByTestId('session')).toHaveText('Team mode · line-reader · Reader')
  await expect(page.getByTestId('load-samples')).toHaveCount(0)
  await page.getByTestId('to-products').click()
  await expect(page.getByTestId('product-table')).toBeVisible()
  await expect(page.getByRole('heading', { name: 'New product', exact: true })).toHaveCount(0)
  await expect(page.getByTestId('team-panel')).toHaveCount(0)
  await page.getByRole('button', { name: 'Open Basic t-shirt (sample)', exact: true }).click()
  await expect(page.getByTestId('product-heading')).toHaveText('Basic t-shirt (sample)')
  await expect(page.getByTestId('math-button')).toBeVisible()
  await expect(page.getByTestId('export-links')).toBeVisible()
  await expect(page.getByRole('button', { name: 'Edit steps', exact: true })).toHaveCount(0)
  await expect(page.getByTestId('study-button')).toHaveCount(0)
  // The page hides it; the backend refuses it anyway.
  expect((await page.request.post(`${base}/api/products/sample-basic-t-shirt/versions/1/release`)).status()).toBe(403)
  await signOut(page)

  // The Creator also makes drafts and captures, and does not release.
  await signIn(page, CREATOR, 'en')
  await page.getByTestId('to-products').click()
  await expect(page.getByTestId('team-panel')).toHaveCount(0)
  await page.getByLabel('Product name', { exact: true }).fill(PRODUCT)
  await page.getByLabel('First phase', { exact: true }).selectOption('assembly')
  await page.getByLabel('First step', { exact: true }).fill('Trim threads')
  await page.getByRole('button', { name: 'Manual', exact: true }).click()
  await page.getByLabel('Basic minutes', { exact: true }).fill('0.2')
  await page.getByRole('button', { name: 'Save version 1', exact: true }).click()
  await expect(page.getByTestId('product-heading')).toHaveText(PRODUCT)
  await expect(page.getByRole('button', { name: 'Edit steps', exact: true })).toBeVisible()
  await expect(page.getByTestId('study-button')).toBeVisible()
  await expect(page.getByTestId('release-button')).toHaveCount(0)
  await signOut(page)
})

test.describe('at phone width', () => {
  test.use({ viewport: { width: 390, height: 900 } })

  test('in Spanish: each account signs in and sees only its controls, and no screen scrolls sideways', async ({ page }) => {
    await page.addInitScript(() => localStorage.setItem('language', 'es'))
    await page.goto(`${base}/`)
    await expect(page.getByTestId('session')).toHaveText('Modo de equipo')
    expect(await sideways(page)).toBeLessThanOrEqual(0)

    await signIn(page, READER, 'es')
    await expect(page.getByTestId('session')).toHaveText('Modo de equipo · line-reader · Lector')
    await page.getByTestId('to-products').click()
    await expect(page.getByTestId('product-table')).toBeVisible()
    await expect(page.getByRole('heading', { name: 'Producto nuevo', exact: true })).toHaveCount(0)
    expect(await sideways(page)).toBeLessThanOrEqual(0)
    await signOut(page)

    await signIn(page, CREATOR, 'es')
    await page.getByTestId('to-products').click()
    await expect(page.getByRole('heading', { name: 'Producto nuevo', exact: true })).toBeVisible()
    await page.getByRole('button', { name: `Abrir ${PRODUCT}`, exact: true }).click()
    await expect(page.getByRole('button', { name: 'Editar pasos', exact: true })).toBeVisible()
    await expect(page.getByTestId('release-button')).toHaveCount(0)
    expect(await sideways(page)).toBeLessThanOrEqual(0)
    await signOut(page)

    await signIn(page, ADMIN, 'es')
    await page.getByTestId('to-products').click()
    const team = page.getByTestId('team-panel')
    await expect(team.getByRole('heading', { name: 'Modo de equipo y cuentas', exact: true })).toBeVisible()
    await expect(team.locator('[data-account]')).toHaveCount(3)
    expect(await sideways(page)).toBeLessThanOrEqual(0)
    await page.getByRole('button', { name: `Abrir ${PRODUCT}`, exact: true }).click()
    await expect(page.getByTestId('release-button')).toHaveText('Liberar la versión 1')
    expect(await sideways(page)).toBeLessThanOrEqual(0)
  })
})
