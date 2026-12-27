import type { CodesAnswer, Operation, VersionMinutes } from '@/lib/api'
import type { Formula } from '@/lib/formula'
import type { MathText } from '@/lib/mathView'
import { afterEach, describe, expect, it } from 'vitest'
import { createApp, h, nextTick } from 'vue'
import { i18n } from '@/i18n'
import en from '@/locales/en.json'
import es from '@/locales/es.json'
import { asText, evaluate } from '@/lib/formula'
import { allowanceFormulas, codeFormulas, stepFormulas, totalFormulas } from '@/lib/mathView'
import MathView from '@/screens/MathView.vue'

// SPEC AC4 on the page: allowed minutes = basic × (1 + personal and fatigue + machine delay where it applies), every
// group in parentheses, split into named steps, then the numbers. The figures are the backend's answer for the SPEC's
// two known answers (backend/tests/test_allowances.py checks the backend gives exactly these); the page shows them
// and works none out.

const answer: VersionMinutes = {
  allowance_form: 'add-on',
  personal_fatigue_percent: '15',
  machine_delay_percent: '5',
  personal_fatigue_decimal: '0.15',
  machine_delay_decimal: '0.05',
  steps: [
    { op_id: 'S10', kind: 'machine_held', time_basis: 'per_piece', basic_min: '0.5', machine_run_min: '0.25', machine_delay_applies: true, allowance_factor: '1.2', allowed_min: '0.6' },
    { op_id: 'S20', kind: 'manual', time_basis: 'per_piece', basic_min: '0.2', machine_run_min: null, machine_delay_applies: false, allowance_factor: '1.15', allowed_min: '0.23' },
    { op_id: 'S30', kind: 'bundle_handling', time_basis: 'per_bundle', basic_min: '0.5', machine_run_min: null, machine_delay_applies: false, allowance_factor: '1.15', allowed_min: '0.575' },
  ],
  per_piece_total: { op_ids: ['S10', 'S20'], basic_min: '0.7', allowed_min: '0.83' },
  coded: {},
}

const operations = answer.steps.map((step, i) => ({ op_id: step.op_id, step: (i + 1) * 10, operation: `Step ${step.op_id}` })) as Operation[]

const languages = { en, es } as const

function mathText(messages: typeof en, locale: string): MathText {
  const m = messages.math
  return {
    locale,
    words: { roundUp: messages.calc.words.roundUp, larger: messages.calc.words.larger, smaller: messages.calc.words.smaller },
    names: {
      basic: m.basic,
      personalFatiguePercent: m.personalFatiguePercent,
      personalFatigueDecimal: m.personalFatigueDecimal,
      machineDelayPercent: m.machineDelayPercent,
      machineDelayDecimal: m.machineDelayDecimal,
      factor: m.factor,
      allowed: m.allowed,
      basicOf: id => m.basicOf.replace('{id}', id),
      allowedOf: id => m.allowedOf.replace('{id}', id),
      basicTotal: m.basicTotal,
      allowedTotal: m.allowedTotal,
      perPiece: m.perPiece,
      perBundle: m.perBundle,
      tmuOf: code => m.tmuOf.replace('{code}', code),
      tmuSum: m.tmuSum,
      minutesPerTmu: m.minutesPerTmu,
    },
  }
}

const lines = (formulas: Formula[]) =>
  formulas.map(f => [asText(f.formula), asText(f.values)])

