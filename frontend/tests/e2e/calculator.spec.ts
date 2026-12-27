import { expect, test } from '@playwright/test'

// The calculator look's layout checks, which need a real browser: the unit tests in tests/unit/calculator.test.ts
// cover its behaviour.

test.describe('at phone width', () => {
  test.use({ viewport: { width: 390, height: 900 } })

  test('the app bar keeps its controls on one row, the language switch included', async ({ page }) => {
    await page.goto('/')
    const controls = page.getByTestId('shell-controls').locator(':scope > *')
    await expect(page.getByRole('group', { name: 'Interface language' })).toBeVisible()
    // One row: every control's middle on the same line. Their tops differ by a pixel, because the language switch is
    // 44px tall and the Dark and Motion buttons 42px, centred on each other; a second row would move a middle by 42px.
    const middles = await controls.evaluateAll(items => items.map((item) => {
      const box = item.getBoundingClientRect()
      return box.top + box.height / 2
    }))
    expect(Math.max(...middles) - Math.min(...middles)).toBeLessThan(2)
    const right = await controls.evaluateAll(items => Math.max(...items.map(item => item.getBoundingClientRect().right)))
    expect(right).toBeLessThanOrEqual(390)
  })

  test('the answer card keeps its height when the over-the-horizon chip comes and goes', async ({ page }) => {
    await page.goto('/')
    const card = page.getByTestId('answer-card')
    await page.getByRole('button', { name: 'One shift less' }).click()
    await expect(page.getByTestId('over-chip')).toBeVisible()
    const tall = await card.evaluate(el => el.getBoundingClientRect().height)
    await page.getByRole('button', { name: 'One shift more' }).click()
    await expect(page.getByTestId('over-chip')).toHaveCount(0)
    expect(await card.evaluate(el => el.getBoundingClientRect().height)).toBe(tall)
  })
})

test('the slim answer bar shows once the big number scrolls out of view', async ({ page }) => {
  await page.goto('/')
  const slim = page.locator('.slim')
  await expect(slim).not.toHaveClass(/show/)
  await page.getByRole('heading', { name: 'The math behind every number' }).scrollIntoViewIfNeeded()
  await expect(slim).toHaveClass(/show/)
  await expect(slim.getByRole('button')).toContainText('9.4')

  // After the order is cleared and entered again, the new number is watched too.
  await page.getByRole('button', { name: 'Start my own order' }).click()
  await page.getByLabel('Item').fill('Shirt')
  await page.getByLabel('Quantity, pcs').fill('900')
  await page.getByLabel('Minutes per piece').fill('2.5')
  await page.getByRole('heading', { name: 'The math behind every number' }).scrollIntoViewIfNeeded()
  await expect(slim).toHaveClass(/show/)
})

test('the motion switch turns every animation off', async ({ page }) => {
  await page.goto('/')
  await page.getByRole('button', { name: 'Motion', exact: true }).click()
  await expect(page.locator('html')).toHaveAttribute('data-motion', 'off')
  await expect(page.getByTestId('order-line').first()).toHaveCSS('animation-name', 'none')
})

test.describe('on a device set to reduced motion', () => {
  test.use({ reducedMotion: 'reduce' })

  test('the motion switch starts off', async ({ page }) => {
    await page.goto('/')
    await expect(page.locator('html')).toHaveAttribute('data-motion', 'off')
    await expect(page.getByRole('button', { name: 'Motion', exact: true })).toHaveAttribute('aria-pressed', 'false')
  })
})

test.describe('at the narrowest phone width', () => {
  test.use({ viewport: { width: 320, height: 800 } })

  for (const language of ['English', 'Spanish']) {
    test(`the page never scrolls sideways, in ${language}`, async ({ page }) => {
      await page.goto('/')
      if (language === 'Spanish')
        await page.getByRole('button', { name: 'Spanish' }).click()
      await expect(page.getByTestId('answer-value')).toBeVisible()
      const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
      expect(overflow).toBe(0)
    })
  }
})
