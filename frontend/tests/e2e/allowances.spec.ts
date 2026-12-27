import type { Locator, Page } from '@playwright/test'
import { expect, test } from '@playwright/test'

// SPEC AC4 through the real wiring: the allowances are changed on the product's screen and saved as the next
// version; the backend works out allowed minutes from the stored basic minutes and settings, and the page shows its
// figures in the table and in the math view. The figures checked are the SPEC's known answers: 0.50 basic on a
// machine step at 15% + 5% gives 0.6; 0.20 basic manual at 15% gives 0.23 (the owner's decision, Dec 25). Each
// test makes its own product.

interface Words {
  name: string
  phase: string
  first: string
  machine: string
  manual: string
  basic: string
  save1: string
  edit: string
  add: string
  personalFatigue: string
  machineDelay: string
  note: string
  saveN: (n: number) => string
  math: string
  version: (n: number) => string
}

const english: Words = {
  name: 'Product name',
  phase: 'First phase',
  first: 'First step',
  machine: 'Machine',
  manual: 'Manual',
  basic: 'Basic minutes',
  save1: 'Save version 1',
  edit: 'Edit steps',
  add: 'Add a step',
  personalFatigue: 'Personal and fatigue, %',
  machineDelay: 'Machine delay, %',
  note: 'What changed, and why',
  saveN: n => `Save as version ${n}`,
  math: 'See the math',
  version: n => `Version ${n}`,
}

const spanish: Words = {
  name: 'Nombre del producto',
  phase: 'Primera fase',
  first: 'Primer paso',
  machine: 'Máquina',
  manual: 'Manual',
  basic: 'Minutos básicos',
  save1: 'Guardar versión 1',
  edit: 'Editar pasos',
  add: 'Agregar un paso',
  personalFatigue: 'Personal y fatiga, %',
  machineDelay: 'Demora de máquina, %',
  note: 'Qué cambió y por qué',
  saveN: n => `Guardar como versión ${n}`,
  math: 'Ver el cálculo',
  version: n => `Versión ${n}`,
}

function cell(page: Page, opId: string, col: string): Locator {
  return page.getByTestId('step-grid').locator(`[row-id="${opId}"] [col-id="${col}"]`)
}

async function type(page: Page, opId: string, col: string, text: string) {
  await cell(page, opId, col).click()
  const input = cell(page, opId, col).locator('input')
  await input.fill(text)
  await input.press('Enter')
}

async function pick(page: Page, opId: string, col: string, value: string) {
  await cell(page, opId, col).click()
  await cell(page, opId, col).locator('select').selectOption(value)
}

// A product with a machine step of 0.5 basic minutes (S10) and a manual step of 0.2 (S20), saved as version 2 with
// both allowances at 0, so the change to 15 and 5 that follows is one the page makes.
async function twoSteps(page: Page, w: Words, name: string) {
  await page.goto('/#products')
  await page.getByLabel(w.name).fill(name)
  await page.getByLabel(w.phase).selectOption('assembly')
  await page.getByLabel(w.first).fill('Join shoulders')
  await page.getByRole('button', { name: w.machine, exact: true }).click()
  await page.getByLabel(w.basic).fill('0.5')
  await page.getByRole('button', { name: w.save1 }).click()
  await expect(page.getByTestId('product-heading')).toHaveText(name)

  await page.getByRole('button', { name: w.edit }).click()
  await page.getByRole('button', { name: w.add }).click()
  await expect(cell(page, 'S20', 'op_id')).toHaveText('S20')
  await type(page, 'S20', 'operation', 'Trim threads')
  await pick(page, 'S20', 'phase', 'assembly')
  await pick(page, 'S20', 'kind', 'manual')
  await type(page, 'S20', 'predecessors', 'S10')
  await type(page, 'S20', 'basic', '0.2')
  await page.getByLabel(w.personalFatigue).fill('0')
  await page.getByLabel(w.machineDelay).fill('0')
  await page.getByLabel(w.note).fill('Trim added, no allowances')
  await page.getByRole('button', { name: w.saveN(2) }).click()
  await expect(page.getByTestId('shown-version').getByRole('heading', { name: w.version(2), exact: true })).toBeVisible()
}

async function setAllowances(page: Page, w: Words, personalFatigue: string, machineDelay: string, n: number) {
  await page.getByRole('button', { name: w.edit }).click()
  await expect(page.getByLabel(w.personalFatigue)).toHaveValue('0')
  await page.getByLabel(w.personalFatigue).fill(personalFatigue)
  await page.getByLabel(w.machineDelay).fill(machineDelay)
  await page.getByLabel(w.note).fill('Allowances set')
  await page.getByRole('button', { name: w.saveN(n) }).click()
  await expect(page.getByTestId('shown-version').getByRole('heading', { name: w.version(n), exact: true })).toBeVisible()
}

const allowed = (page: Page, opId: string) => page.getByTestId('step-table').locator(`[data-op="${opId}"] [data-col="allowed"]`)
const formulas = (page: Page, step: string) => page.getByTestId('math-view').locator(`[data-step="${step}"] [data-testid="formula"]`)