describe('the math view\'s formulas', () => {
  const text = mathText(en, 'en')

  it('turns each allowance from percent to a decimal, numerator and denominator each bracketed', () => {
    expect(lines(allowanceFormulas(answer, text))).toEqual([
      ['Personal and fatigue, as a decimal = ((Personal and fatigue, %) ÷ (100))', '= ((15) ÷ (100)) = 0.15'],
      ['Machine delay, as a decimal = ((Machine delay, %) ÷ (100))', '= ((5) ÷ (100)) = 0.05'],
    ])
  })

  it('adds machine delay to the factor of a machine step, and keeps basic and allowed as two named values', () => {
    expect(lines(stepFormulas(answer, answer.steps[0]!, text))).toEqual([
      ['Allowance factor = ((1) + (Personal and fatigue, as a decimal) + (Machine delay, as a decimal))', '= ((1) + (0.15) + (0.05)) = 1.2'],
      ['Allowed minutes = ((Basic minutes) × (Allowance factor))', '= ((0.5) × (1.2)) = 0.6'],
    ])
  })

  it('leaves machine delay out of a manual step\'s factor', () => {
    expect(lines(stepFormulas(answer, answer.steps[1]!, text))).toEqual([
      ['Allowance factor = ((1) + (Personal and fatigue, as a decimal))', '= ((1) + (0.15)) = 1.15'],
      ['Allowed minutes = ((Basic minutes) × (Allowance factor))', '= ((0.2) × (1.15)) = 0.23'],
    ])
  })

  it('shows each figure exactly as the backend gave it, every digit kept, never worked out again', () => {
    const odd = { ...answer.steps[0]!, allowed_min: '0.6000000' }
    expect(stepFormulas(answer, odd, text)[1]!.values.at(-1)!.text).toBe('0.6000000')
  })

  it('adds only the per-piece steps into the total per piece', () => {
    expect(lines(totalFormulas(answer, text)!)).toEqual([
      ['Basic minutes, total per piece = ((Basic minutes, S10) + (Basic minutes, S20))', '= ((0.5) + (0.2)) = 0.7'],
      ['Allowed minutes, total per piece = ((Allowed minutes, S10) + (Allowed minutes, S20))', '= ((0.6) + (0.23)) = 0.83'],
    ])
    expect(totalFormulas({ ...answer, per_piece_total: null }, text)).toBeNull()
    const one = { ...answer, per_piece_total: { op_ids: ['S20'], basic_min: '0.2', allowed_min: '0.23' } }
    expect(lines(totalFormulas(one, text)!)[1]).toEqual(['Allowed minutes, total per piece = (Allowed minutes, S20)', '= (0.23) = 0.23'])
  })

  it('writes the numbers with a decimal comma in Spanish', () => {
    expect(lines(stepFormulas(answer, answer.steps[0]!, mathText(es, 'es')))[1])
      .toEqual(['Minutos permitidos = ((Minutos básicos) × (Factor de tolerancia))', '= ((0,5) × (1,2)) = 0,6'])
  })
})

// The guide's examples write out what the math view shows: each sentence after the first is a formula's name and its
// numbers, as the view draws them for the same inputs. backend/tests/test_guide_allowances.py runs the same examples
// through the backend.
describe.each(Object.entries(languages))('the guide\'s allowance examples match the math view, in %s', (locale, messages) => {
  const text = mathText(messages, locale)
  const section = messages.guide.sections.allowances
  const sentences = (example: string) => example.split(/(?<=\.)\s+(?=\p{Lu})/u).slice(1)
  const said = (formulas: ReturnType<typeof stepFormulas>) => formulas.map(f => `${f.result.label} ${asText(f.values)}.`)

  it('the machine step', () => {
    expect(sentences(section.exampleMachine)).toEqual(said([...allowanceFormulas(answer, text), ...stepFormulas(answer, answer.steps[0]!, text)]))
  })

  it('the manual step', () => {
    expect(sentences(section.exampleManual)).toEqual(said([allowanceFormulas(answer, text)[0]!, ...stepFormulas(answer, answer.steps[1]!, text)]))
  })
})

describe('the math view on the page', () => {
  let unmount: (() => void) | undefined
  afterEach(() => {
    unmount?.()
    i18n.global.locale.value = 'en'
  })

  async function show(locale: 'en' | 'es') {
    i18n.global.locale.value = locale
    const host = document.createElement('div')
    document.body.append(host)
    const app = createApp({ render: () => h(MathView, { answer, operations }) }).use(i18n)
    app.mount(host)
    unmount = () => app.unmount()
    await nextTick()
    return host
  }

  const clean = (element: Element) => element.textContent!.replace(/\s+/g, ' ').trim()
  // A formula's two lines, the names then the numbers, and a step's heading with its result apart.
  const formulas = (step: Element) => [...step.querySelectorAll('[data-testid="formula"]')].map(f => [...f.querySelectorAll('p')].map(clean))
  const heading = (step: Element) => [clean(step.querySelector('summary')!).replace(clean(step.querySelector('summary .result')!), '').trim(), clean(step.querySelector('summary .result')!)]

  it('shows every formula of every step bracketed, each step\'s result, and the total with the step whose time basis is per bundle apart', async () => {
    const host = await show('en')
    const machine = host.querySelector('[data-step="S10"]')!
    expect(heading(machine)).toEqual(['2 · S10 · Step S10', '0.6 min per piece'])
    expect(formulas(machine)).toEqual([
      ['Allowance factor = ((1) + (Personal and fatigue, as a decimal) + (Machine delay, as a decimal))', '= ((1) + (0.15) + (0.05)) = 1.2'],
      ['Allowed minutes = ((Basic minutes) × (Allowance factor))', '= ((0.5) × (1.2)) = 0.6 min per piece'],
    ])
    expect(clean(machine)).toContain('Machine run time: 0.25 min. It is shown beside basic minutes and is not part of allowed minutes.')
    expect(clean(host.querySelector('[data-step="S20"]')!)).toContain('Machine delay is added on machine steps only')
    const bundle = host.querySelector('[data-step="S30"]')!
    expect(heading(bundle)).toEqual(['4 · S30 · Step S30', '0.575 min per bundle'])
    expect(clean(bundle)).toContain('This step\'s minutes are per bundle, so they are not added into the total per piece.')
    const total = host.querySelector('[data-step="total"]')!
    expect(heading(total)).toEqual(['5 · Total per piece', '0.83 min per piece'])
    expect(clean(total)).toContain('Not in this total, because their minutes are per bundle: S30.')
    expect(clean(total)).not.toContain('Allowed minutes, S30')
  })

  it('shows the same figures in Spanish, with a decimal comma', async () => {
    const host = await show('es')
    expect(formulas(host.querySelector('[data-step="S10"]')!)[1])
      .toEqual(['Minutos permitidos = ((Minutos básicos) × (Factor de tolerancia))', '= ((0,5) × (1,2)) = 0,6 min por pieza'])
  })
})

