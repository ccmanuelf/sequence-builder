import type { Page } from '@playwright/test'
import { expect, test } from '@playwright/test'
import { countPixels, goToDark } from './helpers'

const rowLocator = '.ag-row'

function cell(page: Page, row: string, column: string) {
  return page.locator(`${rowLocator}[row-id="${row}"] [col-id="${column}"]`)
}

async function setAssigned(page: Page, row: string, hours: string) {
  await cell(page, row, 'assigned').click()
  await page.keyboard.press('ControlOrMeta+a')
  await page.keyboard.type(hours)
  await page.keyboard.press('Enter')
}

async function setCapacity(page: Page, hours: string) {
  await page.getByLabel('Weekly capacity (hours)').fill(hours)
  await page.getByRole('button', { name: 'Apply capacity' }).click()
  await expect(cell(page, 'delta', 'capacity')).toHaveText(hours)
}

test.beforeEach(async ({ page }) => {
  await page.goto('/')
  await expect(page.locator(rowLocator)).toHaveCount(5)
})

test('rule 4: rows are 32px and the header 36px, in light and dark', async ({ page }) => {
  for (const mode of ['light', 'dark']) {
    if (mode === 'dark')
      await goToDark(page)
    for (const row of await page.locator(rowLocator).all())
      expect((await row.boundingBox())?.height).toBe(32)
    expect((await page.locator('.ag-header-row').first().boundingBox())?.height).toBe(36)
  }
})

test('clicking a row emits its id, and the selection stays in sync', async ({ page }) => {
  await page.getByRole('gridcell', { name: 'Charlie' }).click()
  await expect(page.getByTestId('selected')).toHaveText('Selected: Charlie')
  await expect(page.locator(`${rowLocator}[row-id="charlie"]`)).toHaveClass(/ag-row-selected/)

  await page.getByRole('button', { name: 'Reset' }).click()
  await expect(page.getByTestId('selected')).toHaveText('No team selected')
  await expect(page.locator(`${rowLocator}.ag-row-selected`)).toHaveCount(0)
})

test('deselecting a row in the grid clears the selection everywhere', async ({ page }) => {
  await page.getByRole('gridcell', { name: 'Charlie' }).click()
  await expect(page.getByTestId('selected')).toHaveText('Selected: Charlie')
  await expect.poll(() => countPixels(page, '--primary')).toBeGreaterThan(0)

  await page.keyboard.press('Space')
  await expect(page.locator(`${rowLocator}.ag-row-selected`)).toHaveCount(0)
  await expect(page.getByTestId('selected')).toHaveText('No team selected')
  await expect.poll(() => countPixels(page, '--primary')).toBe(0)
})

test('the selection line is a polite live region, so a change of selection is announced', async ({ page }) => {
  await expect(page.getByTestId('selected')).toHaveAttribute('aria-live', 'polite')
})

test('rule 5: numbers are right-aligned with tabular figures', async ({ page }) => {
  for (const column of ['assigned', 'capacity', 'load']) {
    const cell = page.locator(`${rowLocator}[row-id="alpha"] [col-id="${column}"]`)
    await expect(cell).toHaveCSS('justify-content', 'flex-end')
    await expect(cell).toHaveCSS('font-variant-numeric', 'tabular-nums')
  }
})

test('rule 5: no header is truncated and no blank space sits right of the last column', async ({ page }) => {
  await page.evaluate(() => document.fonts.ready)
  await expect.poll(async () => page.locator('.ag-header-cell-text').evaluateAll(
    headers => headers.filter(header => header.scrollWidth > header.clientWidth).map(header => header.textContent),
  )).toEqual([])
  const gap = await page.locator('.ag-root-wrapper').evaluate((grid) => {
    const lastCell = [...grid.querySelectorAll('.ag-row[row-id="alpha"] .ag-cell')]
      .sort((a, b) => b.getBoundingClientRect().right - a.getBoundingClientRect().right)[0]!
    return grid.getBoundingClientRect().right - lastCell.getBoundingClientRect().right
  })
  // The grid's own 1px border is the only thing allowed there.
  expect(Math.abs(gap)).toBeLessThanOrEqual(1)
})

