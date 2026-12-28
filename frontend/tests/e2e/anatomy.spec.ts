import type { Page } from '@playwright/test'
import { fileURLToPath } from 'node:url'
import { expect, test } from '@playwright/test'

// The Anatomy reveal's manual path in the real build, through the real backend and its database (SPEC S6, AC10), with no
// engineer role and the AI draft off, as it is by default: in English, a draft version's parts map takes a picture, a
// part drawn on it by dragging, named, with its phase and a starter step, and saves version 2; in Spanish at a phone's
// width, a parts map starts a new product, a part covering the whole picture, and saves its version 1. The picture is a
// made-up drawing of a shirt (tests/e2e/fixtures/shirt.png, 320 × 240). Every figure shown is the backend's
// (backend/app/anatomy.py), worked by hand in backend/tests/test_anatomy.py: the starter step "Trim threads" (SMV 0.241,
// manual) at 15% is 0.241 ÷ 1.15 = 0.20957; "Hem the bottom" (SMV 0.389, machine-sewn) at 15% + 5% is
// 0.389 ÷ 1.2 = 0.32417. Nothing here releases a version.

const PICTURE = fileURLToPath(new URL('./fixtures/shirt.png', import.meta.url))
const sideways = (page: Page) => page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)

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

// Uploads the picture and waits until it is drawn, so a drag on it has a size to measure.
async function uploadPicture(page: Page) {
  await expect(page.getByTestId('anatomy-file')).toBeVisible()
  await page.getByTestId('anatomy-file').setInputFiles(PICTURE)
  const upload = page.getByTestId('anatomy-upload')
  await expect(upload).toBeEnabled()
  await upload.click()
  const picture = page.getByTestId('anatomy-frame').locator('img')
  await expect(picture).toBeVisible()
  await expect.poll(() => picture.evaluate(img => (img as HTMLImageElement).naturalWidth)).toBe(320)
}

test('a planner marks a part on a picture and saves its step tagged estimated, in English', async ({ page }) => {
  await newDraft(page, 'Anatomy tee')
  await page.getByTestId('anatomy-button').click()
  await expect(page.getByRole('heading', { level: 4, name: 'Anatomy reveal', exact: true })).toBeVisible()
  const start = page.getByRole('button', { name: 'Start a parts map of version 1', exact: true })
  await expect(start).toBeEnabled()
  await start.click()
  await uploadPicture(page)
  // The AI draft is off by default: only the manual path shows.
  await expect(page.getByTestId('anatomy-ai')).toHaveCount(0)

  // A drag across the picture marks part 1's box.
  const draw = page.getByTestId('anatomy-draw')
  const area = (await draw.boundingBox())!
  await page.mouse.move(area.x + area.width * 0.1, area.y + area.height * 0.2)
  await page.mouse.down()
  await page.mouse.move(area.x + area.width * 0.4, area.y + area.height * 0.6, { steps: 5 })
  await page.mouse.up()
  const part = page.getByRole('region', { name: 'Part 1, on picture 1', exact: true })
  await expect(part).toBeVisible()
  await expect(page.getByTestId('anatomy-box-1')).toBeVisible()

  await part.getByLabel('Part name, part 1', { exact: true }).fill('Hem')
  await part.getByLabel('Phase, part 1', { exact: true }).selectOption('assembly')
  await part.getByLabel('Library step, part 1', { exact: true }).selectOption('starter:r04')
  const add = part.getByRole('button', { name: 'Add the step to part 1', exact: true })
  await expect(add).toBeEnabled()
  await add.click()
  await expect(part.getByRole('listitem').locator('span')).toHaveText(['Trim threads'])
  const keep = page.getByTestId('anatomy-save-parts')
  await expect(keep).toBeEnabled()
  await keep.click()
  await expect(part.getByTestId('part-basic-1')).toHaveText('Part 1\'s basic minutes = ((0.20957)) = 0.20957')

  const save = page.getByRole('button', { name: 'Save version 2 with these parts', exact: true })
  await expect(save).toBeEnabled()
  await save.click()
  await expect(page.getByTestId('anatomy-saved')).toHaveText('Version 2 saved: draft steps tagged estimated, 1; parts, 1.')
  await expect(page.locator('#shown-heading')).toHaveText(/2$/)

  // Through the real storage: version 2 holds the pick as a step tagged estimated after version 1's step; the map is
  // frozen with the part's op id, and its picture is kept.
  const file = await page.request.get('/api/products/anatomy-tee/versions/2').then(answer => answer.json())
  expect(file.sequence.based_on_version).toBe(1)
  const steps = file.operations.map((op: { method: string, source: string, basic_time_min: number }) => [op.method, op.source, op.basic_time_min])
  expect(steps).toEqual([['typed', 'entered', 0.25], ['estimate', 'estimated', 0.20957]])
  const [map] = await page.request.get('/api/products/anatomy-tee/anatomies').then(answer => answer.json()) as { id: number, status: string, parts: { op_ids: string[], box: { x: number, w: number } }[] }[]
  expect(map!.status).toBe('saved')
  expect(map!.parts[0]!.op_ids).toEqual([file.operations[1].op_id])
  expect(map!.parts[0]!.box.x).toBeCloseTo(0.1, 1)
  expect(map!.parts[0]!.box.w).toBeCloseTo(0.3, 1)
  const picture = await page.request.get(`/api/anatomies/${map!.id}/pictures/1`)
  expect(picture.status()).toBe(200)
  expect(picture.headers()['content-type']).toBe('image/png')
})

