import type { Locator, Page } from '@playwright/test'
import { expect, test } from '@playwright/test'

// SPEC S3 and AC3 through the real wiring: a library file is loaded on the page and stored by the backend; a step
// timed by a time system takes its codes in the grid, and the backend works out their TMU and basic minutes at the
// pace level picked, refuses a code its library does not hold, and works every coded step out again when the version
// is saved. The figures are KT-05's 311 TMU: 0.1866 min at MTM100 and 0.1555 at BSI 100 (Scott-Grant, "The difference
// between BS100 and MTM100", SPEC Known-answer checks). The library's codes and TMU (KA 5.6, KB 299.8, so
// 2 × 5.6 + 299.8 = 311) are made up to test the arithmetic; the app ships no time-system table. Each test makes its
// own product and loads a library for a system no other test uses, since the newest library for a system is the one
// its codes are looked up in.

function library(system: string, name: string, version: string, codes: Record<string, number>) {
  return {
    name: `${name}-${version}.json`,
    mimeType: 'application/json',
    buffer: Buffer.from(JSON.stringify({
      system,
      name,
      version,
      source: 'Made up for the browser tests',
      licence_holder: 'Nobody: test values',
      codes: Object.entries(codes).map(([code, tmu]) => ({ code, tmu, description: `Test code ${code}` })),
    })),
  }
}

function cell(page: Page, opId: string, col: string): Locator {
  return page.getByTestId('step-grid').locator(`[row-id="${opId}"] [col-id="${col}"]`)
}

async function type(page: Page, opId: string, col: string, text: string) {
  await cell(page, opId, col).click()
  const input = cell(page, opId, col).locator('input')
  await input.fill(text)
  await input.press('Enter')
  await expect(cell(page, opId, col)).toHaveText(text)
}

async function pick(page: Page, opId: string, col: string, value: string, shown: string) {
  await cell(page, opId, col).click()
  await cell(page, opId, col).locator('select').selectOption(value)
  await expect(cell(page, opId, col)).toHaveText(shown)
}

interface Words {
  name: string
  phase: string
  first: string
  machine: string
  basic: string
  save1: string
  edit: string
  load: string
  pace: string
  note: string
  saveN: (n: number) => string
  math: string
}

const english: Words = {
  name: 'Product name',
  phase: 'First phase',
  first: 'First step',
  machine: 'Machine',
  basic: 'Basic minutes',
  save1: 'Save version 1',
  edit: 'Edit steps',
  load: 'Load a library file',
  pace: 'Pace level',
  note: 'What changed, and why',
  saveN: n => `Save as version ${n}`,
  math: 'See the math',
}

const spanish: Words = {
  name: 'Nombre del producto',
  phase: 'Primera fase',
  first: 'Primer paso',
  machine: 'Máquina',
  basic: 'Minutos básicos',
  save1: 'Guardar versión 1',
  edit: 'Editar pasos',
  load: 'Cargar un archivo de biblioteca',
  pace: 'Nivel de ritmo',
  note: 'Qué cambió y por qué',
  saveN: n => `Guardar como versión ${n}`,
  math: 'Ver el cálculo',
}

// A product with one machine step of 0.5 typed minutes, its editor open.
async function newProduct(page: Page, w: Words, name: string) {
  await page.goto('/#products')
  await page.getByLabel(w.name).fill(name)
  await page.getByLabel(w.phase).selectOption('assembly')
  await page.getByLabel(w.first).fill('Fold and place label')
  await page.getByRole('button', { name: w.machine, exact: true }).click()
  await page.getByLabel(w.basic).fill('0.5')
  await page.getByRole('button', { name: w.save1 }).click()
  await expect(page.getByTestId('product-heading')).toHaveText(name)
  await page.getByRole('button', { name: w.edit }).click()
}

const formulas = (page: Page, step: string) => page.getByTestId('math-view').locator(`[data-step="${step}"] [data-testid="formula"]`)

