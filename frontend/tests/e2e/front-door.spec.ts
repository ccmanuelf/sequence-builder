import type { Page } from '@playwright/test'
import { readFileSync } from 'node:fs'
import { expect, test } from '@playwright/test'

// The front door in the real build, through the real backend and its database (SPEC S1, AC8): on an install with no
// released product it says so and loads the two sample t-shirts in one tap; a line leader picks a product and reads its
// allowed minutes per piece, its steps in order and its three slowest steps, with the math one tap away, in English and
// in Spanish, and at a phone's width without sideways scroll. The exports download as files named for the version.
// A draft built in the step editor reaches the front door only once it is released from its version view, after the
// confirmation, in English and at a phone's width in Spanish.
// The samples' totals are the studies' (SPEC › Known-answer checks): 6.840 and 16.08 SMV, here with every digit the
// backend gives. No other file in tests/e2e/ names a released status or the samples route, so this file alone decides
// what the front door offers; its tests run in order.

test.describe.configure({ mode: 'serial' })

const sideways = (page: Page) => page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)

// The released list is read first: the product picker or the "none released" line shows once it has come back, and
// only then does the load button's presence say whether a sample is missing.
async function loadSamplesIfOffered(page: Page, label: string) {
  await expect(page.getByTestId('front-pick').or(page.getByTestId('none-released'))).toBeVisible()
  const load = page.getByRole('button', { name: label, exact: true })
  if (await load.isVisible()) {
    await expect(load).toBeEnabled()
    await load.click()
  }
}

// A new product saved as version 1, a draft, through the products screen, opened read only.
async function newDraft(page: Page, name: string) {
  await page.goto('/#products')
  await page.getByLabel('Product name').fill(name)
  await page.getByLabel('First phase').selectOption('assembly')
  await page.getByLabel('First step').fill('Join shoulders')
  await page.getByRole('button', { name: 'Machine', exact: true }).click()
  await page.getByLabel('Basic minutes').fill('0.25')
  const save = page.getByRole('button', { name: 'Save version 1', exact: true })
  await expect(save).toBeEnabled()
  await save.click()
  await expect(page.getByTestId('product-heading')).toHaveText(name)
}

