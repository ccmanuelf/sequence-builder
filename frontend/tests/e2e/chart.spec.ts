import type { Page } from '@playwright/test'
import { expect, test } from '@playwright/test'
import { contrast, countPixels, goToDark, hexToRgb, locatePixel, readBars, token } from './helpers'

// Five teams with two bars each: the main bar, then its comparison bar.
const pairs = 10

// Alpha's capacity bar stays at 40 hours, so its drawn height gives the scale for the bar beside it.
async function hoursDrawnForAlpha(page: Page) {
  const [assigned, capacity] = await readBars(page, pairs)
  return (assigned!.height / capacity!.height) * 40
}

// Waits until the chart has really drawn in that mode. readBars only recognises that mode's token colors.
async function chartIn(page: Page, mode: string) {
  if (mode === 'dark')
    await goToDark(page)
  await expect.poll(async () => (await readBars(page, pairs)).length).toBe(pairs)
}

test.beforeEach(async ({ page }) => {
  await page.goto('/')
  await expect(page.locator('canvas')).toBeVisible()
  await page.evaluate(() => document.fonts.ready)
})

// Rule 10's check repeats rules 1, 2 and 7 in dark mode.
for (const mode of ['light', 'dark']) {
  test(`rule 7: bars are neutral by default, and destructive only for a bad status, in ${mode}`, async ({ page }) => {
    await chartIn(page, mode)
    expect((await readBars(page, pairs)).map(bar => bar.kind)).toEqual([
      'main', 'comparison', // Alpha, on track
      'main', 'comparison', // Bravo, tight
      'bad', 'comparison', // Charlie, over capacity
      'main', 'comparison', // Delta, on track
      'bad', 'comparison', // Echo, over capacity
    ])
  })

  test(`rule 7: clicking a bar selects its row, in ${mode}`, async ({ page }) => {
    await chartIn(page, mode)
    const delta = (await readBars(page, pairs))[6]!
    await page.locator('canvas').click({ position: { x: delta.x, y: delta.y } })
    await expect(page.getByTestId('selected')).toHaveText('Selected: Delta')
    await expect(page.locator('.ag-row[row-id="delta"]')).toHaveClass(/ag-row-selected/)
  })

  test(`rule 7: selecting a row colors its bar, in ${mode}`, async ({ page }) => {
    await chartIn(page, mode)
    await page.getByRole('gridcell', { name: 'Alpha' }).click()
    await expect.poll(async () => (await readBars(page, pairs))[0]?.kind).toBe('selected')

    // A bad bar turns cobalt while selected, and goes back to destructive when the selection moves on.
    await page.getByRole('gridcell', { name: 'Charlie' }).click()
    await expect.poll(async () => (await readBars(page, pairs)).map(bar => bar.kind).slice(0, 5)).toEqual([
      'main', 'comparison', 'main', 'comparison', 'selected',
    ])
    await page.getByRole('gridcell', { name: 'Delta' }).click()
    await expect.poll(async () => (await readBars(page, pairs))[4]?.kind).toBe('bad')
  })
}

test('rule 7: the chart sits beside its grid on a wide screen', async ({ page }) => {
  const grid = (await page.locator('.ag-root-wrapper').boundingBox())!
  const chart = (await page.locator('canvas').boundingBox())!
  expect(chart.x).toBeGreaterThanOrEqual(grid.x + grid.width)
})

test('the chart redraws from the tokens when the theme changes', async ({ page }) => {
  await goToDark(page)
  await expect.poll(async () => (await readBars(page, pairs)).length).toBe(pairs)
})

for (const mode of ['light', 'dark']) {
  // 3:1 against the adjacent color: WCAG 2.2, success criterion 1.4.11, Non-text Contrast,
  // https://www.w3.org/TR/WCAG22/#non-text-contrast (retrieved 2026-11-11).
  test(`comparison bars' outline reaches 3:1 against the card, in ${mode}`, async ({ page }) => {
    await chartIn(page, mode)
    const card = hexToRgb(await token(page, '--card'))
    const comparison = (await readBars(page, pairs)).filter(bar => bar.kind === 'comparison')
    for (const bar of comparison) {
      // The strongest pixel at the bar's edge is the outline, whatever antialiasing does around it.
      const best = Math.max(...bar.edge.map(pixel => contrast(pixel, card)))
      expect(best).toBeGreaterThanOrEqual(3)
    }
  })
}