test('a library loads, a coded step takes its minutes from its codes at the pace level, and saves with them', async ({ page }) => {
  await newProduct(page, english, 'Coded tee')
  await page.getByLabel(english.load).setInputFiles(library('MTM-SD', 'Browser library SD', '1', { KA: 5.6, KB: 299.8 }))
  await expect(page.getByTestId('library-message')).toHaveText('Loaded: Browser library SD, version 1.')
  await expect(page.getByTestId('library-list').locator('tbody tr').filter({ hasText: 'Browser library SD' }).locator('td'))
    .toHaveText(['Browser library SD', '1', 'MTM-SD', '2', 'Made up for the browser tests', 'In use'])

  await pick(page, 'S10', 'method', 'MTM-SD', 'MTM-SD')
  await type(page, 'S10', 'codes', '2×KA KB')
  await expect(cell(page, 'S10', 'tmu')).toHaveText('311')
  await expect(cell(page, 'S10', 'basic')).toHaveText('0.1866')

  // A code the library does not hold is refused and named, and the step shows no minutes.
  await type(page, 'S10', 'codes', '2×KA K')
  await expect(page.getByTestId('codes-errors').locator('li')).toHaveText(['S10: K: not in the MTM-SD library Browser library SD 1'])
  await expect(cell(page, 'S10', 'basic')).toHaveText('')
  await type(page, 'S10', 'codes', '2×KA KB')
  await expect(page.getByTestId('codes-errors').locator('li')).toHaveCount(0)

  await page.getByLabel(english.pace).selectOption('BSI100')
  await expect(cell(page, 'S10', 'basic')).toHaveText('0.1555')
  await page.getByLabel(english.note).fill('Coded at BSI 100')
  await page.getByRole('button', { name: english.saveN(2) }).click()
  await expect(page.getByTestId('shown-version').getByRole('heading', { name: 'Version 2', exact: true })).toBeVisible()
  await expect(page.getByTestId('step-table').locator('[data-op="S10"] td').nth(4)).toHaveText('0.1555')

  // The stored file holds the backend's figures for the codes.
  const file = await (await page.request.get('/api/products/coded-tee/versions/2')).json()
  expect(file.settings.pace_level).toBe('BSI100')
  expect(file.operations[0]).toMatchObject({ method: 'MTM-SD', codes: '2×KA KB', library: { name: 'Browser library SD', version: '1' }, tmu: 311, basic_time_min: 0.1555, checked: true, source: 'table' })

  await page.getByRole('button', { name: english.math }).click()
  await expect(page.getByTestId('math-view').locator('[data-step="S10"] [data-testid="codes-note"]'))
    .toHaveText('MTM-SD codes 2×KA KB, from the library Browser library SD, version 1, at BSI 100 (2,000 TMU per minute).')
  await expect(formulas(page, 'S10').nth(0)).toContainText('TMU sum = (((2) × (TMU, KA)) + (TMU, KB))')
  await expect(formulas(page, 'S10').nth(0)).toContainText('= (((2) × (5.6)) + (299.8)) = 311')
  await expect(formulas(page, 'S10').nth(1)).toContainText('Minutes per TMU = ((1) ÷ ((20) × (100)))')
  await expect(formulas(page, 'S10').nth(1)).toContainText('= ((1) ÷ ((20) × (100))) = 0.0005')
  await expect(formulas(page, 'S10').nth(2)).toContainText('= ((311) × (0.0005)) = 0.1555')

  // The pace level back to MTM100, with nothing else changed, saves version 3 with the step worked out again.
  await page.getByRole('button', { name: english.edit }).click()
  await page.getByLabel(english.pace).selectOption('MTM100')
  await page.getByLabel(english.note).fill('Back to MTM100')
  await page.getByRole('button', { name: english.saveN(3) }).click()
  await expect(page.getByTestId('shown-version').getByRole('heading', { name: 'Version 3', exact: true })).toBeVisible()
  await expect(page.getByTestId('step-table').locator('[data-op="S10"] td').nth(4)).toHaveText('0.1866')
})

