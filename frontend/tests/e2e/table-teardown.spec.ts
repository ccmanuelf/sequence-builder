import type { Locator, Page } from '@playwright/test'
import { fileURLToPath } from 'node:url'
import { expect, test } from '@playwright/test'

// The table-mode teardown's floor path in the real build, through the real backend, its database and its videos folder
// (SPEC S5, AC6, AC10), with no engineer role: in English, a draft version's teardown adds two seams as sewing steps
// tagged derived, the first followed by its starter handling step, and saves version 2; in Spanish at a phone's width, a teardown starts a new product and saves its
// version 1. The video is the Self-doc study's test video (tests/e2e/fixtures/cycles.webm, 6 seconds), uploaded through
// the same capture; each seam is marked on playback at a set time (seeked, then marked), with its still. Every figure
// shown is the backend's (backend/app/teardowns.py), worked by hand in backend/tests/test_teardowns.py: a 20 in seam,
// guide M, stop A, 12 stitches per inch at 4000 RPM, banded by RPM, at MTM100, is 140.6 TMU, 0.08436 GSD minutes;
// with the starter step "Trim threads" (SMV 0.241, manual, at 15%) it adds 0.241 ÷ 1.15 = 0.20957, so 0.29393 basic
// minutes, saved as a GSD step of 0.08436 followed by a "Trim threads" step of 0.20957; a 50.8 cm seam at 5 stitches per cm, otherwise the same, is 147.81 TMU, 0.088686 minutes. No GSD library is
// loaded here, so the starter library gives the handling. Nothing here releases a version.

const VIDEO = fileURLToPath(new URL('./fixtures/cycles.webm', import.meta.url))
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

// Moves the video to a time and waits until the frame there is shown, so the mark and its still are taken there.
async function seek(page: Page, time: number) {
  await page.getByTestId('teardown-video').evaluate(async (video: HTMLVideoElement, at: number) => {
    if (video.readyState < 1)
      await new Promise(done => video.addEventListener('loadedmetadata', done, { once: true }))
    await new Promise((done) => {
      video.addEventListener('seeked', done, { once: true })
      video.currentTime = at
    })
    if (video.readyState < 2)
      await new Promise(done => video.addEventListener('canplay', done, { once: true }))
  }, time)
}

interface Labels {
  start: string
  mark: string
  marks: (n: number) => string
  seam: (n: number, at: string) => string
  field: (name: string, n: number) => string
  names: { operation: string, phase: string, length: string, unit: string, rpm: string, density: string, guide: string, stop: string, starter: string }
  addStarter: (n: number) => string
  fill: (n: number) => string
}

const english: Labels = {
  start: 'Start a teardown of version 1',
  mark: 'Mark a seam',
  marks: n => `Seams marked: ${n}. Each mark keeps a still; fill in each seam below.`,
  seam: (n, at) => `Seam ${n}, marked at ${at} s`,
  field: (name, n) => `${name}, seam ${n}`,
  names: { operation: 'Step name', phase: 'Phase', length: 'Measured length', unit: 'Unit', rpm: 'RPM', density: 'Stitches per unit', guide: 'Guide', stop: 'Stop', starter: 'Handling from the starter library' },
  addStarter: n => `Add the starter step to seam ${n}`,
  fill: n => `Save seam ${n}'s details`,
}

const spanish: Labels = {
  start: 'Iniciar un despiece de este producto nuevo',
  mark: 'Marcar una costura',
  marks: n => `Costuras marcadas: ${n}. Cada marca guarda una imagen fija; complete cada costura abajo.`,
  seam: (n, at) => `Costura ${n}, marcada en ${at} s`,
  field: (name, n) => `${name}, costura ${n}`,
  names: { operation: 'Nombre del paso', phase: 'Fase', length: 'Longitud medida', unit: 'Unidad', rpm: 'RPM', density: 'Puntadas por unidad', guide: 'Guía', stop: 'Paro', starter: 'Manejo de la biblioteca inicial' },
  addStarter: n => `Agregar el paso inicial a la costura ${n}`,
  fill: n => `Guardar los datos de la costura ${n}`,
}

// Uploads the test video and marks a seam at each time, waiting for each seam's region and its still.
async function uploadAndMark(page: Page, labels: Labels, times: number[], decimal: '.' | ',') {
  await expect(page.getByTestId('teardown-file')).toBeVisible()
  await page.getByTestId('teardown-file').setInputFiles(VIDEO)
  const upload = page.getByTestId('teardown-upload')
  await expect(upload).toBeEnabled()
  await upload.click()
  await expect(page.getByTestId('teardown-video')).toBeVisible()
  const mark = page.getByRole('button', { name: labels.mark, exact: true })
  for (const [i, time] of times.entries()) {
    await seek(page, time)
    await expect(mark).toBeEnabled()
    await mark.click()
    await expect(page.getByTestId('teardown-marks')).toHaveText(labels.marks(i + 1))
    const region = page.getByRole('region', { name: labels.seam(i + 1, String(time).replace('.', decimal)), exact: true })
    await expect(region).toBeVisible()
    await expect(region.locator('img')).toHaveCount(1)
  }
}

interface SeamInput { operation: string, phase: string, length: string, unit: 'in' | 'cm', rpm: string, density: string, starter?: string }

