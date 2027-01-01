import type { StepRow } from '@/lib/steps'
import { afterEach, describe, expect, it } from 'vitest'
import { createApp, h, nextTick } from 'vue'
import { i18n } from '@/i18n'
import en from '@/locales/en.json'
import es from '@/locales/es.json'
import { addStep, ambiguousSteps, isAmbiguous, minutesCell, moveStep, removeStep } from '@/lib/steps'
import UserGuide from '@/screens/UserGuide.vue'

// The User Guide's worked examples are tests (CLAUDE.md › User Guide): each is read from the guide's own text, in
// both languages, and run through the code the step editor uses (src/lib/steps.ts), so changing the guide or the
// code alone fails here. The button names in an example are the editor's own labels, read from the same file.

const languages = { en, es } as const
type Messages = typeof en

interface GuideSection { title: string, [key: string]: unknown }
const sectionsOf = (messages: Messages) => messages.guide.sections as unknown as Record<string, GuideSection>

const blank = { operation: '', phase: '', kind: '', predecessors: '', basic: '', machineRun: '', timeBasis: 'per_piece', method: 'typed', codes: '', tmu: '', mods: '', rpm: '', density: '', lengthUnit: '', machineTool: '', stitchClass: '', calculator: '' }
const rowsFrom = (ids: string[], steps: number[]): StepRow[] => ids.map((op_id, i) => ({ ...blank, op_id, step: steps[i]! }))

// One sentence of an example: its step ids, its other whole numbers, and the button names it quotes.
function read(sentence: string) {
  return {
    ids: sentence.match(/S\d+/g) ?? [],
    numbers: (sentence.replace(/S\d+/g, '').match(/\d+/g) ?? []).map(Number),
    buttons: [...sentence.matchAll(/"([^"]+)"/g)].map(match => match[1]!),
  }
}

const sentences = (text: string) => text.split(/(?<=\.)\s+/)

describe.each(Object.entries(languages))('the guide\'s worked examples, in %s', (locale, messages) => {
  const editor = messages.guide.sections.editor

  it('moving a step: the order and the numbers after the move are what moveStep gives', () => {
    const [before, action, after] = sentences(editor.exampleMove).map(read)
    expect(before!.ids.length).toBeGreaterThan(1)
    expect(before!.numbers).toHaveLength(before!.ids.length)
    const [button] = action!.buttons
    const by = button === messages.editor.moveUp ? -1 : button === messages.editor.moveDown ? 1 : null
    expect(by, `"${button}" is neither move button`).not.toBeNull()

    const moved = moveStep(rowsFrom(before!.ids, before!.numbers), action!.ids[0]!, by as -1 | 1)
    expect(moved.map(row => row.op_id)).toEqual(after!.ids)
    expect(moved.map(row => row.step)).toEqual(after!.numbers)
  })

  it('adding after a removal: the new id and number are what addStep gives', () => {
    const [start, first, second] = sentences(editor.exampleAdd).map(read)
    expect(first!.buttons).toEqual([messages.editor.add])
    expect(second!.buttons).toEqual([messages.editor.remove, messages.editor.add])

    let rows = rowsFrom(start!.ids, start!.ids.map((_, i) => (i + 1) * 10))
    const used = new Set(start!.ids)
    rows = addStep(rows, used)
    expect([rows.at(-1)!.op_id, rows.at(-1)!.step]).toEqual([first!.ids[0], first!.numbers[0]])

    rows = addStep(removeStep(rows, first!.ids[0]!), used)
    expect([rows.at(-1)!.op_id, rows.at(-1)!.step]).toEqual([second!.ids[0], second!.numbers[0]])
  })

  it('the minutes table: each typed text is shown as the guide says, or refused before anything is sent', () => {
    const { rows, refused } = editor.table
    const entries = Object.values(rows)
    expect(entries.some(row => row.shown === refused)).toBe(true)
    expect(entries.some(row => row.shown !== refused)).toBe(true)
    for (const { typed, shown } of entries) {
      const step = { ...blank, op_id: 'S10', step: 10, basic: typed }
      if (shown === refused) {
        expect(isAmbiguous(typed), typed).toBe(true)
        expect(ambiguousSteps([step]), typed).toEqual([{ op_id: 'S10', raw: typed }])
      }
      else {
        expect(isAmbiguous(typed), typed).toBe(false)
        expect(ambiguousSteps([step]), typed).toEqual([])
        expect(minutesCell(typed, locale), typed).toBe(shown)
      }
    }
  })
})

