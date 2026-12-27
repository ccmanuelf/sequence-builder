import type { Page } from '@playwright/test'
import { expect, test } from '@playwright/test'
import { initialTeams } from '../../src/sample/workload'
import { asCssRgb, goToDark, token } from './helpers'

test.beforeEach(async ({ page }) => {
  await page.goto('/')
  await expect(page.locator('.ag-row')).toHaveCount(5)
})

test('rule 1: one cobalt-filled button on the screen, in light and dark', async ({ page }) => {
  for (const mode of ['light', 'dark']) {
    if (mode === 'dark')
      await goToDark(page)
    await page.mouse.move(0, 0)
    await expect.poll(async () => page.locator('button').evaluateAll((buttons) => {
      const probe = document.createElement('div')
      probe.style.backgroundColor = 'var(--primary)'
      document.body.append(probe)
      const cobalt = getComputedStyle(probe).backgroundColor
      probe.remove()
      return buttons.filter(button => getComputedStyle(button).backgroundColor === cobalt).length
    })).toBe(1)
  }
})

test('the page has exactly one h1, styled as the compact heading', async ({ page }) => {
  const headings = page.locator('h1')
  await expect(headings).toHaveCount(1)
  await expect(headings).toHaveText('Web starter')
  await expect(headings).toHaveCSS('font-size', '16px')
  await expect(headings).toHaveCSS('font-weight', '700')
})

// Rule 10's check repeats rules 1, 2 and 7 in dark mode.
for (const mode of ['light', 'dark']) {
  test(`rule 2: every status shows an icon and a word, in its color, in ${mode}`, async ({ page }) => {
    if (mode === 'dark')
      await goToDark(page)
    const chips = page.locator('.ag-row [data-slot="status-chip"]')
    await expect(chips).toHaveCount(5)
    await expect(chips).toHaveText(['On track', 'Tight', 'Over capacity', 'On track', 'Over capacity'])
    for (const icon of await chips.locator('svg').all())
      await expect(icon).toBeVisible()
    await expect(chips.nth(0)).toHaveCSS('color', asCssRgb(await token(page, '--success')))
    await expect(chips.nth(1)).toHaveCSS('color', asCssRgb(await token(page, '--warning')))
    await expect(chips.nth(2)).toHaveCSS('color', asCssRgb(await token(page, '--destructive')))
  })

  test(`rule 2: a status chip shows an icon and a word on its soft background, and follows the data, in ${mode}`, async ({ page }) => {
    if (mode === 'dark')
      await goToDark(page)
    const chip = page.getByTestId('over-capacity')
    await expect(chip).toHaveText('2 over capacity')
    await expect(chip.locator('svg')).toBeVisible()
    await expect(chip).toHaveCSS('background-color', asCssRgb(await token(page, '--destructive-soft')))
    await expect(chip).toHaveCSS('color', asCssRgb(await token(page, '--destructive')))

    await page.getByRole('button', { name: 'Optimize' }).click()
    await page.getByRole('menuitem', { name: /Even out hours/ }).click()
    await expect(chip).toHaveText('0 over capacity')
    await expect(chip.locator('svg')).toBeVisible()
    await expect(chip).toHaveCSS('background-color', asCssRgb(await token(page, '--success-soft')))
    await expect(chip).toHaveCSS('color', asCssRgb(await token(page, '--success')))
  })
}

test('rule 6: each label sits above its control and points to it', async ({ page }) => {
  const labels = page.locator('[data-slot="label"]')
  await expect(labels).not.toHaveCount(0)
  for (const label of await labels.all()) {
    const id = await label.getAttribute('for')
    expect(id).toBeTruthy()
    const control = page.locator(`[id="${id}"]`)
    await expect(control).toBeVisible()
    await expect(page.getByLabel((await label.textContent())!)).toHaveAttribute('id', id!)
    const labelBox = (await label.boundingBox())!
    const controlBox = (await control.boundingBox())!
    expect(labelBox.y + labelBox.height).toBeLessThanOrEqual(controlBox.y)
  }
})

test('rule 1: only the active tab has an underline, and it is cobalt', async ({ page }) => {
  const cobalt = await page.evaluate(() => {
    const probe = document.createElement('div')
    probe.style.backgroundColor = 'var(--primary)'
    document.body.append(probe)
    const color = getComputedStyle(probe).backgroundColor
    probe.remove()
    return color
  })
  const underline = (name: string) => page.getByRole('tab', { name }).evaluate((tab) => {
    const after = getComputedStyle(tab, '::after')
    return { color: after.backgroundColor, opacity: after.opacity }
  })
  await expect.poll(() => underline('Workload')).toEqual({ color: cobalt, opacity: '1' })
  await expect.poll(async () => (await underline('About this sample')).opacity).toBe('0')

  await page.getByRole('tab', { name: 'About this sample' }).click()
  await expect(page.getByText('Delete src/sample')).toBeVisible()
  await expect.poll(() => underline('About this sample')).toEqual({ color: cobalt, opacity: '1' })
})

test('a single-choice toggle can not be deselected, and its selected item stays neutral', async ({ page }) => {
  const hours = page.getByRole('button', { name: 'Hours', exact: true })
  await expect(hours).toHaveAttribute('data-state', 'on')
  await hours.click()
  await expect(hours).toHaveAttribute('data-state', 'on')
  await page.mouse.move(0, 0)

  await expect(hours).toHaveCSS('background-color', asCssRgb(await token(page, '--muted')))
  await expect(hours).toHaveCSS('color', asCssRgb(await token(page, '--foreground')))
})