// Types one seam's details inside its own region and saves them.
async function fillSeam(region: Locator, labels: Labels, n: number, seam: SeamInput) {
  const field = (name: string) => region.getByLabel(labels.field(name, n), { exact: true })
  await field(labels.names.operation).fill(seam.operation)
  await field(labels.names.phase).selectOption(seam.phase)
  await field(labels.names.length).fill(seam.length)
  await field(labels.names.unit).selectOption(seam.unit)
  await field(labels.names.rpm).fill(seam.rpm)
  await field(labels.names.density).fill(seam.density)
  await field(labels.names.guide).selectOption('M')
  await field(labels.names.stop).selectOption('A')
  if (seam.starter) {
    await field(labels.names.starter).selectOption(seam.starter)
    const add = region.getByRole('button', { name: labels.addStarter(n), exact: true })
    await expect(add).toBeEnabled()
    await add.click()
  }
  const fill = region.getByRole('button', { name: labels.fill(n), exact: true })
  await expect(fill).toBeEnabled()
  await fill.click()
}

test('a supervisor\'s teardown adds the seams as draft steps tagged derived and deletes the video, in English', async ({ page }) => {
  await newDraft(page, 'Teardown tee')
  await page.getByTestId('teardown-button').click()
  await expect(page.getByRole('heading', { level: 4, name: 'Table-mode teardown', exact: true })).toBeVisible()
  const start = page.getByRole('button', { name: english.start, exact: true })
  await expect(start).toBeEnabled()
  await start.click()
  await uploadAndMark(page, english, [1, 2.5], '.')

  const first = page.getByRole('region', { name: english.seam(1, '1'), exact: true })
  await fillSeam(first, english, 1, { operation: 'Close the side seam', phase: 'assembly', length: '20', unit: 'in', rpm: '4000', density: '12', starter: 'r04' })
  await expect(first.getByTestId('seam-basic-1')).toHaveText('Basic minutes = ((0.08436) + (0.20957)) = 0.29393')
  const second = page.getByRole('region', { name: english.seam(2, '2.5'), exact: true })
  await fillSeam(second, english, 2, { operation: 'Hem the bottom', phase: 'assembly', length: '50.8', unit: 'cm', rpm: '4000', density: '5' })
  await expect(second.getByTestId('seam-basic-2')).toHaveText('Basic minutes = ((0.088686)) = 0.088686')

  const save = page.getByRole('button', { name: 'Save version 2 with these seams', exact: true })
  await expect(save).toBeEnabled()
  await save.click()
  await expect(page.getByTestId('teardown-saved')).toHaveText('Version 2 saved with 3 draft steps (seams: 2); the video was deleted.')
  await expect(page.locator('#shown-heading')).toHaveText(/2$/)
  await expect(page.getByTestId('teardown-video')).toHaveCount(0)

  // Through the real storage: version 2 holds the two seams as GSD steps tagged derived, the first followed by its
  // handling step, after version 1's step; the video is gone; the stills are kept.
  const file = await page.request.get('/api/products/teardown-tee/versions/2').then(answer => answer.json())
  expect(file.sequence.based_on_version).toBe(1)
  const steps = file.operations.map((op: { op_id: string, method: string, source: string, basic_time_min: number }) => [op.method, op.source, op.basic_time_min])
  expect(steps).toEqual([['typed', 'entered', 0.25], ['GSD', 'derived', 0.08436], ['estimate', 'estimated', 0.20957], ['GSD', 'derived', 0.088686]])
  const [teardown] = await page.request.get('/api/products/teardown-tee/teardowns').then(answer => answer.json()) as { id: number }[]
  expect((await page.request.get(`/api/teardowns/${teardown!.id}/video`)).status()).toBe(404)
  const still = await page.request.get(`/api/teardowns/${teardown!.id}/stills/2`)
  expect(still.status()).toBe(200)
  expect(still.headers()['content-type']).toBe('image/jpeg')
})

test.describe('at phone width', () => {
  test.use({ viewport: { width: 390, height: 900 } })

  test('a teardown starts a new product in Spanish with no sideways scroll', async ({ page }) => {
    await page.goto('/#products')
    await page.evaluate(() => localStorage.setItem('language', 'es'))
    await page.reload()
    const open = page.getByRole('button', { name: 'Despiece de un producto nuevo', exact: true })
    await expect(open).toBeEnabled()
    await open.click()
    await expect(page.getByRole('heading', { level: 4, name: 'Despiece en mesa', exact: true })).toBeVisible()
    await page.getByLabel('Nombre del producto nuevo', { exact: true }).fill('Tee despiece')
    const start = page.getByRole('button', { name: spanish.start, exact: true })
    await expect(start).toBeEnabled()
    await start.click()
    await uploadAndMark(page, spanish, [1], ',')
    expect(await sideways(page)).toBeLessThanOrEqual(0)

    const seam = page.getByRole('region', { name: spanish.seam(1, '1'), exact: true })
    await fillSeam(seam, spanish, 1, { operation: 'Cerrar el costado', phase: 'closure', length: '20', unit: 'in', rpm: '4000', density: '12' })
    await expect(seam.getByTestId('seam-basic-1')).toHaveText('Minutos básicos = ((0,08436)) = 0,08436')
    expect(await sideways(page)).toBeLessThanOrEqual(0)

    const save = page.getByRole('button', { name: 'Guardar Tee despiece como versión 1', exact: true })
    await expect(save).toBeEnabled()
    await save.click()
    // The saved product opens, with version 1 holding the seam as a draft step tagged derived.
    await expect(page.getByTestId('product-heading')).toHaveText('Tee despiece')
    const file = await page.request.get('/api/products/tee-despiece/versions/1').then(answer => answer.json())
    expect(file.phases).toEqual([{ key: 'closure', name: 'Cierre' }])
    expect(file.operations.map((op: { method: string, source: string, basic_time_min: number }) => [op.method, op.source, op.basic_time_min])).toEqual([['GSD', 'derived', 0.08436]])
    expect(await sideways(page)).toBeLessThanOrEqual(0)
  })
})