test('allowances changed to 15 and 5 save the next version, and the page shows 0.6 and 0.23 with the math', async ({ page }) => {
  await twoSteps(page, english, 'Allowance tee')
  await expect(allowed(page, 'S10')).toHaveText('0.5')
  await expect(allowed(page, 'S20')).toHaveText('0.2')

  await setAllowances(page, english, '15', '5', 3)
  await expect(page.getByTestId('based-on')).toHaveText('Based on version 2')
  await expect(allowed(page, 'S10')).toHaveText('0.6')
  await expect(allowed(page, 'S20')).toHaveText('0.23')
  await expect(page.getByTestId('allowances'))
    .toHaveText('Allowances, added on: personal and fatigue 15% on every step; machine delay 5% on machine steps.')
  await expect(page.getByTestId('totals').locator('[data-total="per-piece"] td')).toHaveText(['0.7', '0.83'])

  // The page shows the backend's figures: the same answer straight from the API, and the file stores none of them.
  const answer = await (await page.request.get('/api/products/allowance-tee/versions/3/minutes')).json()
  expect(answer.steps.map((step: { op_id: string, allowed_min: string }) => [step.op_id, step.allowed_min]))
    .toEqual([['S10', '0.6'], ['S20', '0.23']])
  const file = await (await page.request.get('/api/products/allowance-tee/versions/3')).json()
  expect(file.settings).toMatchObject({ allowance_form: 'add-on', personal_fatigue_percent: 15, machine_delay_percent: 5 })
  expect(JSON.stringify(file)).not.toContain('allowed')

  await page.getByRole('button', { name: english.math }).click()
  await expect(page.getByTestId('math-view').locator('[data-step="S10"] summary')).toContainText('0.6 min per piece')
  await expect(formulas(page, 'S10').nth(0)).toContainText('Allowance factor = ((1) + (Personal and fatigue, as a decimal) + (Machine delay, as a decimal))')
  await expect(formulas(page, 'S10').nth(0)).toContainText('= ((1) + (0.15) + (0.05)) = 1.2')
  await expect(formulas(page, 'S10').nth(1)).toContainText('Allowed minutes = ((Basic minutes) × (Allowance factor))')
  await expect(formulas(page, 'S10').nth(1)).toContainText('= ((0.5) × (1.2)) = 0.6')
  await expect(formulas(page, 'S20').nth(0)).toContainText('= ((1) + (0.15)) = 1.15')
  await expect(formulas(page, 'S20').nth(1)).toContainText('= ((0.2) × (1.15)) = 0.23')
  await expect(formulas(page, 'total').nth(1)).toContainText('= ((0.6) + (0.23)) = 0.83')

  // Version 2 is unchanged: its allowances stay at 0.
  await page.getByRole('button', { name: 'Version 2', exact: true }).click()
  await expect(allowed(page, 'S10')).toHaveText('0.5')
})

test('a step whose time basis is per bundle keeps its minutes per bundle, out of the total per piece', async ({ page }) => {
  await twoSteps(page, english, 'Bundle tee')
  await page.getByRole('button', { name: english.edit }).click()
  await page.getByLabel(english.personalFatigue).fill('15')
  await page.getByLabel(english.machineDelay).fill('5')
  await pick(page, 'S20', 'timeBasis', 'per_bundle')
  await type(page, 'S10', 'machineRun', '0.25')
  await page.getByLabel(english.note).fill('Trim per bundle')
  await page.getByRole('button', { name: english.saveN(3) }).click()
  await expect(page.getByTestId('shown-version').getByRole('heading', { name: 'Version 3', exact: true })).toBeVisible()

  await expect(page.getByTestId('step-table').locator('[data-op="S10"] [data-col="machine-run"]')).toHaveText('0.25')
  await expect(allowed(page, 'S10')).toHaveText('0.6')
  await expect(page.getByTestId('totals').locator('[data-total="per-piece"] td')).toHaveText(['0.5', '0.6'])
  await expect(page.getByTestId('totals').locator('[data-total="S20"]')).toContainText('S20, per bundle (not in the total)')
  await page.getByRole('button', { name: english.math }).click()
  await expect(page.getByTestId('math-view').locator('[data-step="S20"] summary')).toContainText('0.23 min per bundle')
  await expect(page.getByTestId('math-view').locator('[data-step="total"]')).toContainText('Not in this total, because their minutes are per bundle: S20.')
})

// The product is built at desktop width, because at phone width the grid may not draw every column to type into;
// the page is then narrowed to 390 px and must still fit.
test('at phone width, in Spanish, the allowances, the figures and the math view fit without sideways scroll', async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem('language', 'es'))
  await twoSteps(page, spanish, 'Camisa con tolerancias')
  await setAllowances(page, spanish, '15', '5', 3)
  await page.setViewportSize({ width: 390, height: 900 })
  await expect(allowed(page, 'S10')).toHaveText('0,6')
  await expect(allowed(page, 'S20')).toHaveText('0,23')
  await expect(page.getByTestId('allowances'))
    .toHaveText('Tolerancias, sumadas: personal y fatiga 15 % en cada paso; demora de máquina 5 % en pasos de máquina.')
  await page.getByRole('button', { name: spanish.math }).click()
  await expect(formulas(page, 'S10').nth(1)).toContainText('Minutos permitidos = ((Minutos básicos) × (Factor de tolerancia))')
  await expect(formulas(page, 'S10').nth(1)).toContainText('= ((0,5) × (1,2)) = 0,6')
  await expect(formulas(page, 'S20').nth(1)).toContainText('= ((0,2) × (1,15)) = 0,23')
  const sideways = () => page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
  expect(await sideways()).toBeLessThanOrEqual(0)
})
