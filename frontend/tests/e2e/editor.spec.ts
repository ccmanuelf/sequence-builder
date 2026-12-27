import type { Locator, Page } from '@playwright/test'
import { readFile } from 'node:fs/promises'
import { expect, test } from '@playwright/test'
import { wideElements } from './helpers'

// The step editor through the real wiring: the page, the grid, the API, the format v1 reader and SQLite. Each test
// makes its own product, so the tests don't depend on each other.

async function newProduct(page: Page, name: string) {
  await page.goto('/#products')
  await page.getByLabel('Product name').fill(name)
  await page.getByLabel('First phase').selectOption('assembly')
  await page.getByLabel('First step').fill('Join shoulders')
  await page.getByRole('button', { name: 'Machine', exact: true }).click()
  await page.getByLabel('Basic minutes').fill('0.25')
  await page.getByRole('button', { name: 'Save version 1' }).click()
  await expect(page.getByTestId('product-heading')).toHaveText(name)
}

function cell(page: Page, opId: string, col: string): Locator {
  return page.getByTestId('step-grid').locator(`[row-id="${opId}"] [col-id="${col}"]`)
}

// One click opens a cell's editor (grid-theme.js); Enter ends it. Minutes show in the page's language, so a typed
// "0,4" shows as "0.4" in English: `shown` is the text the cell then shows.
async function type(page: Page, opId: string, col: string, text: string, shown = text) {
  await cell(page, opId, col).click()
  const input = cell(page, opId, col).locator('input')
  await input.fill(text)
  await input.press('Enter')
  await expect(cell(page, opId, col)).toHaveText(shown)
}

// Picking an option ends the edit.
async function pick(page: Page, opId: string, col: string, value: string, shown: string) {
  await cell(page, opId, col).click()
  await cell(page, opId, col).locator('select').selectOption(value)
  await expect(cell(page, opId, col)).toHaveText(shown)
}

async function addStep(page: Page, opId: string, operation: string, predecessors: string, minutes: string, shown = minutes) {
  await page.getByRole('button', { name: 'Add a step' }).click()
  await expect(cell(page, opId, 'op_id')).toHaveText(opId)
  await type(page, opId, 'operation', operation)
  await pick(page, opId, 'phase', 'hemming', 'Hemming')
  await pick(page, opId, 'kind', 'manual', 'Manual')
  await type(page, opId, 'predecessors', predecessors)
  await type(page, opId, 'basic', minutes, shown)
}

// The rows as the grid shows them, top to bottom: the grid lays rows out by their row index, not their place in the
// page's markup.
function shownOrder(page: Page) {
  return page.getByTestId('step-grid').locator('[row-id]').evaluateAll(rows => rows
    .sort((a, b) => Number(a.getAttribute('row-index')) - Number(b.getAttribute('row-index')))
    .map(row => [row.getAttribute('row-id'), row.querySelector('[col-id="step"]')?.textContent ?? '']))
}

async function save(page: Page, note: string, n: number) {
  await page.getByLabel('What changed, and why').fill(note)
  await page.getByRole('button', { name: `Save as version ${n}` }).click()
}

test('steps added with predecessors and reordered save as version 2, and version 1 stays as it was', async ({ page }) => {
  await newProduct(page, 'Editor tee')
  await page.getByRole('button', { name: 'Edit steps' }).click()
  await addStep(page, 'S20', 'Hem bottom', 'S10', '0.3')
  await addStep(page, 'S30', 'Set sleeves', 'S10', '0,4', '0.4')
  // The step just added is selected; moving it up renumbers the steps and keeps every id.
  await page.getByRole('button', { name: 'Move up' }).click()
  await expect.poll(() => shownOrder(page)).toEqual([['S10', '10'], ['S30', '20'], ['S20', '30']])
  await save(page, 'Hem and sleeves added', 2)

  const shown = page.getByTestId('shown-version')
  await expect(shown.getByRole('heading', { name: 'Version 2', exact: true })).toBeVisible()
  await expect(page.getByTestId('based-on')).toHaveText('Based on version 1')
  await expect(page.getByTestId('version-note')).toHaveText('Hem and sleeves added')
  const rows = page.getByTestId('step-table').locator('tbody tr')
  await expect(rows).toHaveCount(3)
  await expect(rows.nth(0)).toContainText('Join shoulders')
  await expect(rows.nth(1)).toContainText('Set sleeves')
  await expect(rows.nth(1)).toContainText('0.4')
  await expect(rows.nth(2)).toContainText('Hem bottom')

  // The same answer straight from the API, so the page is not showing something only it remembers.
  const saved = await (await page.request.get('/api/products/editor-tee/versions/2')).json()
  expect(saved.sequence.based_on_version).toBe(1)
  expect(saved.phases.map((phase: { key: string }) => phase.key)).toEqual(['assembly', 'hemming'])
  expect(saved.operations.map((op: { op_id: string, step: number, predecessors: string[], basic_time_min: number }) =>
    [op.op_id, op.step, op.predecessors, op.basic_time_min]))
    .toEqual([['S10', 10, [], 0.25], ['S30', 20, ['S10'], 0.4], ['S20', 30, ['S10'], 0.3]])
  const first = await (await page.request.get('/api/products/editor-tee/versions/1')).json()
  expect(first.operations.map((op: { op_id: string }) => op.op_id)).toEqual(['S10'])
})

