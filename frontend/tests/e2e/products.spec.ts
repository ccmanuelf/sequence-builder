import type { Page } from '@playwright/test'
import { expect, test } from '@playwright/test'

// SPEC AC1 through the real wiring: the page, the API and SQLite. A saved version is never edited; a change saves the
// next number with based_on_version. Each test makes its own product, so the tests don't depend on each other.

async function newProduct(page: Page, name: string, step: string, minutes: string) {
  await page.goto('/#products')
  await page.getByLabel('Product name').fill(name)
  await page.getByLabel('First phase').selectOption('assembly')
  await page.getByLabel('First step').fill(step)
  await page.getByRole('button', { name: 'Machine', exact: true }).click()
  await page.getByLabel('Basic minutes').fill(minutes)
  await page.getByRole('button', { name: 'Save version 1' }).click()
  await expect(page.getByTestId('product-heading')).toHaveText(name)
}

test('a new product saves as version 1 and opens read only', async ({ page }) => {
  await newProduct(page, 'Tee one', 'Join shoulders', '0.25')
  const shown = page.getByTestId('shown-version')
  await expect(shown.getByRole('heading', { name: 'Version 1' })).toBeVisible()
  await expect(page.getByTestId('based-on')).toHaveText('The first version')
  const row = page.getByTestId('step-table').getByRole('row', { name: /Join shoulders/ })
  await expect(row).toContainText('0.25')
  await expect(row).toContainText('Machine')
  // Nothing on the shown version can be typed into: a change goes through the step editor, as version 2.
  await expect(page.getByTestId('step-table').locator('input')).toHaveCount(0)
  await expect(page.getByTestId('step-editor')).toHaveCount(0)
})

test('a change saves version 2 based on version 1, and version 1 stays as it was', async ({ page }) => {
  await newProduct(page, 'Tee two', 'Join shoulders', '0.25')
  await page.getByRole('button', { name: 'Edit steps' }).click()
  await page.getByLabel('What changed, and why').fill('Shoulders checked again')
  await page.getByRole('button', { name: 'Save as version 2' }).click()

  await expect(page.getByTestId('shown-version').getByRole('heading', { name: 'Version 2' })).toBeVisible()
  await expect(page.getByTestId('based-on')).toHaveText('Based on version 1')
  await expect(page.getByTestId('version-note')).toHaveText('Shoulders checked again')

  await page.getByRole('button', { name: 'Version 1', exact: true }).click()
  await expect(page.getByTestId('shown-version').getByRole('heading', { name: 'Version 1' })).toBeVisible()
  await expect(page.getByTestId('version-note')).toHaveCount(0)

  // The same answer straight from the API, so the page is not showing something only it remembers.
  const versions = await (await page.request.get('/api/products/tee-two/versions')).json()
  expect(versions.map((v: { version: number, based_on_version: number | null }) => [v.version, v.based_on_version]))
    .toEqual([[2, 1], [1, null]])
})

test('the product list shows the newest version and opens it', async ({ page }) => {
  await newProduct(page, 'Tee three', 'Hem bottom', '0.4')
  await page.getByRole('button', { name: 'Edit steps' }).click()
  await page.getByLabel('What changed, and why').fill('Hem retimed')
  await page.getByRole('button', { name: 'Save as version 2' }).click()
  await expect(page.getByTestId('shown-version').getByRole('heading', { name: 'Version 2' })).toBeVisible()

  await page.getByRole('button', { name: 'All products' }).click()
  const row = page.getByTestId('product-table').getByRole('row', { name: /Tee three/ })
  await expect(row).toContainText('2')
  await expect(row).toContainText('Draft')
  await row.getByRole('button', { name: 'Open Tee three' }).click()
  await expect(page.getByTestId('shown-version').getByRole('heading', { name: 'Version 2' })).toBeVisible()
})

test('a name already taken is refused in words, and nothing new is saved', async ({ page }) => {
  await newProduct(page, 'Tee four', 'Join shoulders', '0.25')
  // Already at /#products: going to the same address changes nothing, so reload for an empty form.
  await page.goto('/#products')
  await page.reload()
  await page.getByLabel('Product name').fill('Tee four')
  await page.getByLabel('First phase').selectOption('hemming')
  await page.getByLabel('First step').fill('Another step')
  await page.getByRole('button', { name: 'Manual', exact: true }).click()
  await page.getByLabel('Basic minutes').fill('0.1')
  await page.getByRole('button', { name: 'Save version 1' }).click()
  await expect(page.getByTestId('save-errors')).toHaveText('A product with the key tee-four already exists. Pick another name.')
  const versions = await (await page.request.get('/api/products/tee-four/versions')).json()
  expect(versions).toHaveLength(1)
})

test('a blank number is never read as 0, and nothing is picked for the user: the button waits', async ({ page }) => {
  await page.goto('/#products')
  const save = page.getByRole('button', { name: 'Save version 1' })
  await page.getByLabel('Product name').fill('Tee five')
  await page.getByLabel('First step').fill('Join shoulders')
  await page.getByLabel('Basic minutes').fill('0.2')
  // No phase and no kind are picked until the user picks them.
  await expect(save).toBeDisabled()
  await page.getByLabel('First phase').selectOption('assembly')
  await expect(save).toBeDisabled()
  await page.getByRole('button', { name: 'Bundle handling', exact: true }).click()
  await expect(save).toBeEnabled()
  await page.getByLabel('Basic minutes').fill('')
  await expect(save).toBeDisabled()
  await page.getByLabel('Basic minutes').fill('abc')
  await expect(page.getByRole('button', { name: 'Save version 1' })).toBeDisabled()
})

test('solo mode: the one user is Admin, with no sign-in', async ({ page }) => {
  await page.goto('/#products')
  await expect(page.getByTestId('session')).toHaveText('Solo mode · Admin')
  await expect(page.getByRole('textbox', { name: /password/i })).toHaveCount(0)
})

test.describe('at phone width', () => {
  test.use({ viewport: { width: 390, height: 900 } })

  test('neither screen scrolls sideways, in Spanish, with products saved', async ({ page }) => {
    await page.addInitScript(() => localStorage.setItem('language', 'es'))
    await page.goto('/#products')
    await page.getByLabel('Nombre del producto').fill('Camisa de manga larga con aletilla')
    await page.getByLabel('Primera fase').selectOption('assembly')
    await page.getByLabel('Primer paso').fill('Unir hombros con costura de seguridad')
    await page.getByRole('button', { name: 'Manejo de bulto', exact: true }).click()
    await page.getByLabel('Minutos básicos').fill('0.35')
    await page.getByRole('button', { name: 'Guardar versión 1' }).click()
    await expect(page.getByTestId('product-heading')).toHaveText('Camisa de manga larga con aletilla')
    const sideways = () => page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
    expect(await sideways()).toBeLessThanOrEqual(0)
    await page.getByRole('button', { name: 'Todos los productos' }).click()
    await expect(page.getByTestId('product-table')).toBeVisible()
    expect(await sideways()).toBeLessThanOrEqual(0)
  })
})