test('editing hours in the grid changes that bar on the canvas', async ({ page }) => {
  await expect.poll(async () => Math.abs((await hoursDrawnForAlpha(page)) - 32)).toBeLessThan(1)

  await page.locator('.ag-row[row-id="alpha"] [col-id="assigned"]').click()
  await page.keyboard.press('ControlOrMeta+a')
  await page.keyboard.type('20')
  await page.keyboard.press('Enter')
  await expect.poll(async () => Math.abs((await hoursDrawnForAlpha(page)) - 20)).toBeLessThan(1)
})

const invalidEdits = [
  { name: 'typing -5', enter: (page: Page) => page.keyboard.type('-5') },
  { name: 'clearing the cell', enter: (page: Page) => page.keyboard.press('Backspace') },
]

for (const edit of invalidEdits) {
  test(`${edit.name} in Assigned leaves the old value in the grid and on the chart`, async ({ page }) => {
    const alpha = page.locator('.ag-row[row-id="alpha"]')
    await alpha.locator('[col-id="assigned"]').click()
    await page.keyboard.press('ControlOrMeta+a')
    await edit.enter(page)
    await page.keyboard.press('Enter')
    // Clicking away ends the edit if Enter did not.
    await page.getByRole('gridcell', { name: 'Delta' }).click()

    await expect(page.locator('.ag-cell-inline-editing')).toHaveCount(0)
    await expect(alpha.locator('[col-id="assigned"]')).toHaveText('32')
    await expect(alpha.locator('[col-id="load"]')).toHaveText('80')
    await expect.poll(async () => Math.abs((await hoursDrawnForAlpha(page)) - 32)).toBeLessThan(1)
  })
}

// The legend sits in the top 30px of the canvas, above the plot.
const legendArea = 30

test('the legend shows both series, and its swatches stay neutral when a bar is selected', async ({ page }) => {
  await expect.poll(() => countPixels(page, '--chart-1', legendArea)).toBeGreaterThan(100)
  expect(await countPixels(page, '--chart-2', legendArea)).toBeGreaterThan(60)

  await page.getByRole('gridcell', { name: 'Alpha' }).click()
  await expect.poll(async () => (await readBars(page, pairs))[0]?.kind).toBe('selected')
  expect(await countPixels(page, '--primary', legendArea)).toBe(0)
  expect(await countPixels(page, '--chart-1', legendArea)).toBeGreaterThan(100)
})

for (const entry of ['--chart-1', '--chart-2']) {
  test(`clicking the legend entry for ${entry} does not hide its series, which rule 7 needs`, async ({ page }) => {
    await expect.poll(async () => (await readBars(page, pairs)).length).toBe(pairs)
    await page.locator('canvas').click({ position: await locatePixel(page, entry, legendArea) })
    await page.evaluate(() => new Promise(requestAnimationFrame))
    await page.evaluate(() => new Promise(requestAnimationFrame))
    expect((await readBars(page, pairs)).length).toBe(pairs)
    // The legend sits outside the plot, so its click selects no row either.
    await expect(page.getByTestId('selected')).toHaveText('No team selected')
  })
}

test('rule 7: a click above a bar, inside its column, selects its row', async ({ page }) => {
  const delta = (await readBars(page, pairs))[6]!
  // 60px down is inside the plot, which starts under the legend, and above Delta's bar of 28 hours on a scale to 50.
  await page.locator('canvas').click({ position: { x: delta.x, y: 60 } })
  await expect(page.getByTestId('selected')).toHaveText('Selected: Delta')
})

test('a click under the plot, on the axis names, selects nothing', async ({ page }) => {
  const delta = (await readBars(page, pairs))[6]!
  const box = (await page.locator('canvas').boundingBox())!
  await page.locator('canvas').click({ position: { x: delta.x, y: box.height - 4 } })
  await page.evaluate(() => new Promise(requestAnimationFrame))
  await expect(page.getByTestId('selected')).toHaveText('No team selected')
})

test('the chart follows its card when the window narrows after loading', async ({ page }) => {
  await expect.poll(async () => (await readBars(page, pairs)).length).toBe(pairs)
  await page.setViewportSize({ width: 390, height: 1400 })
  await expect.poll(async () => {
    const box = (await page.locator('canvas').boundingBox())!
    return box.x + box.width
  }).toBeLessThanOrEqual(390)
  await expect.poll(async () => (await readBars(page, pairs)).length).toBe(pairs)
})

