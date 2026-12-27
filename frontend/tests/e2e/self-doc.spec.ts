import type { Page } from '@playwright/test'
import { fileURLToPath } from 'node:url'
import { expect, test } from '@playwright/test'

// The line-mode Self-doc study's floor path in the real build, through the real backend, its database and its videos
// folder (SPEC S4, AC5, AC10), in English and, at a phone's width, in Spanish, with no engineer role: a version's step
// is studied from a video, here a 6-second WebM of a moving test pattern made for these tests
// (tests/e2e/fixtures/cycles.webm, 48 × 32 pixels at 5 frames a second); each mark is made on playback, with its
// still; the readings, the spread check and the basic minutes are the backend's. Marks are made at set times in the
// video (seeked, then marked; each time a whole number of 1/128 s, so the page sends it exactly): the first 10
// readings spread widely (N' = 11.25, worked out in MARKS below), the count is raised to the 12 cycles offered, two
// more marks are made, and the 12 readings do not spread (N' = 9.375). Approval saves version 2 with the step
// measured and deletes the video, keeping the marks, ratings and stills. Nothing here releases a version.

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
  await page.getByTestId('study-video').evaluate(async (video: HTMLVideoElement, at: number) => {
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

interface Labels { mark: string, more: string, approve: string, saved: (id: string) => string, marks: (n: number, cycles: number) => string, decimal: '.' | ',' }

// The 11 marks of 10 cycles: readings 0.3046875 and 0.4453125 s, then eight of 0.375 s. Σx = 3.75 and each reading's
// distance from the mean of 0.375 s squares to 0.0098876953125 in all, so N' = 1600 × 10 × 0.0098876953125 ÷ 3.75² =
// 11.25, above 10: the app offers 12 cycles. Two more marks 0.375 s apart give 12 readings with the same squares, so
// N' = 1600 × 12 × 0.0098876953125 ÷ 4.5² = 9.375, not above 12.
const MARKS = [0.25, 0.5546875, 1, 1.375, 1.75, 2.125, 2.5, 2.875, 3.25, 3.625, 4]
const MORE = [4.375, 4.75]

// Uploads the video, marks the 11 marks of 10 cycles, takes the 12 cycles offered, marks the two more, and approves.
async function studyTheStep(page: Page, key: string, labels: Labels) {
  await page.getByTestId('study-start').click()
  await expect(page.getByTestId('study-file')).toBeVisible()
  await page.getByTestId('study-file').setInputFiles(VIDEO)
  const upload = page.getByTestId('study-upload')
  await expect(upload).toBeEnabled()
  await upload.click()
  await expect(page.getByTestId('study-video')).toBeVisible()

  const mark = page.getByRole('button', { name: labels.mark, exact: true })
  const marking = async (times: number[], before: number, cycles: number) => {
    for (const [i, time] of times.entries()) {
      await seek(page, time)
      await expect(mark).toBeEnabled()
      await mark.click()
      await expect(page.getByTestId('study-marks')).toHaveText(labels.marks(before + i + 1, cycles))
    }
  }
  await marking(MARKS, 0, 10)
  await expect(mark).toBeDisabled()
  await expect(page.getByTestId('study-readings').locator('tbody tr')).toHaveCount(10)
  await expect(page.getByTestId('study-readings').locator('tbody img')).toHaveCount(10)
  await expect(page.getByTestId('study-wide')).toBeVisible()
  await expect(page.getByTestId('study-even')).toHaveCount(0)

  // More cycles: the mark ending cycle 10 starts cycle 11, and its still is already there.
  await page.getByRole('button', { name: labels.more, exact: true }).click()
  await expect(page.getByTestId('study-marks')).toHaveText(labels.marks(11, 12))
  await expect(page.getByTestId('study-readings').locator('tbody img')).toHaveCount(10)
  await marking(MORE, 11, 12)
  await expect(mark).toBeDisabled()
  await expect(page.getByTestId('study-readings').locator('tbody tr')).toHaveCount(12)
  await expect(page.getByTestId('study-readings').locator('tbody img')).toHaveCount(12)
  await expect(page.getByTestId('study-even')).toBeVisible()
  await expect(page.getByTestId('study-wide')).toHaveCount(0)
  await expect(page.getByTestId('study-approve-why')).toHaveCount(0)

  const studies = await page.request.get(`/api/products/${key}/studies`).then(answer => answer.json()) as { id: number, op_id: string, basic: { basic_min: string } }[]
  expect(studies).toHaveLength(1)
  const [study] = studies
  const shown = await page.getByTestId('study-basic').textContent()
  expect(shown?.trim().endsWith(`= ${study!.basic.basic_min.replace('.', labels.decimal)}`)).toBe(true)

  const approve = page.getByRole('button', { name: labels.approve, exact: true })
  await expect(approve).toBeEnabled()
  await approve.click()
  await expect(page.getByTestId('study-saved')).toHaveText(labels.saved(study!.op_id))
  await expect(page.locator('#shown-heading')).toHaveText(/2$/)

  // Through the real storage: version 2 holds the step timed and measured with the study's minutes; the video is gone;
  // the stills are kept.
  const file = await page.request.get(`/api/products/${key}/versions/2`).then(answer => answer.json())
  const step = file.operations.find((op: { op_id: string }) => op.op_id === study!.op_id)
  expect([step.method, step.source, step.readings, step.basic_time_min]).toEqual(['timed', 'measured', 12, Number(study!.basic.basic_min)])
  expect(file.sequence.based_on_version).toBe(1)
  expect((await page.request.get(`/api/studies/${study!.id}/video`)).status()).toBe(404)
  const still = await page.request.get(`/api/studies/${study!.id}/stills/11`)
  expect(still.status()).toBe(200)
  expect(still.headers()['content-type']).toBe('image/jpeg')
  expect([...(await still.body()).subarray(0, 3)]).toEqual([0xFF, 0xD8, 0xFF])
}

test('a line leader\'s Self-doc study saves the step measured and deletes the video, in English', async ({ page }) => {
  await newDraft(page, 'Study tee')
  await page.getByTestId('study-button').click()
  await expect(page.getByTestId('study-panel')).toBeVisible()
  await expect(page.getByRole('heading', { level: 4, name: 'Self-doc study', exact: true })).toBeVisible()
  await studyTheStep(page, 'study-tee', {
    mark: 'Mark a cycle start',
    more: 'Take 12 cycles',
    approve: 'Approve and save version 2',
    saved: id => `Version 2 saved with ${id} measured; the video was deleted.`,
    marks: (n, cycles) => `Marks: ${n} of ${cycles + 1}. ${cycles} cycles take ${cycles + 1} marks: one at each cycle start, the last one ending cycle ${cycles}.`,
    decimal: '.',
  })
  await expect(page.getByTestId('study-approved')).toHaveText('Approved: saved as version 2, the step measured. The video was deleted; the marks, ratings and stills are kept.')
  await expect(page.getByTestId('study-video')).toHaveCount(0)
})

test.describe('at phone width', () => {
  test.use({ viewport: { width: 390, height: 900 } })

  test('the study runs in Spanish with no sideways scroll', async ({ page }) => {
    await newDraft(page, 'Estudio tee')
    await page.evaluate(() => localStorage.setItem('language', 'es'))
    await page.reload()
    // The reload keeps the products screen; the product is opened again from its row.
    const open = page.getByRole('button', { name: 'Abrir Estudio tee', exact: true })
    await expect(open).toBeEnabled()
    await open.click()
    await expect(page.getByTestId('product-heading')).toHaveText('Estudio tee')
    await page.getByTestId('study-button').click()
    await expect(page.getByRole('heading', { level: 4, name: 'Estudio Self-doc', exact: true })).toBeVisible()
    expect(await sideways(page)).toBeLessThanOrEqual(0)
    await studyTheStep(page, 'estudio-tee', {
      mark: 'Marcar el inicio de un ciclo',
      more: 'Tomar 12 ciclos',
      approve: 'Aprobar y guardar la versión 2',
      saved: id => `Versión 2 guardada con ${id} medido; el video se borró.`,
      marks: (n, cycles) => `Marcas: ${n} de ${cycles + 1}. ${cycles} ciclos llevan ${cycles + 1} marcas: una al inicio de cada ciclo y la última al final del ciclo ${cycles}.`,
      decimal: ',',
    })
    expect(await sideways(page)).toBeLessThanOrEqual(0)
  })
})
