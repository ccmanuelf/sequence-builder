import type { Locator, Page } from '@playwright/test'
import { expect, test } from '@playwright/test'

// SPEC S3 and Expectations through the real wiring: a GSD step takes sewing codes, its RPM, stitch density and
// length unit in the grid; the backend works out each burst by the GSD sewing formula (backend/app/gsd.py) at the
// speed term picked beside the pace level, refuses a sewing code with no length unit, naming the step, and works the
// step out again when the version is saved. The figures are K1 and K3 (backend/tests/test_gsd_api.py, worked from the
// formula, with its sources in backend/app/gsd.py): S4MA, 15 st/in, 2000 RPM is 77.6 TMU (0.04656 min) banded by RPM
// and 77 TMU (0.0462 min) with the high-speed factor, whose rate of feed, 338.67 cm per minute, is not above 445; 617
// (2000 RPM read as 200) must not appear. S13.5LC, 12 st/in, 4250 RPM is 111.78 TMU with the high-speed factor. The
// tests need no library: sewing codes alone are worked out by the formula.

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
  speed: string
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
  speed: 'Speed term',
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
  speed: 'Término de velocidad',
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

async function gsdStep(page: Page, codes: string, rpm: string, density: string) {
  await pick(page, 'S10', 'method', 'GSD', 'GSD')
  await type(page, 'S10', 'codes', codes)
  await type(page, 'S10', 'rpm', rpm)
  await type(page, 'S10', 'density', density)
}

test('a GSD step takes its minutes from its sewing codes at the speed term picked, and saves with them', async ({ page }) => {
  await newProduct(page, english, 'Sewn tee')
  await gsdStep(page, 'S4MA', '2000', '15')
  // The unit has no default: until it is picked the code is refused, naming the step, and the step has no minutes.
  await expect(page.getByTestId('codes-errors').locator('li'))
    .toHaveText(['S10: a sewing code needs the step\'s length unit: stitches per inch with inches (in), or stitches per cm with cm'])
  await expect(cell(page, 'S10', 'basic')).toHaveText('')
  await pick(page, 'S10', 'lengthUnit', 'in', 'Per inch, inches')
  await expect(page.getByTestId('codes-errors').locator('li')).toHaveCount(0)
  await expect(cell(page, 'S10', 'tmu')).toHaveText('77.6')
  await expect(cell(page, 'S10', 'basic')).toHaveText('0.04656')

  await page.getByLabel(english.speed).selectOption('high_speed_factor')
  await expect(cell(page, 'S10', 'tmu')).toHaveText('77')
  await expect(cell(page, 'S10', 'basic')).toHaveText('0.0462')
  await page.getByLabel(english.note).fill('Sewn with the high-speed factor')
  await page.getByRole('button', { name: english.saveN(2) }).click()
  await expect(page.getByTestId('shown-version').getByRole('heading', { name: 'Version 2', exact: true })).toBeVisible()
  await expect(page.getByTestId('step-table').locator('[data-op="S10"] td').nth(4)).toHaveText('0.0462')

  // The stored file holds the speed term, the sewing inputs and the backend's figures.
  const file = await (await page.request.get('/api/products/sewn-tee/versions/2')).json()
  expect(file.settings.speed_term).toBe('high_speed_factor')
  expect(file.operations[0]).toMatchObject({ method: 'GSD', codes: 'S4MA', sewing: { rpm: 2000, stitches_per_length: 15, length_unit: 'in' }, tmu: 77, basic_time_min: 0.0462, checked: true, source: 'table' })
  expect(file.operations[0]).not.toHaveProperty('library')

  await page.getByRole('button', { name: english.math }).click()
  const step = page.getByTestId('math-view').locator('[data-step="S10"]')
  await expect(step.getByTestId('codes-note')).toHaveText('GSD codes S4MA, at MTM100 (100,000 TMU per hour).')
  await expect(step.getByTestId('speed-note')).toHaveText('The rate of feed, 338.66667 cm per minute, is not above 445, so the speed term is 1.')
  await expect(formulas(page, 'S10').nth(0)).toContainText('MST = ((Stitch density) ÷ ((RPM) × (0.0006)))')
  await expect(formulas(page, 'S10').nth(0)).toContainText('= ((15) ÷ ((2000) × (0.0006))) = 12.5')
  await expect(step).not.toContainText('617')

  // The speed term back to banded by RPM, with nothing else changed, saves version 3 with the step worked out again.
  await page.getByRole('button', { name: english.edit }).click()
  await page.getByLabel(english.speed).selectOption('banded_rpm')
  await page.getByLabel(english.note).fill('Banded by RPM')
  await page.getByRole('button', { name: english.saveN(3) }).click()
  await expect(page.getByTestId('shown-version').getByRole('heading', { name: 'Version 3', exact: true })).toBeVisible()
  await expect(page.getByTestId('step-table').locator('[data-op="S10"] td').nth(4)).toHaveText('0.04656')
  // The math view stays open across the edit and the save, now showing version 3.
  await expect(page.getByTestId('math-button')).toHaveAttribute('aria-pressed', 'true')
  await expect(page.getByTestId('math-view').locator('[data-step="S10"]').getByTestId('speed-note'))
    .toHaveText('2000 RPM is below 3000 RPM: speed term 1.01, banded by RPM.')
})

// The product is built at desktop width, where the grid draws every column to type into; the page is then narrowed
// to 390 px and must still fit, with the speed term and a GSD step's math open.
test('at phone width, in Spanish, the speed term and a GSD step\'s math fit without sideways scroll', async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem('language', 'es'))
  await newProduct(page, spanish, 'Camisa cosida')
  await gsdStep(page, 'S13.5LC', '4250', '12')
  await pick(page, 'S10', 'lengthUnit', 'in', 'Por pulgada, pulgadas')
  await page.getByLabel(spanish.speed).selectOption('high_speed_factor')
  await expect(cell(page, 'S10', 'tmu')).toHaveText('111,78')
  const sideways = () => page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
  await page.setViewportSize({ width: 390, height: 900 })
  expect(await sideways()).toBeLessThanOrEqual(0)

  await page.setViewportSize({ width: 1280, height: 800 })
  await page.getByLabel(spanish.note).fill('Con factor de alta velocidad')
  await page.getByRole('button', { name: spanish.saveN(2) }).click()
  await expect(page.getByTestId('shown-version').getByRole('heading', { name: 'Versión 2', exact: true })).toBeVisible()
  await page.setViewportSize({ width: 390, height: 900 })
  await page.getByRole('button', { name: spanish.math }).click()
  const step = page.getByTestId('math-view').locator('[data-step="S10"]')
  await expect(formulas(page, 'S10').nth(4)).toContainText('Término de velocidad = (((((4,5) − (MST por cm)) × ((4,5) − (MST por cm))) ÷ (100)) + (1))')
  await expect(step.getByTestId('inexact-note')).toHaveText('Algunas cifras aquí tienen un decimal que nunca termina; cada una se muestra redondeada desde su valor exacto, con la mitad hacia arriba: los minutos a 5 decimales, los TMU a 2 y las demás cifras a 5.')
  expect(await sideways()).toBeLessThanOrEqual(0)
})
