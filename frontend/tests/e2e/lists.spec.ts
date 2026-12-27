import type { Locator, Page } from '@playwright/test'
import { expect, test } from '@playwright/test'

// The built-in lists and the starter step library through the real wiring: the page, the grid, the API and SQLite
// (SPEC › Expectations, D4, D5). The tests here change the lists in the run's one database, so they run one after
// another and only add entries of their own, or remove those again: the phases and machine types the other files pick
// stay as they are.

test.describe.configure({ mode: 'serial' })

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

// Picking an option ends the edit.
async function pick(page: Page, opId: string, col: string, value: string, shown: string) {
  await cell(page, opId, col).click()
  await cell(page, opId, col).locator('select').selectOption(value)
  await expect(cell(page, opId, col)).toHaveText(shown)
}

// "Type another…" turns the cell's select into a text box; Enter ends the edit.
async function typeOther(page: Page, opId: string, col: string, text: string, shown: string) {
  await cell(page, opId, col).click()
  await cell(page, opId, col).locator('select').selectOption({ label: 'Type another…' })
  const input = cell(page, opId, col).locator('input')
  await input.fill(text)
  await input.press('Enter')
  await expect(cell(page, opId, col)).toHaveText(shown)
}

async function save(page: Page, note: string, n: number) {
  await page.getByLabel('What changed, and why').fill(note)
  await page.getByRole('button', { name: `Save as version ${n}` }).click()
  await expect(page.getByTestId('shown-version').getByRole('heading', { name: `Version ${n}`, exact: true })).toBeVisible()
}

const panel = (page: Page) => page.getByTestId('lists-panel')

async function newestList(page: Page, name: string) {
  const lists = await (await page.request.get('/api/lists')).json()
  return lists.find((list: { name: string }) => list.name === name)
}

// The panel's save button names the list it saves, so it is never taken for the step editor's own save.
async function saveList(page: Page, list: string) {
  await panel(page).getByRole('button', { name: new RegExp(`^Save the ${list.toLowerCase()} as version \\d+$`) }).click()
  await expect(panel(page).getByTestId('list-message')).toContainText(`Saved: ${list}, version`)
}

test('a phase added in the panel is offered in the editor and saved on a step; removed later, it stays on that version', async ({ page }) => {
  await newProduct(page, 'Lists tee')
  const before = await newestList(page, 'phases_sewing')
  await panel(page).getByLabel('English name', { exact: true }).fill('Bonding')
  await panel(page).getByLabel('Spanish name', { exact: true }).fill('Termosellado')
  await panel(page).getByRole('button', { name: 'Add', exact: true }).click()
  await saveList(page, 'Sewing phases')
  const added = await newestList(page, 'phases_sewing')
  expect(added.version).toBe(before.version + 1)
  expect(added.content.entries.at(-1)).toEqual({ key: 'bonding', en: 'Bonding', es: 'Termosellado' })
  // The older version reads back as it was saved.
  const older = await (await page.request.get(`/api/lists/phases_sewing/versions/${before.version}`)).json()
  expect(older.content).toEqual(before.content)

  await pick(page, 'S10', 'phase', 'bonding', 'Bonding')
  await save(page, 'Bonded', 2)
  const saved = await (await page.request.get('/api/products/lists-tee/versions/2')).json()
  expect(saved.phases).toEqual([{ key: 'assembly', name: 'Assembly' }, { key: 'bonding', name: 'Bonding' }])

  await page.getByRole('button', { name: 'Edit steps' }).click()
  await panel(page).getByRole('button', { name: 'Remove Bonding' }).click()
  await saveList(page, 'Sewing phases')
  expect((await newestList(page, 'phases_sewing')).content.entries.map((entry: { key: string }) => entry.key)).not.toContain('bonding')
  // Version 2 still holds the phase and its name, and the editor shows it from the sequence's own phases.
  const again = await (await page.request.get('/api/products/lists-tee/versions/2')).json()
  expect(again.phases).toEqual(saved.phases)
  await expect(cell(page, 'S10', 'phase')).toHaveText('Bonding')
})