// The lists section names the editor's controls in quotes: each is the control's own label, so renaming one alone fails
// here. Its worked example, the starter library's per-study sums, runs through the backend in
// backend/tests/test_guide_lists.py.
describe.each(Object.entries(languages))('the guide\'s lists section, in %s', (_locale, messages) => {
  it('quotes the labels the page shows', () => {
    const section = messages.guide.sections.lists
    const quoted = [section.p1, section.p2].flatMap(text => [...text.matchAll(/"([^"]+)"/g)].map(match => match[1]))
    expect(quoted).toEqual([messages.editor.other, messages.lists.heading, messages.editor.starterAdd])
  })
})

// The imports section names the panel, the button that opens it and the "Not imported" choice in quotes, by their own
// labels. Its worked example, the embroidery file's quantity per piece, runs through the backend in
// backend/tests/test_guide_imports.py.
describe.each(Object.entries(languages))('the guide\'s imports section, in %s', (_locale, messages) => {
  it('quotes the labels the page shows', () => {
    const quoted = [...messages.guide.sections.imports.p1.matchAll(/"([^"]+)"/g)].map(match => match[1])
    expect(quoted).toEqual([messages.imports.heading, messages.editor.open, messages.imports.notImported])
  })
})

// The front door section names its buttons in quotes, by their own labels, so renaming one alone fails here. Its worked
// example, the basic sample's total and slowest steps, runs through the backend in backend/tests/test_guide_front_door.py,
// as does the exports section's, the sample's first step and total as the CSV export writes them.
describe.each(Object.entries(languages))('the guide\'s front door section, in %s', (_locale, messages) => {
  it('quotes the labels the page shows', () => {
    const section = messages.guide.sections.frontDoor
    const quoted = [section.p1, section.p2].flatMap(text => [...text.matchAll(/"([^"]+)"/g)].map(match => match[1]))
    expect(quoted).toEqual([messages.calc.seeTheMath, messages.frontDoor.loadSamples, messages.frontDoor.toProducts, messages.frontDoor.back])
  })
})

// The Self-doc section names the button that opens a study, the mark button and the "wide spread" tag in quotes, by their
// own labels. Its worked examples, readings from marks, the spread check and basic minutes, run through the backend in
// backend/tests/test_guide_self_doc.py.
describe.each(Object.entries(languages))('the guide\'s Self-doc section, in %s', (_locale, messages) => {
  it('quotes the labels the page shows', () => {
    const section = messages.guide.sections.selfDoc
    const quoted = [section.p1, section.p2].flatMap(text => [...text.matchAll(/"([^"]+)"/g)].map(match => match[1]))
    expect(quoted).toEqual([messages.study.open, messages.study.mark, messages.study.wideTag])
  })
})

// The teardown section names the buttons that start a teardown and the mark button in quotes, by their own labels. Its
// worked example, a seam's GSD minutes plus its starter handling, runs through the backend in
// backend/tests/test_guide_teardown.py.
describe.each(Object.entries(languages))('the guide\'s teardown section, in %s', (_locale, messages) => {
  it('quotes the labels the page shows', () => {
    const section = messages.guide.sections.teardown
    const quoted = [section.p1, section.p2].flatMap(text => [...text.matchAll(/"([^"]+)"/g)].map(match => match[1]))
    expect(quoted).toEqual([messages.teardown.open, messages.teardown.openNew, messages.teardown.mark])
  })
})

// The Anatomy reveal section names the buttons that start a parts map and the AI draft's button in quotes, by their own
// labels. Its worked example, a part's starter steps worked back from their SMVs, runs through the backend in
// backend/tests/test_guide_anatomy.py.
describe.each(Object.entries(languages))('the guide\'s Anatomy reveal section, in %s', (_locale, messages) => {
  it('quotes the labels the page shows', () => {
    const section = messages.guide.sections.anatomy
    const quoted = [section.p1, section.p2, section.p3].flatMap(text => [...text.matchAll(/"([^"]+)"/g)].map(match => match[1]))
    expect(quoted).toEqual([messages.anatomy.open, messages.anatomy.openNew, messages.anatomy.aiDraft])
  })

  it('the team section names the Admin\'s screen by its own heading', () => {
    const quoted = [...messages.guide.sections.team.p2.matchAll(/"([^"]+)"/g)].map(match => match[1])
    expect(quoted).toEqual([messages.team.heading])
  })
})

// The other apps' section names the front door's "Works with the other apps" and the import button in quotes, by their own
// labels, so renaming one alone fails here. It works nothing out, so it has no worked example.
describe.each(Object.entries(languages))('the guide\'s other apps section, in %s', (_locale, messages) => {
  it('quotes the labels the page shows', () => {
    const section = messages.guide.sections.worksWith
    const quoted = [section.p1, section.p2, section.p3].flatMap(text => [...text.matchAll(/"([^"]+)"/g)].map(match => match[1]))
    expect(quoted).toEqual([messages.worksWith.heading, messages.imports.heading])
  })
})

describe('the guide\'s sections', () => {
  it('are the same in both languages, in the same order, each with a title and at least one paragraph', () => {
    const enSections = sectionsOf(en)
    const esSections = sectionsOf(es)
    expect(Object.keys(esSections)).toEqual(Object.keys(enSections))
    expect(Object.keys(enSections)).toEqual(['frontDoor', 'versions', 'editor', 'download', 'exports', 'allowances', 'timeSystems', 'gsd', 'mostModapts', 'lists', 'imports', 'selfDoc', 'teardown', 'anatomy', 'team', 'demo', 'worksWith'])
    for (const id of Object.keys(enSections)) {
      expect(Object.keys(esSections[id]!), id).toEqual(Object.keys(enSections[id]!))
      expect(Object.keys(enSections[id]!).filter(key => /^p\d+$/.test(key)).length, id).toBeGreaterThan(0)
    }
  })

  // Wherever a calculation is involved, the section works an example (CLAUDE.md › User Guide). These sections' features
  // work nothing out (versions, a file's download, team mode and roles, the public demo, the other apps), so they hold
  // no worked example.
  it('give a worked example in each section but those whose feature works nothing out', () => {
    const noCalculation = ['versions', 'download', 'team', 'demo', 'worksWith']
    for (const [id, section] of Object.entries(sectionsOf(en))) {
      const examples = Object.keys(section).filter(key => key.startsWith('example'))
      if (noCalculation.includes(id))
        expect(examples, `the ${id} section has an example with nothing to run`).toEqual([])
      else
        expect(examples.length, id).toBeGreaterThan(0)
    }
  })

  // "Not larger than the app": about 150 words per feature, worked examples not counted, counted in one language
  // (CLAUDE.md › User Guide). English is the one counted.
  it('keep each section near 150 words in English, examples not counted', () => {
    for (const [id, section] of Object.entries(sectionsOf(en))) {
      const prose = [section.title, ...Object.entries(section).filter(([key]) => /^p\d+$/.test(key)).map(([, text]) => text as string)]
      expect(prose.join(' ').split(/\s+/).length, id).toBeLessThanOrEqual(160)
    }
  })
})

describe('the guide screen', () => {
  let unmount: (() => void) | undefined
  afterEach(() => {
    unmount?.()
    i18n.global.locale.value = 'en'
  })

  it.each(Object.entries(languages))('shows every section, paragraph, example and table row, in %s', async (locale, messages) => {
    i18n.global.locale.value = locale as 'en' | 'es'
    const host = document.createElement('div')
    document.body.append(host)
    const app = createApp({ render: () => h(UserGuide) }).use(i18n)
    app.mount(host)
    unmount = () => app.unmount()
    await nextTick()

    const text = (element: Element | null) => element?.textContent?.replace(/\s+/g, ' ').trim()
    expect(text(host.querySelector('h2'))).toBe(messages.guide.heading)
    for (const [id, section] of Object.entries(sectionsOf(messages))) {
      const shown = host.querySelector(`[data-testid="guide-section-${id}"]`)!
      expect(text(shown.querySelector('h3')), id).toBe(section.title)
      const paragraphs = [...shown.querySelectorAll('p')].map(text)
      // Each as vue-i18n renders it: a brace the text shows is written {'{'} in the language file.
      for (const key of Object.keys(section)) {
        if (/^p\d+$/.test(key) || key.startsWith('example'))
          expect(paragraphs, `${id}.${key}`).toContain(i18n.global.t(`guide.sections.${id}.${key}`))
      }
    }
    const cells = [...host.querySelectorAll('[data-testid="guide-table"] tbody tr')]
      .map(row => [...row.querySelectorAll('td')].map(text))
    expect(cells).toEqual(Object.values(messages.guide.sections.editor.table.rows).map(row => [row.typed, row.shown]))
  })
})