test('a single series has no legend', async ({ page }) => {
  await page.getByRole('button', { name: 'Percent' }).click()
  await expect.poll(async () => (await readBars(page, 5)).length).toBe(5)
  expect(await countPixels(page, '--chart-1', legendArea)).toBe(0)
  expect(await countPixels(page, '--chart-2')).toBe(0)
})

for (const mode of ['light', 'dark']) {
  test(`hovering a bar shows the inverted tooltip panel, which leaves with the pointer, in ${mode}`, async ({ page }) => {
    await chartIn(page, mode)
    const before = await countPixels(page, '--foreground')
    const delta = (await readBars(page, pairs))[6]!

    await page.locator('canvas').hover({ position: { x: delta.x, y: delta.y } })
    await expect.poll(() => countPixels(page, '--foreground')).toBeGreaterThan(before + 1000)

    await page.mouse.move(0, 0)
    await expect.poll(() => countPixels(page, '--foreground')).toBeLessThan(before + 1000)
  })
}

// Counts canvas pixels near a color, either opaque or partly transparent (a shadow over the bare canvas).
async function countNear(page: Page, rgb: [number, number, number], tolerance: number, opaque: boolean) {
  return page.locator('canvas').evaluate((canvas: HTMLCanvasElement, [color, tol, solid]) => {
    const { data } = canvas.getContext('2d')!.getImageData(0, 0, canvas.width, canvas.height)
    let count = 0
    for (let i = 0; i < data.length; i += 4) {
      const alpha = data[i + 3]!
      const kept = solid ? alpha >= 250 : alpha >= 3 && alpha < 250
      if (kept && (color as number[]).every((value, c) => Math.abs(value - data[i + c]!) <= (tol as number)))
        count += 1
    }
    return count
  }, [rgb, tolerance, opaque] as const)
}

test('the tooltip panel adds no border or shadow in the library\'s own colors', async ({ page }) => {
  // ECharts draws a rich-text tooltip with a 1px border in its own gray (neutral30, #b7b9be) and a black shadow,
  // unless told otherwise. Neither is a token. Measured on 2026-11-15 with the border left gray: about 360 more gray pixels
  // on hover, against about 60 from the panel's own antialiased text.
  const gray: [number, number, number] = [0xB7, 0xB9, 0xBE]
  const black: [number, number, number] = [0, 0, 0]
  const delta = (await readBars(page, pairs))[6]!
  const before = [await countNear(page, gray, 10, true), await countNear(page, black, 3, false)]
  await page.locator('canvas').hover({ position: { x: delta.x, y: delta.y } })
  await expect.poll(() => countPixels(page, '--foreground')).toBeGreaterThan(1000)
  const after = [await countNear(page, gray, 10, true), await countNear(page, black, 3, false)]
  expect(after[0]! - before[0]!).toBeLessThan(200)
  expect(after[1]! - before[1]!).toBeLessThan(40)
})

test('hovering a bar does not change its color: tokens.css is the only source of color', async ({ page }) => {
  const delta = (await readBars(page, pairs))[6]!
  await page.locator('canvas').hover({ position: { x: delta.x, y: delta.y } })
  await expect.poll(() => countPixels(page, '--foreground')).toBeGreaterThan(1000)
  expect((await readBars(page, pairs)).map(bar => bar.kind)).toEqual([
    'main', 'comparison', 'main', 'comparison', 'bad', 'comparison', 'main', 'comparison', 'bad', 'comparison',
  ])
})

test('the pointer changes over the plot, where a click selects a row', async ({ page }) => {
  const canvas = page.locator('canvas')
  const delta = (await readBars(page, pairs))[6]!
  await canvas.hover({ position: { x: delta.x, y: delta.y } })
  await expect(canvas).toHaveCSS('cursor', 'pointer')
  await canvas.hover({ position: { x: 2, y: 2 } })
  await expect(canvas).toHaveCSS('cursor', 'default')
})

test('the unit toggle really changes what is drawn', async ({ page }) => {
  await page.getByRole('button', { name: 'Percent' }).click()
  await expect.poll(async () => (await readBars(page, 5)).map(bar => bar.kind)).toEqual([
    'main', 'main', 'bad', 'main', 'bad',
  ])
})
