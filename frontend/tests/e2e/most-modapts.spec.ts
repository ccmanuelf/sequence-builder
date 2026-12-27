import type { Locator, Page } from '@playwright/test'
import { expect, test } from '@playwright/test'

// SPEC S3 and AC3 through the real wiring, for BasicMOST and MODAPTS: a BasicMOST library (its index scale and its
// sequence models) and a MODAPTS chart are loaded on the page and stored by the backend; a BasicMOST step takes its row
// of parameter letters and index values in the grid, and a MODAPTS step its codes; the backend works out their figures
// at the pace level, refuses an index off the library's scale, naming it, and works both steps out again when the
// version is saved. The
// figures are KT-08 and KT-15 (backend/tests/test_most_api.py, worked from the formula, with its sources in
// backend/app/basic_most.py and backend/app/modapts.py): A1 B0 G1 A16 B6 P1 A16 is 41 × 10 = 410 TMU, 0.246 min at
// MTM100; M3G1M2P2A4 is 12 MOD, 43 TMU, 0.0258 min at MTM100. The scale, the models and the chart are fixtures for the
// arithmetic, made up for these tests (the scale is the index values the row uses); the app ships no time-system table. The two tests run in order and each loads its own
// library and chart, since the newest one for a system is the one its codes are looked up in.

function file(name: string, body: object) {
  return { name: `${name}.json`, mimeType: 'application/json', buffer: Buffer.from(JSON.stringify(body)) }
}

function models(name: string) {
  return file(name, {
    system: 'BasicMOST',
    name,
    version: '1',
    source: 'Made up for the browser tests',
    licence_holder: 'Nobody: test values',
    index_scale: [0, 1, 6, 16],
    models: [{ name: 'Test general move', letters: ['A', 'B', 'G', 'A', 'B', 'P', 'A'] }],
  })
}

function chart(name: string) {
  return file(name, {
    system: 'MODAPTS',
    name,
    version: '1',
    source: 'Made up for the browser tests',
    licence_holder: 'Nobody: test values',
    codes: ['M3', 'G1', 'M2', 'P2', 'A4'].map(code => ({ code, description: `Test code ${code}` })),
  })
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
  add: string
  load: string
  note: string
  saveN: (n: number) => string
  math: string
  loaded: (name: string) => string
  assembly: string
  manual: string
}

const english: Words = {
  name: 'Product name',
  phase: 'First phase',
  first: 'First step',
  machine: 'Machine',
  basic: 'Basic minutes',
  save1: 'Save version 1',
  edit: 'Edit steps',
  add: 'Add a step',
  load: 'Load a library file',
  note: 'What changed, and why',
  saveN: n => `Save as version ${n}`,
  math: 'See the math',
  loaded: name => `Loaded: ${name}, version 1.`,
  assembly: 'Assembly',
  manual: 'Manual',
}

const spanish: Words = {
  name: 'Nombre del producto',
  phase: 'Primera fase',
  first: 'Primer paso',
  machine: 'Máquina',
  basic: 'Minutos básicos',
  save1: 'Guardar versión 1',
  edit: 'Editar pasos',
  add: 'Agregar un paso',
  load: 'Cargar un archivo de biblioteca',
  note: 'Qué cambió y por qué',
  saveN: n => `Guardar como versión ${n}`,
  math: 'Ver el cálculo',
  loaded: name => `Cargada: ${name}, versión 1.`,
  assembly: 'Ensamble',
  manual: 'Manual',
}

// A product whose step S10 is timed by BasicMOST and S20, added, by MODAPTS, its editor still open.
async function twoCodedSteps(page: Page, w: Words, name: string, libraries: string) {
  await page.goto('/#products')
  await page.getByLabel(w.name).fill(name)
  await page.getByLabel(w.phase).selectOption('assembly')
  await page.getByLabel(w.first).fill('Place label')
  await page.getByRole('button', { name: w.machine, exact: true }).click()
  await page.getByLabel(w.basic).fill('0.5')
  await page.getByRole('button', { name: w.save1 }).click()
  await expect(page.getByTestId('product-heading')).toHaveText(name)
  await page.getByRole('button', { name: w.edit }).click()

  await page.getByLabel(w.load).setInputFiles(models(`${libraries} models`))
  await expect(page.getByTestId('library-message')).toHaveText(w.loaded(`${libraries} models`))
  // The message shows before the panel re-enables its file input, so wait for the input before the second file.
  await expect(page.getByTestId('library-file')).toBeEnabled()
  await page.getByLabel(w.load).setInputFiles(chart(`${libraries} chart`))
  await expect(page.getByTestId('library-message')).toHaveText(w.loaded(`${libraries} chart`))

  await pick(page, 'S10', 'method', 'BasicMOST', 'BasicMOST')
  await type(page, 'S10', 'codes', 'A1 B0 G1 A16 B6 P1 A16')
  await page.getByRole('button', { name: w.add }).click()
  await expect(cell(page, 'S20', 'op_id')).toHaveText('S20')
  await type(page, 'S20', 'operation', 'Fold label')
  await pick(page, 'S20', 'phase', 'assembly', w.assembly)
  await pick(page, 'S20', 'kind', 'manual', w.manual)
  await pick(page, 'S20', 'method', 'MODAPTS', 'MODAPTS')
  await type(page, 'S20', 'codes', 'M3G1M2P2A4')
}