// A coded step (SPEC S3): the backend's answer for "2×KA KB" on a library giving KA 5.6 and KB 299.8 TMU (made up),
// 311 TMU, at MTM100 and at BSI 100 (backend/tests/test_codes.py checks the backend gives exactly these).
function coded(level: 'MTM100' | 'BSI100'): CodesAnswer {
  return {
    system: 'MTM-SD',
    pace_level: level,
    library: { name: 'Test library', version: '1' },
    codes: [{ code: 'KA', count: 2, tmu_each: '5.6', tmu: '11.2' }, { code: 'KB', count: 1, tmu_each: '299.8', tmu: '299.8' }],
    tmu_sum: '311',
    minutes_per_tmu: level === 'MTM100' ? '0.0006' : '0.0005',
    basic_min: level === 'MTM100' ? '0.1866' : '0.1555',
  }
}

describe('a coded step\'s formulas', () => {
  const text = mathText(en, 'en')

  it('adds the codes\' TMU, a counted code as its count times its TMU, then turns the sum into basic minutes', () => {
    expect(lines(codeFormulas(coded('MTM100'), text))).toEqual([
      ['TMU sum = (((2) × (TMU, KA)) + (TMU, KB))', '= (((2) × (5.6)) + (299.8)) = 311'],
      ['Minutes per TMU = ((60) ÷ (100000))', '= ((60) ÷ (100000)) = 0.0006'],
      ['Basic minutes = ((TMU sum) × (Minutes per TMU))', '= ((311) × (0.0006)) = 0.1866'],
    ])
    expect(lines(codeFormulas(coded('BSI100'), text)).slice(1)).toEqual([
      ['Minutes per TMU = ((1) ÷ ((20) × (100)))', '= ((1) ÷ ((20) × (100))) = 0.0005'],
      ['Basic minutes = ((TMU sum) × (Minutes per TMU))', '= ((311) × (0.0005)) = 0.1555'],
    ])
  })

  it('shows one code alone, with no sum to make', () => {
    const one = { ...coded('MTM100'), codes: [{ code: 'KB', count: 1, tmu_each: '299.8', tmu: '299.8' }], tmu_sum: '299.8', basic_min: '0.17988' }
    expect(lines(codeFormulas(one, text))[0]).toEqual(['TMU sum = (TMU, KB)', '= (299.8) = 299.8'])
  })

  it('gives, worked by hand from the numbers shown, the backend\'s figures', () => {
    for (const level of ['MTM100', 'BSI100'] as const) {
      const [sum, perTmu] = codeFormulas(coded(level), text)
      expect(sum!.result.value).toBe(311)
      const term = { kind: 'group', op: '×', terms: [sum!.result, perTmu!.result].map(quantity => ({ kind: 'quantity', quantity })) } as const
      expect(evaluate(term as Parameters<typeof evaluate>[0])).toBeCloseTo(Number(coded(level).basic_min), 12)
    }
  })
})

describe.each(Object.entries(languages))('the guide\'s time-system examples match the math view, in %s', (locale, messages) => {
  const text = mathText(messages, locale)
  const section = messages.guide.sections.timeSystems
  const sentences = (example: string) => example.split(/(?<=\.)\s+(?=\p{Lu})/u).slice(1)
  const said = (formulas: Formula[]) => formulas.map(f => `${f.result.label} ${asText(f.values)}.`)

  it('at MTM100', () => {
    expect(sentences(section.exampleMtm)).toEqual(said(codeFormulas(coded('MTM100'), text)))
  })

  it('at BSI 100', () => {
    expect(sentences(section.exampleBsi)).toEqual(said(codeFormulas(coded('BSI100'), text)))
  })
})