test('a predecessor loop is refused with the reader\'s message, naming the step, and nothing is saved', async ({ page }) => {
  await newProduct(page, 'Loop tee')
  await page.getByRole('button', { name: 'Edit steps' }).click()
  await addStep(page, 'S20', 'Hem bottom', 'S10', '0.3')
  await type(page, 'S10', 'predecessors', 'S20')
  await save(page, 'A loop', 2)

  await expect(page.getByTestId('editor-errors')).toContainText('Version 2 was not saved.')
  await expect(page.getByTestId('editor-errors').getByRole('listitem'))
    .toHaveText(['S10: predecessors form a loop (S10 -> S20 -> S10)'])
  // The editor stays open with the steps as they were typed, so the loop can be fixed.
  await expect(cell(page, 'S10', 'predecessors')).toHaveText('S20')
  const versions = await (await page.request.get('/api/products/loop-tee/versions')).json()
  expect(versions).toHaveLength(1)
})

test('a blank number is sent as blank and refused, naming the step; it is never read as 0', async ({ page }) => {
  await newProduct(page, 'Blank tee')
  await page.getByRole('button', { name: 'Edit steps' }).click()
  await cell(page, 'S10', 'basic').click()
  await cell(page, 'S10', 'basic').locator('input').fill('')
  await cell(page, 'S10', 'basic').locator('input').press('Enter')
  await save(page, 'Minutes cleared', 2)
  await expect(page.getByTestId('editor-errors').getByRole('listitem'))
    .toHaveText(['S10: basic_time_min: \'\' is not of type \'number\''])
  const versions = await (await page.request.get('/api/products/blank-tee/versions')).json()
  expect(versions).toHaveLength(1)
})

// A click on a cell that is not edited (the id) selects its row.
async function select(page: Page, opId: string) {
  await cell(page, opId, 'op_id').click()
  await expect(page.getByTestId('step-grid').locator(`[row-id="${opId}"]`)).toHaveClass(/ag-row-selected/)
}

test('a step removed and one moved down save as version 2, renumbered, every id kept', async ({ page }) => {
  await newProduct(page, 'Remove tee')
  await page.getByRole('button', { name: 'Edit steps' }).click()
  await addStep(page, 'S20', 'Hem bottom', 'S10', '0.3')
  await addStep(page, 'S30', 'Set sleeves', 'S10', '0.4')
  await save(page, 'Three steps', 2)
  await expect(page.getByTestId('shown-version').getByRole('heading', { name: 'Version 2', exact: true })).toBeVisible()

  await page.getByRole('button', { name: 'Edit steps' }).click()
  await select(page, 'S20')
  await page.getByRole('button', { name: 'Remove step' }).click()
  await expect(cell(page, 'S20', 'op_id')).toHaveCount(0)
  await select(page, 'S10')
  await page.getByRole('button', { name: 'Move down' }).click()
  await expect.poll(() => shownOrder(page)).toEqual([['S30', '10'], ['S10', '20']])
  // A step added after the removal does not take the removed step's id.
  await page.getByRole('button', { name: 'Add a step' }).click()
  await expect(cell(page, 'S40', 'op_id')).toHaveText('S40')
  await select(page, 'S40')
  await page.getByRole('button', { name: 'Remove step' }).click()
  await save(page, 'Hem out, sleeves first', 3)

  await expect(page.getByTestId('shown-version').getByRole('heading', { name: 'Version 3', exact: true })).toBeVisible()
  const saved = await (await page.request.get('/api/products/remove-tee/versions/3')).json()
  expect(saved.sequence.based_on_version).toBe(2)
  expect(saved.operations.map((op: { op_id: string, step: number, operation: string, basic_time_min: number }) =>
    [op.op_id, op.step, op.operation, op.basic_time_min]))
    .toEqual([['S30', 10, 'Set sleeves', 0.4], ['S10', 20, 'Join shoulders', 0.25]])
})