test('the load column holds the right percentages', async ({ page }) => {
  // Assigned hours over capacity hours, rounded: 32/40, 38/40, 46/40, 28/40, 41/40 (102.5 rounds up).
  await expect(page.locator('.ag-row [col-id="load"]')).toHaveText(['80', '95', '115', '70', '103'])
})

test.describe('at phone width', () => {
  test.use({ viewport: { width: 390, height: 900 } })

  test('rule 5: no header is truncated, and the page itself does not scroll sideways', async ({ page }) => {
    await page.evaluate(() => document.fonts.ready)
    await expect.poll(async () => page.locator('.ag-header-cell-text').evaluateAll(
      headers => headers.filter(header => header.scrollWidth > header.clientWidth).map(header => header.textContent),
    )).toEqual([])
    expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0)
  })

  test('rule 7: the chart stacks under its grid', async ({ page }) => {
    const grid = (await page.locator('.ag-root-wrapper').boundingBox())!
    const chart = (await page.locator('canvas').boundingBox())!
    expect(chart.y).toBeGreaterThanOrEqual(grid.y + grid.height)
  })
})

test('an editable cell is marked editable, and an edit reaches the status', async ({ page }) => {
  const assigned = page.locator(`${rowLocator}[row-id="delta"] [col-id="assigned"]`)
  await expect(assigned).toHaveClass(/ds-editable/)
  await assigned.click()
  await page.keyboard.press('ControlOrMeta+a')
  await page.keyboard.type('44')
  await page.keyboard.press('Enter')
  await expect(page.locator(`${rowLocator}[row-id="delta"] [col-id="status"]`)).toHaveText('Over capacity')
  await expect(page.locator(`${rowLocator}[row-id="delta"] [col-id="load"]`)).toHaveText('110')
})

for (const mode of ['light', 'dark']) {
  test(`an editable cell shows a tint a read-only cell doesn't, in ${mode}`, async ({ page }) => {
    if (mode === 'dark')
      await goToDark(page)
    await page.mouse.move(0, 0)
    const background = (column: string) => cell(page, 'delta', column).evaluate(element => getComputedStyle(element).backgroundColor)
    const editable = await background('assigned')
    expect(editable).not.toBe('rgba(0, 0, 0, 0)')
    expect(editable).not.toBe(await background('capacity'))
  })
}

test('at exactly 90% and 100% the status is Tight, as the help text says', async ({ page }) => {
  for (const [hours, load] of [['36', '90'], ['40', '100']] as const) {
    await setAssigned(page, 'delta', hours)
    await expect(cell(page, 'delta', 'load')).toHaveText(load)
    await expect(cell(page, 'delta', 'status')).toHaveText('Tight')
  }
})

test('the status follows the Load % on screen, so a load shown as 90 reads Tight, and one hour over reads Over', async ({ page }) => {
  // 179 / 200 is 89.5%, shown as 90. 202 / 201 is 100.497%: over capacity, so shown as 101.
  await setCapacity(page, '200')
  await setAssigned(page, 'delta', '179')
  await expect(cell(page, 'delta', 'load')).toHaveText('90')
  await expect(cell(page, 'delta', 'status')).toHaveText('Tight')

  await setCapacity(page, '201')
  await setAssigned(page, 'delta', '202')
  await expect(cell(page, 'delta', 'load')).toHaveText('101')
  await expect(cell(page, 'delta', 'status')).toHaveText('Over capacity')
})

test('a team over capacity reads Over and never shows 100: 251 of 250 hours shows 101', async ({ page }) => {
  await setCapacity(page, '250')
  await setAssigned(page, 'delta', '251')
  await expect(cell(page, 'delta', 'load')).toHaveText('101')
  await expect(cell(page, 'delta', 'status')).toHaveText('Over capacity')
})

test('Assigned takes whole hours, so the cell and its Load % agree', async ({ page }) => {
  await setAssigned(page, 'alpha', '32.5')
  await expect(page.locator('.ag-cell-inline-editing')).toHaveCount(0)
  const shown = Number(await cell(page, 'alpha', 'assigned').textContent())
  expect(Number.isInteger(shown)).toBe(true)
  await expect(cell(page, 'alpha', 'load')).toHaveText(String(Math.round((shown * 100) / 40)))
})
