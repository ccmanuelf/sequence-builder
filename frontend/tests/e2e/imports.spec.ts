import type { Locator, Page } from '@playwright/test'
import { fileURLToPath } from 'node:url'
import { expect, test } from '@playwright/test'
import { wideElements } from './helpers'

// Calculator imports and the material list through the real wiring: the page, the grid, the API and SQLite (SPEC S7).
// The hand-off files are the calculators' own examples, the same bytes the backend's tests read
// (backend/tests/fixtures/handoff/SOURCES.txt names where each comes from).

const fixture = (name: string) => fileURLToPath(new URL(`../../../backend/tests/fixtures/handoff/${name}.json`, import.meta.url))

async function newProduct(page: Page, name: string) {
  await page.goto('/#products')
  await page.getByLabel('Product name').fill(name)
  await page.getByLabel('First phase').selectOption('assembly')
  await page.getByLabel('First step').fill('Join shoulders')
  await page.getByRole('button', { name: 'Machine', exact: true }).click()
  await page.getByLabel('Basic minutes').fill('0.25')
  await page.getByRole('button', { name: 'Save version 1' }).click()
  await expect(page.getByTestId('product-heading')).toHaveText(name)
  await page.getByRole('button', { name: 'Edit steps' }).click()
}

function cell(page: Page, opId: string, col: string): Locator {
  return page.getByTestId('step-grid').locator(`[row-id="${opId}"] [col-id="${col}"]`)
}

const panel = (page: Page) => page.getByTestId('import-panel')

async function importEmbroidery(page: Page) {
  await panel(page).getByLabel('Hand-off file (JSON)').setInputFiles(fixture('embroidery-calculator'))
  await expect(panel(page).getByTestId('import-summary')).toHaveText(
    'embroidery-calculator 0.1.0, order Example order 1 (1500 pieces): 2 work lines, 4 material lines.')
  await panel(page).getByLabel('Where Embroider lands').selectOption('new')
  await panel(page).getByLabel('Kind of step for Embroider').selectOption('machine_held')
  await panel(page).getByLabel('Where Tend heads lands').selectOption('new')
  await panel(page).getByLabel('Kind of step for Tend heads').selectOption('manual')
  await panel(page).getByLabel('Every material line belongs to').selectOption('new:1')
  await panel(page).getByRole('button', { name: 'Import and save version 2' }).click()
  await expect(page.getByTestId('shown-version').getByRole('heading', { name: 'Version 2', exact: true })).toBeVisible()
}

test('an embroidery file lands as an embroidery step and its material lines, saved as the next version', async ({ page }) => {
  await newProduct(page, 'Embroidered import tee')
  await importEmbroidery(page)
  await expect(page.getByTestId('version-note')).toHaveText('Imported from embroidery-calculator 0.1.0')
  const list = page.getByTestId('material-list')
  await expect(list.locator('tbody tr')).toHaveCount(4)
  await expect(list.locator('[data-material="Bobbin thread (Type L)"] td').nth(1)).toHaveText('0.00214289318843701')
  await expect(list.locator('[data-material="Bobbin thread (Type L)"] td').nth(3)).toHaveText('S20')

  // The math view takes the step's minutes from the calculator, by name and version.
  await page.getByTestId('math-button').click()
  await expect(page.getByTestId('math-view').locator('[data-step="S20"] [data-testid="calculator-note"]'))
    .toHaveText('Basic minutes 2.2777777777777777, taken from embroidery-calculator 0.1.0: imported, not worked out here.')

  // In the editor the step shows its calculator, and its minutes open no editor; the backend refuses them too.
  await page.getByRole('button', { name: 'Edit steps' }).click()
  await expect(cell(page, 'S20', 'method')).toHaveText('Calculator: embroidery-calculator 0.1.0')
  await cell(page, 'S20', 'basic').click()
  await expect(cell(page, 'S20', 'basic').locator('input')).toHaveCount(0)
  const file = await (await page.request.get('/api/products/embroidered-import-tee/versions/2')).json()
  const { version: _v, based_on_version: _b, ...sequence } = file.sequence
  file.operations[1].basic_time_min = 2
  const refused = await page.request.post('/api/products/embroidered-import-tee/versions', {
    data: { based_on_version: 2, content: { sequence, settings: file.settings, phases: file.phases, operations: file.operations } },
  })
  expect(refused.status()).toBe(422)
})

test('a file with a rate is refused by name, and nothing is saved', async ({ page }) => {
  await newProduct(page, 'Refused import tee')
  await panel(page).getByLabel('Hand-off file (JSON)').setInputFiles({
    name: 'handoff.json',
    mimeType: 'application/json',
    buffer: Buffer.from(JSON.stringify({ calculator: 'embroidery-calculator', format_version: 1, rate: 12 })),
  })
  await expect(panel(page).getByTestId('import-errors')).toContainText('rate: a hand-off file carries minutes and quantities only, never a rate or a cost')
  await expect(panel(page).getByRole('button', { name: /Import and save/ })).toHaveCount(0)
  const versions = await (await page.request.get('/api/products/refused-import-tee/versions')).json()
  expect(versions).toHaveLength(1)
})

test.describe('at phone width', () => {
  test.use({ viewport: { width: 390, height: 900 } })

  test('the import and the material list do not scroll the page sideways, in Spanish', async ({ page }) => {
    await page.addInitScript(() => localStorage.setItem('language', 'es'))
    await page.goto('/#products')
    await page.getByLabel('Nombre del producto').fill('Camisa importada de bordado')
    await page.getByLabel('Primera fase').selectOption('assembly')
    await page.getByLabel('Primer paso').fill('Unir hombros')
    await page.getByRole('button', { name: 'Máquina', exact: true }).click()
    await page.getByLabel('Minutos básicos').fill('0.25')
    await page.getByRole('button', { name: 'Guardar versión 1' }).click()
    await page.getByRole('button', { name: 'Editar pasos' }).click()
    await panel(page).getByLabel('Archivo de traspaso (JSON)').setInputFiles(fixture('panel-harness-calculator'))
    await expect(panel(page).getByTestId('import-summary')).toBeVisible()
    const sideways = () => page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
    expect(await sideways(), JSON.stringify(await wideElements(page))).toBeLessThanOrEqual(0)

    await panel(page).getByLabel('Cada línea de trabajo queda como').selectOption('new')
    await panel(page).getByLabel('Tipo de cada paso nuevo').selectOption('manual')
    await panel(page).getByLabel('Cada línea de material pertenece a').selectOption('none')
    await panel(page).getByRole('button', { name: 'Importar y guardar la versión 2' }).click()
    await expect(page.getByTestId('material-list')).toBeVisible()
    expect(await sideways(), JSON.stringify(await wideElements(page))).toBeLessThanOrEqual(0)
  })
})