test('an empty front door loads the samples in one tap and answers S1 in English', async ({ page }) => {
  await page.goto('/')
  await expect(page.getByRole('heading', { level: 2, name: 'Read a released product', exact: true })).toBeVisible()
  await expect(page.getByTestId('none-released')).toHaveText(/^No product is released yet\./)
  const load = page.getByRole('button', { name: 'Load the sample t-shirts', exact: true })
  await expect(load).toBeEnabled()
  await load.click()

  // The first sample is picked and read at once.
  const pick = page.getByRole('combobox', { name: 'Product', exact: true })
  await expect(pick).toBeEnabled()
  await expect(pick).toHaveValue('sample-basic-t-shirt')
  await expect(page.getByTestId('answer-value')).toHaveText('6.8400025')
  await expect(page.getByTestId('none-released')).toHaveCount(0)
  await expect(load).toHaveCount(0)
  const steps = page.getByTestId('front-steps').locator('tbody tr')
  await expect(steps).toHaveCount(19)
  await expect(steps.first()).toHaveAttribute('data-op', 'S10')
  const marked = page.getByTestId('front-steps').locator('tbody tr', { has: page.getByTestId('slowest-mark') })
  await expect(marked).toHaveCount(3)
  expect(await marked.evaluateAll(rows => rows.map(row => row.getAttribute('data-op')))).toEqual(['S70', 'S110', 'S120'])
  await expect(page.getByTestId('front-steps').locator('tr[data-op="S120"] td').last()).toHaveText('0.764004')

  const math = page.getByRole('button', { name: 'See the math', exact: true })
  await math.click()
  await expect(page.getByTestId('math-view')).toBeVisible()
  await math.click()
  await expect(page.getByTestId('math-view')).toHaveCount(0)

  await pick.selectOption({ label: 'Placket t-shirt (sample) · version 1' })
  await expect(page.getByTestId('answer-value')).toHaveText('16.080015')
  await expect(steps).toHaveCount(31)

  const csv = page.waitForEvent('download')
  await page.getByRole('link', { name: 'Export version 1 as CSV', exact: true }).click()
  const csvFile = await csv
  expect(csvFile.suggestedFilename()).toBe('sample-placket-t-shirt-v1.csv')
  const text = readFileSync(await csvFile.path(), 'utf-8')
  expect(text).toContain('Total per piece,,,,,,,13.4761,,16.080015')
  const json = page.waitForEvent('download')
  await page.getByRole('link', { name: 'Export version 1 as JSON', exact: true }).click()
  expect((await json).suggestedFilename()).toBe('sample-placket-t-shirt-v1.json')

  await page.getByRole('button', { name: 'Products and step editor', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Products', exact: true })).toBeVisible()
  await page.getByRole('button', { name: 'Front door', exact: true }).click()
  await expect(page.getByRole('heading', { level: 2, name: 'Read a released product', exact: true })).toBeVisible()
})

test.describe('at phone width', () => {
  test.use({ viewport: { width: 390, height: 900 } })

  test('the front door answers S1 in Spanish with no sideways scroll', async ({ page }) => {
    await page.addInitScript(() => localStorage.setItem('language', 'es'))
    await page.goto('/')
    await expect(page.getByRole('heading', { level: 2, name: 'Consultar un producto liberado', exact: true })).toBeVisible()
    await loadSamplesIfOffered(page, 'Cargar las camisetas de muestra')
    const pick = page.getByRole('combobox', { name: 'Producto', exact: true })
    await expect(pick).toBeEnabled()
    await pick.selectOption({ label: 'Basic t-shirt (sample) · versión 1' })
    await expect(page.getByTestId('answer-value')).toHaveText('6,8400025')
    await expect(page.getByTestId('slowest-mark')).toHaveCount(3)
    await expect(page.getByTestId('slowest-mark').first()).toHaveText('Más lento')
    expect(await sideways(page)).toBeLessThanOrEqual(0)

    await page.getByRole('button', { name: 'Ver el cálculo', exact: true }).click()
    await expect(page.getByTestId('math-view')).toBeVisible()
    expect(await sideways(page)).toBeLessThanOrEqual(0)

    await expect(page.getByRole('link', { name: 'Exportar la versión 1 como PDF', exact: true }))
      .toHaveAttribute('href', '/api/products/sample-basic-t-shirt/versions/1/export/pdf?lang=es')
    const pdf = page.waitForEvent('download')
    await page.getByRole('link', { name: 'Exportar la versión 1 como PDF', exact: true }).click()
    expect((await pdf).suggestedFilename()).toBe('sample-basic-t-shirt-v1.pdf')

    await page.getByRole('button', { name: 'Productos y editor de pasos', exact: true }).click()
    await expect(page.getByRole('heading', { name: 'Productos', exact: true })).toBeVisible()
    expect(await sideways(page)).toBeLessThanOrEqual(0)
  })
})

test('a draft is released from its version view, after the confirmation, and the front door then offers it', async ({ page }) => {
  await newDraft(page, 'Release tee')
  const before = (await page.request.get('/api/released').then(answer => answer.json())) as { key: string }[]
  expect(before.map(row => row.key)).not.toContain('release-tee')

  const release = page.getByRole('button', { name: 'Release version 1', exact: true })
  await expect(release).toBeEnabled()
  await release.click()
  const confirm = page.getByTestId('release-confirm')
  await expect(confirm).toContainText('The front door will then show this version to line leaders.')
  const yes = page.getByRole('button', { name: 'Yes, release version 1', exact: true })
  await expect(yes).toBeEnabled()
  await yes.click()
  await expect(page.getByTestId('release-done')).toHaveText('Version 1 is released. The front door now shows it.')
  await expect(page.getByTestId('shown-version').getByText('Released', { exact: true })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Release version 1', exact: true })).toHaveCount(0)

  await page.getByRole('button', { name: 'All products', exact: true }).click()
  await page.getByRole('button', { name: 'Front door', exact: true }).click()
  const product = page.getByRole('combobox', { name: 'Product', exact: true })
  await expect(product).toBeEnabled()
  await product.selectOption({ label: 'Release tee · version 1' })
  const steps = page.getByTestId('front-steps').locator('tbody tr')
  await expect(steps).toHaveCount(1)
  await expect(steps.first()).toContainText('Join shoulders')
})

test.describe('releasing at phone width', () => {
  test.use({ viewport: { width: 390, height: 900 } })

  test('the release asks in Spanish with no sideways scroll, and the front door then offers the version', async ({ page }) => {
    await newDraft(page, 'Liberar tee')
    await page.evaluate(() => localStorage.setItem('language', 'es'))
    await page.reload()
    // The reload keeps the products screen; the product is opened again from its row.
    const open = page.getByRole('button', { name: 'Abrir Liberar tee', exact: true })
    await expect(open).toBeEnabled()
    await open.click()
    await expect(page.getByTestId('product-heading')).toHaveText('Liberar tee')
    const release = page.getByRole('button', { name: 'Liberar la versión 1', exact: true })
    await expect(release).toBeEnabled()
    expect(await sideways(page)).toBeLessThanOrEqual(0)
    await release.click()
    await expect(page.getByTestId('release-confirm'))
      .toContainText('La pantalla de inicio mostrará entonces esta versión a los líderes de línea.')
    expect(await sideways(page)).toBeLessThanOrEqual(0)
    const yes = page.getByRole('button', { name: 'Sí, liberar la versión 1', exact: true })
    await expect(yes).toBeEnabled()
    await yes.click()
    await expect(page.getByTestId('release-done')).toHaveText('La versión 1 está liberada. La pantalla de inicio ya la muestra.')
    expect(await sideways(page)).toBeLessThanOrEqual(0)

    await page.getByRole('button', { name: 'Todos los productos', exact: true }).click()
    await page.getByRole('button', { name: 'Inicio', exact: true }).click()
    const product = page.getByRole('combobox', { name: 'Producto', exact: true })
    await expect(product).toBeEnabled()
    await product.selectOption({ label: 'Liberar tee · versión 1' })
    await expect(page.getByTestId('front-steps').locator('tbody tr')).toHaveCount(1)
  })
})

// "Works with the other apps" at the front door's foot (SPEC › Expectations, the owner's rule of 2027-01-01): each
// lookup is scoped to its section, since the export links above are links too. A released app links to its public
// repository in a new tab; a planned one says so and has no link. The Spanish run reloads with the language set first,
// at a phone's width, with no sideways scroll.
test('the front door names the other apps, linking the released ones, in English', async ({ page }) => {
  await page.goto('/')
  const section = page.getByTestId('works-with')
  await expect(section.getByRole('heading', { level: 3, name: 'Works with the other apps', exact: true })).toBeVisible()
  await expect(section.getByRole('link', { name: 'Get ALB-SAM (opens in a new tab)', exact: true }))
    .toHaveAttribute('href', 'https://github.com/ccmanuelf/alb-sam')
  await expect(section.getByRole('link', { name: 'Get Embroidery calculator (opens in a new tab)', exact: true }))
    .toHaveAttribute('target', '_blank')
  await expect(section.getByRole('link')).toHaveCount(5)
  const vsm = section.locator('[data-app="vsm"]')
  await expect(vsm.getByTestId('works-with-planned')).toHaveText('Planned, not released yet')
  await expect(vsm.getByRole('link')).toHaveCount(0)
})

test.describe('the other apps at phone width', () => {
  test.use({ viewport: { width: 390, height: 900 } })

  test('the front door names the other apps in Spanish with no sideways scroll', async ({ page }) => {
    await page.addInitScript(() => localStorage.setItem('language', 'es'))
    await page.goto('/')
    await page.reload()
    const section = page.getByTestId('works-with')
    await expect(section.getByRole('heading', { level: 3, name: 'Funciona con las otras aplicaciones', exact: true })).toBeVisible()
    await expect(section.getByRole('link', { name: 'Obtener ALB-SAM (se abre en una pestaña nueva)', exact: true }))
      .toHaveAttribute('href', 'https://github.com/ccmanuelf/alb-sam')
    await expect(section.locator('[data-app="layout"]').getByTestId('works-with-planned')).toHaveText('Planeada, aún sin publicar')
    expect(await sideways(page)).toBeLessThanOrEqual(0)
  })
})