test('a machine type picked, one typed, and a step added from the starter library save as the next version', async ({ page }) => {
  await newProduct(page, 'Starter tee')
  await pick(page, 'S10', 'machineTool', 'Overlock', 'Overlock')
  await pick(page, 'S10', 'stitchClass', '504 three-thread overedge', '504 three-thread overedge')
  // The second study's side seam: 1.10 SMV, machine held, closure (backend/app/builtin_lists.py). At the new product's
  // 15% and 5%, its basic minutes are 1.10 ÷ 1.2, stored to 5 places: 0.91667, whose allowed minutes are 1.100004.
  await page.getByTestId('starter-add').getByLabel('Starter step').selectOption('a25')
  await page.getByRole('button', { name: 'Add from starter library' }).click()
  await expect(cell(page, 'S20', 'operation')).toHaveText('Sew the side seams')
  await expect(cell(page, 'S20', 'method')).toHaveText('Estimate')
  await expect(cell(page, 'S20', 'basic')).toHaveText('0.91667')
  await typeOther(page, 'S20', 'machineTool', 'Walking foot', 'Walking foot')
  await save(page, 'Side seams from the starter library', 2)

  const saved = await (await page.request.get('/api/products/starter-tee/versions/2')).json()
  expect(saved.operations[0]).toMatchObject({ machine_tool: 'Overlock', stitch_class: '504 three-thread overedge' })
  expect(saved.operations[1]).toEqual({ op_id: 'S20', step: 20, phase: 'closure', operation: 'Sew the side seams', kind: 'machine_held', predecessors: [], method: 'estimate', basic_time_min: 0.91667, time_basis: 'per_piece', source: 'estimated', machine_tool: 'Walking foot', notes: 'Starter step: Aziz and Parvin 2019, JES 10(2), estimate' })
  expect(saved.phases.map((phase: { key: string }) => phase.key)).toEqual(['assembly', 'closure'])
  const minutes = await (await page.request.get('/api/products/starter-tee/versions/2/minutes')).json()
  expect(minutes.steps[1]).toMatchObject({ basic_min: '0.91667', allowance_factor: '1.2', allowed_min: '1.100004' })
})

test('a repeated name is refused by name, nothing is saved, and the change can be undone', async ({ page }) => {
  await newProduct(page, 'Refused list tee')
  const before = await newestList(page, 'machine_types')
  await panel(page).getByTestId('list-pick').selectOption('machine_types')
  await panel(page).getByLabel('English name', { exact: true }).fill('overlock')
  await panel(page).getByLabel('Spanish name', { exact: true }).fill('Remalladora')
  await panel(page).getByRole('button', { name: 'Add', exact: true }).click()
  await panel(page).getByRole('button', { name: /^Save the machine types as version \d+$/ }).click()
  const errors = panel(page).getByTestId('list-errors')
  await expect(errors.locator('li')).toHaveText(['"overlock": the English name appears twice in this list'])
  expect((await newestList(page, 'machine_types')).version).toBe(before.version)
  await panel(page).getByRole('button', { name: 'Undo changes' }).click()
  await expect(panel(page).getByTestId('list-table').locator('tbody tr')).toHaveCount(before.content.entries.length)
})

test('the starter library shows each study with its steps\' sum beside the total it prints', async ({ page }) => {
  await newProduct(page, 'Studies tee')
  await panel(page).getByTestId('list-pick').selectOption('starter_steps')
  const studies = panel(page).getByTestId('list-studies').locator('li')
  await expect(studies.nth(0)).toContainText('19 of its 19 operations are here, and their printed SMVs sum to 6.840 minutes; the study prints 6.840.')
  await expect(studies.nth(1)).toContainText('31 of its 31 operations are here, and their printed SMVs sum to 16.08 minutes; the study prints 16.06.')
  await expect(panel(page).getByText('No measured times ship yet.')).toBeVisible()
})

test.describe('at phone width', () => {
  test.use({ viewport: { width: 390, height: 900 } })

  test('the lists panel and the starter library do not scroll the page sideways, in Spanish', async ({ page }) => {
    await page.addInitScript(() => localStorage.setItem('language', 'es'))
    await page.goto('/#products')
    await page.getByLabel('Nombre del producto').fill('Camisa con listas')
    await page.getByLabel('Primera fase').selectOption('assembly')
    await page.getByLabel('Primer paso').fill('Unir hombros')
    await page.getByRole('button', { name: 'Máquina', exact: true }).click()
    await page.getByLabel('Minutos básicos').fill('0.35')
    await page.getByRole('button', { name: 'Guardar versión 1' }).click()
    await page.getByRole('button', { name: 'Editar pasos' }).click()
    const sideways = () => page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
    await expect(panel(page).getByTestId('list-table')).toBeVisible()
    expect(await sideways()).toBeLessThanOrEqual(0)
    await panel(page).getByTestId('list-pick').selectOption('starter_steps')
    await expect(panel(page).getByTestId('list-studies')).toBeVisible()
    expect(await sideways()).toBeLessThanOrEqual(0)
  })
})