test.describe('at phone width', () => {
  test.use({ viewport: { width: 390, height: 900 } })

  test('a parts map starts a new product in Spanish with no sideways scroll', async ({ page }) => {
    await page.goto('/#products')
    await page.evaluate(() => localStorage.setItem('language', 'es'))
    await page.reload()
    const open = page.getByRole('button', { name: 'Revelado de anatomía de un producto nuevo', exact: true })
    await expect(open).toBeEnabled()
    await open.click()
    await expect(page.getByRole('heading', { level: 4, name: 'Revelado de anatomía', exact: true })).toBeVisible()
    const panel = page.getByTestId('anatomy-panel')
    await panel.getByLabel('Nombre del producto nuevo', { exact: true }).fill('Tee anatomía')
    const start = page.getByRole('button', { name: 'Iniciar un mapa de partes de este producto nuevo', exact: true })
    await expect(start).toBeEnabled()
    await start.click()
    await uploadPicture(page)
    expect(await sideways(page)).toBeLessThanOrEqual(0)

    const whole = page.getByRole('button', { name: 'Marcar toda la imagen 1 como una parte', exact: true })
    await expect(whole).toBeEnabled()
    await whole.click()
    const part = page.getByRole('region', { name: 'Parte 1, en la imagen 1', exact: true })
    await expect(part).toBeVisible()
    await part.getByLabel('Nombre de la parte, parte 1', { exact: true }).fill('Bajo')
    await part.getByLabel('Fase, parte 1', { exact: true }).selectOption('hemming')
    await part.getByLabel('Paso de biblioteca, parte 1', { exact: true }).selectOption('starter:r17')
    const add = part.getByRole('button', { name: 'Agregar el paso a la parte 1', exact: true })
    await expect(add).toBeEnabled()
    await add.click()
    const keep = page.getByRole('button', { name: 'Guardar las partes', exact: true })
    await expect(keep).toBeEnabled()
    await keep.click()
    await expect(part.getByTestId('part-basic-1')).toHaveText('Minutos básicos de la parte 1 = ((0,32417)) = 0,32417')
    expect(await sideways(page)).toBeLessThanOrEqual(0)

    const save = page.getByRole('button', { name: 'Guardar Tee anatomía como versión 1', exact: true })
    await expect(save).toBeEnabled()
    await save.click()
    // The saved product opens, with version 1 holding the pick as a draft step tagged estimated.
    await expect(page.getByTestId('product-heading')).toHaveText('Tee anatomía')
    const file = await page.request.get('/api/products/tee-anatomia/versions/1').then(answer => answer.json())
    expect(file.phases).toEqual([{ key: 'hemming', name: 'Dobladillo' }])
    expect(file.operations.map((op: { operation: string, method: string, source: string, basic_time_min: number }) => [op.operation, op.method, op.source, op.basic_time_min]))
      .toEqual([['Dobladillar el bajo', 'estimate', 'estimated', 0.32417]])
    expect(await sideways(page)).toBeLessThanOrEqual(0)
  })
})