test('a cancel saves nothing and shows the version as it was', async ({ page }) => {
  await newProduct(page, 'Cancel tee')
  await page.getByRole('button', { name: 'Edit steps' }).click()
  await addStep(page, 'S20', 'Hem bottom', 'S10', '0.3')
  await type(page, 'S10', 'operation', 'Join shoulders twice')
  await page.getByRole('button', { name: 'Cancel' }).click()

  await expect(page.getByTestId('step-editor')).toHaveCount(0)
  const rows = page.getByTestId('step-table').locator('tbody tr')
  await expect(rows).toHaveCount(1)
  await expect(rows.nth(0)).toContainText('Join shoulders')
  await expect(rows.nth(0)).not.toContainText('twice')
  const versions = await (await page.request.get('/api/products/cancel-tee/versions')).json()
  expect(versions).toHaveLength(1)
})

test('a comma before exactly three digits is refused on the page, naming the step, and nothing is sent', async ({ page }) => {
  await newProduct(page, 'Comma tee')
  await page.getByRole('button', { name: 'Edit steps' }).click()
  await type(page, 'S10', 'basic', '1,000')
  await save(page, 'Ambiguous', 2)
  await expect(page.getByTestId('editor-errors')).toContainText('Version 2 was not saved:')
  await expect(page.getByTestId('editor-errors').getByRole('listitem'))
    .toHaveText(['S10: "1,000" could be thousands or a decimal. Type it with a point for a decimal, or with no comma for thousands.'])
  const versions = await (await page.request.get('/api/products/comma-tee/versions')).json()
  expect(versions).toHaveLength(1)
})

test('in Spanish the editor shows minutes with a decimal comma, as the table does', async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem('language', 'es'))
  await page.goto('/#products')
  await page.getByLabel('Nombre del producto').fill('Camisa coma')
  await page.getByLabel('Primera fase').selectOption('assembly')
  await page.getByLabel('Primer paso').fill('Unir hombros')
  await page.getByRole('button', { name: 'Máquina', exact: true }).click()
  await page.getByLabel('Minutos básicos').fill('0.25')
  await page.getByRole('button', { name: 'Guardar versión 1' }).click()
  await expect(page.getByTestId('step-table').locator('tbody tr').nth(0)).toContainText('0,25')
  await page.getByRole('button', { name: 'Editar pasos' }).click()
  await expect(cell(page, 'S10', 'basic')).toHaveText('0,25')
  await page.getByRole('button', { name: 'Agregar un paso' }).click()
  await type(page, 'S20', 'basic', '0.5', '0,5')
})

test('a version downloads as its sequence file, exactly the stored text', async ({ page }) => {
  await newProduct(page, 'Download tee')
  const download = page.waitForEvent('download')
  await page.getByRole('link', { name: 'Download version 1' }).click()
  const file = await download
  expect(file.suggestedFilename()).toBe('download-tee-v1.json')
  const text = await readFile(await file.path(), 'utf-8')
  expect(text).toBe(await (await page.request.get('/api/products/download-tee/versions/1')).text())
  expect(JSON.parse(text).operations[0].operation).toBe('Join shoulders')
})

test.describe('at phone width', () => {
  test.use({ viewport: { width: 390, height: 900 } })

  test('the editor does not scroll the page sideways, in Spanish', async ({ page }) => {
    await page.addInitScript(() => localStorage.setItem('language', 'es'))
    await page.goto('/#products')
    await page.getByLabel('Nombre del producto').fill('Camisa con editor de pasos')
    await page.getByLabel('Primera fase').selectOption('assembly')
    await page.getByLabel('Primer paso').fill('Unir hombros con costura de seguridad')
    await page.getByRole('button', { name: 'Máquina', exact: true }).click()
    await page.getByLabel('Minutos básicos').fill('0.35')
    await page.getByRole('button', { name: 'Guardar versión 1' }).click()
    await page.getByRole('button', { name: 'Editar pasos' }).click()
    await page.getByRole('button', { name: 'Agregar un paso' }).click()
    await expect(cell(page, 'S20', 'op_id')).toHaveText('S20')
    const sideways = () => page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
    expect(await sideways(), JSON.stringify(await wideElements(page))).toBeLessThanOrEqual(0)
  })
})