const formulas = (page: Page, step: string) => page.getByTestId('math-view').locator(`[data-step="${step}"] [data-testid="formula"]`)

test('a BasicMOST and a MODAPTS step take their minutes from their codes, refuse an off-scale index, and save', async ({ page }) => {
  await twoCodedSteps(page, english, 'Most tee', 'Browser test')
  await expect(page.getByTestId('library-list').locator('tbody tr').filter({ hasText: 'Browser test models' }).locator('td'))
    .toHaveText(['Browser test models', '1', 'BasicMOST', '1', 'Made up for the browser tests', 'In use'])
  await expect(cell(page, 'S10', 'tmu')).toHaveText('410')
  await expect(cell(page, 'S10', 'basic')).toHaveText('0.246')
  await expect(cell(page, 'S20', 'tmu')).toHaveText('12 MOD')
  await expect(cell(page, 'S20', 'basic')).toHaveText('0.0258')

  // An index off the library's scale is refused and named, and the step shows no minutes.
  await type(page, 'S10', 'codes', 'A1 B0 G1 A11 B6 P1 A16')
  await expect(page.getByTestId('codes-errors').locator('li')).toHaveText(['S10: A11: the index 11 is not on the '
    + 'index scale of the BasicMOST library Browser test models 1 (0, 1, 6, 16)'])
  await expect(cell(page, 'S10', 'basic')).toHaveText('')
  await type(page, 'S10', 'codes', 'A1 B0 G1 A16 B6 P1 A16')
  await expect(page.getByTestId('codes-errors').locator('li')).toHaveCount(0)

  await page.getByLabel(english.note).fill('BasicMOST and MODAPTS')
  await page.getByRole('button', { name: english.saveN(2) }).click()
  await expect(page.getByTestId('shown-version').getByRole('heading', { name: 'Version 2', exact: true })).toBeVisible()

  // The stored file holds the backend's figures for the codes.
  const stored = await (await page.request.get('/api/products/most-tee/versions/2')).json()
  expect(stored.operations[0]).toMatchObject({ method: 'BasicMOST', codes: 'A1 B0 G1 A16 B6 P1 A16', library: { name: 'Browser test models', version: '1' }, tmu: 410, basic_time_min: 0.246, checked: true, source: 'table' })
  expect(stored.operations[1]).toMatchObject({ method: 'MODAPTS', codes: 'M3G1M2P2A4', library: { name: 'Browser test chart', version: '1' }, tmu: 43, basic_time_min: 0.0258, checked: true, source: 'table' })

  await page.getByRole('button', { name: english.math }).click()
  await expect(page.getByTestId('math-view').locator('[data-step="S10"] [data-testid="most-model"]')).toHaveText('The row\'s letters fit the model Test general move.')
  await expect(formulas(page, 'S10').nth(0)).toContainText('= ((1) + (0) + (1) + (16) + (6) + (1) + (16)) = 41')
  await expect(formulas(page, 'S10').nth(1)).toContainText('= ((41) × (10)) = 410')
  await expect(formulas(page, 'S10').nth(3)).toContainText('= ((410) × (0.0006)) = 0.246')
  await expect(formulas(page, 'S20').nth(1)).toContainText('= ((12) × (0.129)) = 1.548')
  await expect(formulas(page, 'S20').nth(2)).toContainText('= ((12) × ((0.129) ÷ (0.036))) = 43')
  await expect(formulas(page, 'S20').nth(4)).toContainText('= ((43) × (0.0006)) = 0.0258')
})

// The product is built at desktop width, where the grid draws every column to type into; the page is then narrowed
// to 390 px and must still fit, with the libraries open in the editor and the math view open after the save.
test('at phone width, in Spanish, both steps and their math fit without sideways scroll', async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem('language', 'es'))
  await twoCodedSteps(page, spanish, 'Camisa MOST', 'Biblioteca del navegador con un nombre largo')
  await expect(cell(page, 'S10', 'basic')).toHaveText('0,246')
  await expect(cell(page, 'S20', 'tmu')).toHaveText('12 MOD')
  await expect(cell(page, 'S20', 'basic')).toHaveText('0,0258')
  const sideways = () => page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
  await page.setViewportSize({ width: 390, height: 900 })
  expect(await sideways()).toBeLessThanOrEqual(0)

  await page.setViewportSize({ width: 1280, height: 800 })
  await page.getByLabel(spanish.note).fill('BasicMOST y MODAPTS')
  await page.getByRole('button', { name: spanish.saveN(2) }).click()
  await expect(page.getByTestId('shown-version').getByRole('heading', { name: 'Versión 2', exact: true })).toBeVisible()
  await page.setViewportSize({ width: 390, height: 900 })
  await page.getByRole('button', { name: spanish.math }).click()
  await expect(formulas(page, 'S10').nth(0)).toContainText('Suma de índices = ((Índice, A) + (Índice, B)')
  await expect(formulas(page, 'S20').nth(2)).toContainText('= ((12) × ((0,129) ÷ (0,036))) = 43')
  expect(await sideways()).toBeLessThanOrEqual(0)
})