test('the primary button applies the capacity to every row, and refuses a bad value', async ({ page }) => {
  await page.getByLabel('Weekly capacity (hours)').fill('50')
  await page.getByRole('button', { name: 'Apply capacity' }).click()
  await expect(page.getByText('Capacity set to 50 hours')).toBeVisible()
  await expect(page.locator('.ag-row[row-id="charlie"] [col-id="capacity"]')).toHaveText('50')
  await expect(page.locator('.ag-row[row-id="charlie"] [col-id="status"]')).toHaveText('Tight')

  await page.getByLabel('Weekly capacity (hours)').fill('0')
  await page.getByRole('button', { name: 'Apply capacity' }).click()
  await expect(page.getByText('Enter a capacity above zero')).toBeVisible()
  await expect(page.locator('.ag-row[row-id="charlie"] [col-id="capacity"]')).toHaveText('50')
})

test('a capacity the app accepts is one its field accepts too', async ({ page }) => {
  const field = page.getByLabel('Weekly capacity (hours)')
  await field.fill('0.5')
  await page.getByRole('button', { name: 'Apply capacity' }).click()
  await expect(page.getByText('Capacity set to 0.5 hours')).toBeVisible()
  expect(await field.evaluate((input: HTMLInputElement) => input.validity.valid)).toBe(true)
})

test('Even out keeps the total when it does not divide evenly', async ({ page }) => {
  // 33 + 38 + 46 + 28 + 41 = 186 hours for five teams: one team gets 38, four get 37.
  const alpha = page.locator('.ag-row[row-id="alpha"] [col-id="assigned"]')
  await alpha.click()
  await page.keyboard.press('ControlOrMeta+a')
  await page.keyboard.type('33')
  await page.keyboard.press('Enter')
  await expect(alpha).toHaveText('33')

  await page.getByRole('button', { name: 'Optimize' }).click()
  await page.getByRole('menuitem', { name: /Even out hours/ }).click()
  await expect(page.locator('.ag-row [col-id="assigned"]')).toHaveText(['38', '37', '37', '37', '37'])
})

test('rule 9: the Optimize menu holds described actions that really change the rows', async ({ page }) => {
  const assigned = (id: string) => page.locator(`.ag-row[row-id="${id}"] [col-id="assigned"]`)
  await page.getByRole('button', { name: 'Optimize' }).click()
  await expect(page.getByText('Moves hours from the busiest team to the least busy one.')).toBeVisible()
  await page.getByRole('menuitem', { name: /Move hours/ }).click()
  await expect(assigned('charlie')).toHaveText('37')
  await expect(assigned('delta')).toHaveText('37')

  await page.getByRole('button', { name: 'Optimize' }).click()
  await page.getByRole('menuitem', { name: /Even out hours/ }).click()
  await expect(assigned('alpha')).toHaveText('37')
  await expect(assigned('echo')).toHaveText('37')
})

test('Reset restores every team and the capacity field', async ({ page }) => {
  const original = initialTeams()
  const column = (name: string) => page.locator(`.ag-row [col-id="${name}"]`)

  await page.locator('.ag-row[row-id="delta"] [col-id="assigned"]').click()
  await page.keyboard.press('ControlOrMeta+a')
  await page.keyboard.type('44')
  await page.keyboard.press('Enter')
  await page.getByLabel('Weekly capacity (hours)').fill('50')
  await page.getByRole('button', { name: 'Apply capacity' }).click()
  await page.getByRole('gridcell', { name: 'Bravo' }).click()
  await expect(column('assigned')).toHaveText(original.map(team => String(team.id === 'delta' ? 44 : team.assigned)))
  await expect(column('capacity')).toHaveText(original.map(() => '50'))

  await page.getByRole('button', { name: 'Reset' }).click()

  await expect(column('assigned')).toHaveText(original.map(team => String(team.assigned)))
  await expect(column('capacity')).toHaveText(original.map(team => String(team.capacity)))
  await expect(page.getByLabel('Weekly capacity (hours)')).toHaveValue('40')
  await expect(page.getByTestId('selected')).toHaveText('No team selected')
})

test('the tooltip explains the statuses on an inverted panel', async ({ page }) => {
  await page.getByRole('button', { name: 'What the statuses mean' }).hover()
  const panel = page.locator('[data-slot="tooltip-content"]')
  await expect(panel).toContainText('On track is below 90% of capacity')
  await expect(panel).toHaveCSS('background-color', asCssRgb(await token(page, '--foreground')))
  await expect(panel).toHaveCSS('color', asCssRgb(await token(page, '--card')))
})

async function capacityFontSize(page: Page) {
  return page.getByLabel('Weekly capacity (hours)').evaluate(input => Number.parseFloat(getComputedStyle(input).fontSize))
}

test.describe('at phone width', () => {
  test.use({ viewport: { width: 390, height: 900 } })

  // iOS Safari zooms the page into a field whose text is 15px or less, and not at 16px or more: Chris Coyier, "16px or
  // Larger Text Prevents iOS Form Zoom", CSS-Tricks, 2021-05-04,
  // https://css-tricks.com/16px-or-larger-text-prevents-ios-form-zoom/ (retrieved 2026-11-11).
  test('a field has at least 16px text, so iOS Safari does not zoom the page when it is focused', async ({ page }) => {
    expect(await capacityFontSize(page)).toBeGreaterThanOrEqual(16)
  })
})

test('on a wide screen, a field keeps the tokens\' 16px body text, as in the approved calculator mock', async ({ page }) => {
  expect(await capacityFontSize(page)).toBe(16)
})
