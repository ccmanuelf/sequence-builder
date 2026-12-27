import type { Page } from '@playwright/test'
import { readFileSync } from 'node:fs'
import { expect, test } from '@playwright/test'

// The User Guide in the real build: opened from the app bar, in English and in Spanish, every section found by the
// texts in the language files, and at a phone's width with no sideways scroll. The guide is static help with no
// backend (CLAUDE.md › User Guide); its worked examples are checked against the code in tests/unit/guide.test.ts.

interface Section { title: string, [key: string]: unknown }
interface Messages {
  guide: { button: string, heading: string, back: string, sections: Record<string, Section> }
  products: { heading: string }
}

const messages: Record<'en' | 'es', Messages> = {
  en: JSON.parse(readFileSync(new URL('../../src/locales/en.json', import.meta.url), 'utf-8')),
  es: JSON.parse(readFileSync(new URL('../../src/locales/es.json', import.meta.url), 'utf-8')),
}

// vue-i18n writes a literal brace as {'{'} in the message file; the page shows the brace itself.
function rendered(text: string) {
  return text.replace(/\{'([^']*)'\}/g, '$1')
}

async function openIn(page: Page, language: 'en' | 'es') {
  await page.addInitScript(value => localStorage.setItem('language', value), language)
  await page.goto('/#products')
  const button = page.getByRole('button', { name: messages[language].guide.button, exact: true })
  await expect(button).toHaveAttribute('aria-pressed', 'false')
  await button.click()
  await expect(button).toHaveAttribute('aria-pressed', 'true')
  await expect(page.getByRole('heading', { level: 2, name: messages[language].guide.heading, exact: true })).toBeFocused()
  return button
}

for (const language of ['en', 'es'] as const) {
  const words = messages[language]

  test(`the guide opens from the app bar and shows each section, in ${language}`, async ({ page }) => {
    const button = await openIn(page, language)
    await expect(page.getByRole('heading', { name: words.products.heading, exact: true })).toBeHidden()

    for (const [id, section] of Object.entries(words.guide.sections)) {
      const shown = page.getByTestId(`guide-section-${id}`)
      await expect(shown.getByRole('heading', { level: 3, name: section.title, exact: true })).toBeVisible()
      for (const [key, text] of Object.entries(section)) {
        if (/^p\d+$/.test(key) || key.startsWith('example'))
          await expect(shown.getByText(rendered(text as string), { exact: true }), `${id}.${key}`).toBeVisible()
      }
    }
    const rows = Object.values((words.guide.sections.editor!.table as { rows: Record<string, { typed: string, shown: string }> }).rows)
    const table = page.getByTestId('guide-table')
    await expect(table.locator('tbody tr')).toHaveCount(rows.length)
    for (const [i, row] of rows.entries()) {
      const cells = table.locator('tbody tr').nth(i).locator('td')
      await expect(cells.nth(0)).toHaveText(row.typed)
      await expect(cells.nth(1)).toHaveText(row.shown)
    }

    await page.getByRole('button', { name: words.guide.back, exact: true }).click()
    await expect(page.getByTestId('user-guide')).toHaveCount(0)
    await expect(page.getByRole('heading', { name: words.products.heading, exact: true })).toBeVisible()
    await expect(button).toHaveAttribute('aria-pressed', 'false')
    await expect(button).toBeFocused()
  })
}

test('steps added but not saved are still in the editor after the guide is read', async ({ page }) => {
  await page.goto('/#products')
  await page.getByLabel('Product name').fill('Guide tee')
  await page.getByLabel('First phase').selectOption('assembly')
  await page.getByLabel('First step').fill('Join shoulders')
  await page.getByRole('button', { name: 'Machine', exact: true }).click()
  await page.getByLabel('Basic minutes').fill('0.25')
  await page.getByRole('button', { name: 'Save version 1' }).click()
  await expect(page.getByTestId('product-heading')).toHaveText('Guide tee')
  await page.getByRole('button', { name: 'Edit steps' }).click()
  await page.getByRole('button', { name: 'Add a step' }).click()
  const added = page.getByTestId('step-grid').locator('[row-id="S20"]')
  await expect(added).toHaveCount(1)

  await page.getByRole('button', { name: 'Guide', exact: true }).click()
  await expect(page.getByTestId('step-editor')).toBeHidden()
  await page.getByRole('button', { name: 'Back to the app', exact: true }).click()
  await expect(page.getByTestId('step-editor')).toBeVisible()
  await expect(added).toHaveCount(1)
})

test.describe('at phone width', () => {
  test.use({ viewport: { width: 390, height: 900 } })

  for (const language of ['en', 'es'] as const) {
    test(`the guide and the app bar fit without sideways scroll, in ${language}`, async ({ page }) => {
      await openIn(page, language)
      await expect(page.getByTestId('guide-table')).toBeVisible()
      await expect(page.getByTestId('session')).toBeVisible()
      expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0)

      // Every control in the app bar sits inside the screen and on no other; the session words take their own line,
      // and the buttons keep one row under them.
      const boxes = await page.getByTestId('shell-controls').evaluate(controls => [...controls.children].map((item) => {
        const box = item.getBoundingClientRect()
        return { id: item.getAttribute('data-testid') ?? item.textContent?.trim() ?? '', left: box.left, right: box.right, top: box.top, bottom: box.bottom }
      }))
      expect(boxes.length).toBe(5)
      const width = await page.evaluate(() => window.innerWidth)
      for (const box of boxes) {
        expect(box.left, box.id).toBeGreaterThanOrEqual(0)
        expect(box.right, box.id).toBeLessThanOrEqual(width)
      }
      for (const [i, a] of boxes.entries()) {
        for (const b of boxes.slice(i + 1)) {
          const apart = a.right <= b.left || b.right <= a.left || a.bottom <= b.top || b.bottom <= a.top
          expect(apart, `${a.id} and ${b.id} overlap`).toBe(true)
        }
      }
      const middle = (box: { top: number, bottom: number }) => (box.top + box.bottom) / 2
      const session = boxes.find(box => box.id === 'session')!
      const buttons = boxes.filter(box => box !== session)
      for (const box of buttons) {
        expect(box.top, box.id).toBeGreaterThanOrEqual(session.bottom)
        expect(Math.abs(middle(box) - middle(buttons[0]!)), box.id).toBeLessThanOrEqual(1)
      }
    })
  }
})