describe('a coded step in the math view on the page', () => {
  let unmount: (() => void) | undefined
  afterEach(() => {
    unmount?.()
    i18n.global.locale.value = 'en'
  })

  const clean = (element: Element) => element.textContent!.replace(/\s+/g, ' ').trim()

  async function show(entry: VersionMinutes['coded'][string]) {
    const host = document.createElement('div')
    document.body.append(host)
    const app = createApp({ render: () => h(MathView, { answer: { ...answer, coded: { S20: entry } }, operations }) }).use(i18n)
    app.mount(host)
    unmount = () => app.unmount()
    await nextTick()
    return host.querySelector('[data-step="S20"]')!
  }

  const library = { name: 'Test library', version: '1' }
  const entry = (fields: Partial<VersionMinutes['coded'][string]>): VersionMinutes['coded'][string] => ({
    system: 'MTM-SD',
    codes: '2×KA KB',
    evaluation: coded('MTM100'),
    errors: [],
    missing: [],
    saved_library: library,
    newest_library: library,
    agrees: true,
    ...fields,
  })

  it('shows its codes, their TMU sum and its basic minutes before its allowances, when they agree with the stored figures', async () => {
    const step = await show(entry({}))
    expect(clean(step.querySelector('[data-testid="codes-note"]')!))
      .toBe('MTM-SD codes 2×KA KB, from the library Test library, version 1, at MTM100 (100,000 TMU per hour).')
    const shown = [...step.querySelectorAll('[data-testid="formula"]')].map(f => clean(f.querySelector('p')!))
    expect(shown.slice(0, 3)).toEqual([
      'TMU sum = (((2) × (TMU, KA)) + (TMU, KB))',
      'Minutes per TMU = ((60) ÷ (100000))',
      'Basic minutes = ((TMU sum) × (Minutes per TMU))',
    ])
    expect(shown[3]).toMatch(/^Allowance factor/)
  })

  it('names the library it was saved with and the newest, when the newest still gives its figures', async () => {
    const step = await show(entry({ saved_library: { name: 'Old library', version: '1' } }))
    expect(clean(step.querySelector('[data-testid="codes-note"]')!)).toBe('MTM-SD codes 2×KA KB, saved with the library '
      + 'Old library, version 1; the newest library, Test library, version 1, still gives the same figures, at MTM100 (100,000 TMU per hour).')
    expect(step.querySelector('[data-codes]')).not.toBeNull()
  })

  it('shows no codes formula, and says why, when the newest library gives other figures', async () => {
    const newer = { name: 'Test library', version: '2' }
    const step = await show(entry({ agrees: false, evaluation: { ...coded('MTM100'), library: newer }, newest_library: newer }))
    expect(step.querySelector('[data-codes]')).toBeNull()
    expect(clean(step.querySelector('[data-testid="codes-disagree"]')!)).toBe('This step\'s stored figures differ from what '
      + 'its codes give in the newest MTM-SD library, Test library, version 2, so no formula is shown for them; saving the next version works them out again.')
    expect(clean(step.querySelector('[data-testid="codes-saved-with"]')!)).toBe('It was saved with the library Test library, version 1.')
  })

  it('says the next save is refused, apart from figures that differ, when a code is missing from the newest library', async () => {
    const newer = { name: 'L', version: '2' }
    const step = await show(entry({ codes: 'KC', agrees: false, evaluation: null, errors: ['KC: not in the MTM-SD library L 2'], missing: ['KC'], newest_library: newer }))
    expect(step.querySelector('[data-codes]')).toBeNull()
    expect(clean(step.querySelector('[data-testid="codes-disagree"]')!)).toBe('The newest MTM-SD library, L, version 2, does not '
      + 'hold KC, so no formula is shown; saving the next version is refused until the newest MTM-SD library holds KC again or the step\'s codes change.')
    expect(clean(step)).toContain('KC: not in the MTM-SD library L 2')
    expect(clean(step)).toContain('It was saved with the library Test library, version 1.')
  })

  it('says the next save is refused when its codes cannot be worked out at all', async () => {
    const step = await show(entry({ agrees: false, evaluation: null, errors: ['no MTM-SD library is loaded: load one first'], newest_library: null }))
    expect(clean(step.querySelector('[data-testid="codes-disagree"]')!)).toBe('This step\'s codes cannot be worked out now, '
      + 'so no formula is shown; saving the next version is refused until the reason below is fixed.')
    expect(clean(step)).toContain('no MTM-SD library is loaded: load one first')
  })
})