test('a save is refused, naming the step and the code, when the newest library no longer holds a code', async ({ page }) => {
  await newProduct(page, english, 'Recoded tee')
  await page.getByLabel(english.load).setInputFiles(library('MTM-2', 'Browser library 2', '1', { KA: 5.6, KB: 299.8 }))
  await expect(page.getByTestId('library-message')).toHaveText('Loaded: Browser library 2, version 1.')
  await pick(page, 'S10', 'method', 'MTM-2', 'MTM-2')
  await type(page, 'S10', 'codes', '2×KA KB')
  await expect(cell(page, 'S10', 'basic')).toHaveText('0.1866')
  await page.getByLabel(english.note).fill('Coded')
  await page.getByRole('button', { name: english.saveN(2) }).click()
  await expect(page.getByTestId('shown-version').getByRole('heading', { name: 'Version 2', exact: true })).toBeVisible()

  // Version 2 of the library drops KB; the same name and version with other content would be refused.
  await page.getByRole('button', { name: english.edit }).click()
  await page.getByLabel(english.load).setInputFiles(library('MTM-2', 'Browser library 2', '1', { KA: 5.6 }))
  await expect(page.getByTestId('library-errors')).toContainText('already loaded for MTM-2 with other content')
  await expect(page.getByTestId('library-file')).toBeEnabled()
  await page.getByLabel(english.load).setInputFiles(library('MTM-2', 'Browser library 2', '2', { KA: 5.6 }))
  await expect(page.getByTestId('library-message')).toHaveText('Loaded: Browser library 2, version 2.')
  await expect(page.getByTestId('codes-errors').locator('li')).toHaveText(['S10: KB: not in the MTM-2 library Browser library 2 2'])
  await page.getByLabel(english.note).fill('After the new library')
  await page.getByRole('button', { name: english.saveN(3) }).click()
  await expect(page.getByTestId('editor-errors').locator('li')).toHaveText(['S10: KB: not in the MTM-2 library Browser library 2 2'])
  const versions = await (await page.request.get('/api/products/recoded-tee/versions')).json()
  expect(versions.map((row: { version: number }) => row.version)).toEqual([2, 1])
})

// The product is built at desktop width, where the grid draws every column to type into; the page is then narrowed
// to 390 px and must still fit, with the editor's libraries and pace level, and the math view, open.
test('at phone width, in Spanish, the libraries, the pace level and a coded step\'s math fit without sideways scroll', async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem('language', 'es'))
  await newProduct(page, spanish, 'Camisa con códigos')
  await page.getByLabel(spanish.load).setInputFiles(library('MTM-MEK', 'Biblioteca del navegador con un nombre largo', '1', { KA: 5.6, KB: 299.8 }))
  await expect(page.getByTestId('library-message')).toHaveText('Cargada: Biblioteca del navegador con un nombre largo, versión 1.')
  await pick(page, 'S10', 'method', 'MTM-MEK', 'MTM-MEK')
  await type(page, 'S10', 'codes', '2×KA KB')
  await expect(cell(page, 'S10', 'basic')).toHaveText('0,1866')
  const sideways = () => page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
  await page.setViewportSize({ width: 390, height: 900 })
  expect(await sideways()).toBeLessThanOrEqual(0)

  await page.setViewportSize({ width: 1280, height: 800 })
  await page.getByLabel(spanish.note).fill('Con códigos')
  await page.getByRole('button', { name: spanish.saveN(2) }).click()
  await expect(page.getByTestId('shown-version').getByRole('heading', { name: 'Versión 2', exact: true })).toBeVisible()
  await page.setViewportSize({ width: 390, height: 900 })
  await page.getByRole('button', { name: spanish.math }).click()
  await expect(formulas(page, 'S10').nth(0)).toContainText('Suma de TMU = (((2) × (TMU, KA)) + (TMU, KB))')
  await expect(formulas(page, 'S10').nth(2)).toContainText('= ((311) × (0,0006)) = 0,1866')
  expect(await sideways()).toBeLessThanOrEqual(0)
})
