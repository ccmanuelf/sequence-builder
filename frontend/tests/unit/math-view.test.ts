import type { CodesAnswer, Operation, VersionMinutes } from '@/lib/api'
import type { Formula } from '@/lib/formula'
import type { GsdNames, MathText, MostNames } from '@/lib/mathView'
import { afterEach, describe, expect, it } from 'vitest'
import { createApp, h, nextTick } from 'vue'
import { i18n } from '@/i18n'
import en from '@/locales/en.json'
import es from '@/locales/es.json'
import { asText, evaluate } from '@/lib/formula'
import { allowanceFormulas, burstFormulas, codeFormulas, gsdFormulas, modaptsFormulas, mostFormulas, stepFormulas, totalFormulas } from '@/lib/mathView'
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
  slowest: [],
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

// A GSD step (SPEC S3, Expectations): the backend's answers for K1 (S4MA, 15 st/in, 2000 RPM, banded by RPM) and K3
// (S13.5LC, 12 st/in, 4250 RPM, the high-speed factor), worked from the formula in backend/app/gsd.py
// (backend/tests/test_gsd_api.py checks the backend gives these). The page shows them and works none out.
function gsdNames(messages: typeof en): GsdNames {
  const m = messages.math
  return {
    stitchDensity: m.stitchDensity,
    rpm: m.rpm,
    mst: m.mst,
    stitchesPerCm: m.stitchesPerCm,
    rateOfFeed: m.rateOfFeed,
    mstPerCm: m.mstPerCm,
    speedTerm: m.speedTerm,
    lengthOf: unit => m.length.replace('{unit}', unit),
    guideFactor: guide => m.guideFactor.replace('{guide}', guide),
    sewingTerm: m.sewingTerm,
    startStop: m.startStop,
    stopOf: stop => m.stopOf.replace('{stop}', stop),
    burstTmu: code => m.burstTmu.replace('{code}', code),
    burstMinutes: code => m.burstMinutes.replace('{code}', code),
  }
}

const banded: CodesAnswer = {
  system: 'GSD',
  pace_level: 'MTM100',
  speed_term: 'banded_rpm',
  library: null,
  codes: [],
  bursts: [{ code: 'S4MA', count: 1, length: '4', unit: 'in', guide: 'M', guide_factor: '1.2', stop: 'A', stop_tmu: '0', rpm: '2000', stitches_per_length: '15', mst: '12.5', speed: { mode: 'banded_rpm', band_from: '0', band_below: '3000', factor: '1.01' }, sewing_term: '60.6', start_stop_tmu: '17', tmu: '77.6', tmu_total: '77.6', minutes: '0.04656' }],
  tmu_sum: '77.6',
  minutes_per_tmu: '0.0006',
  basic_min: '0.04656',
  inexact: false,
}

// The backend's answer for K3's burst with the high-speed factor: its figures whose decimal never ends are rounded
// half up by the figure rule (backend/app/gsd.py, FIGURE_RULE).
const fast: CodesAnswer = {
  system: 'GSD',
  pace_level: 'MTM100',
  speed_term: 'high_speed_factor',
  library: null,
  codes: [],
  bursts: [{ code: 'S13.5LC', count: 1, length: '13.5', unit: 'in', guide: 'L', guide_factor: '1.1', stop: 'C', stop_tmu: '20', rpm: '4250', stitches_per_length: '12', mst: '4.71', speed: { mode: 'high_speed_factor', stitches_per_cm: '4.72441', rate_of_feed: '899.58333', feed_limit: '445', above_limit: true, mst_per_cm: '1.85', factor: '1.07008' }, sewing_term: '74.78', start_stop_tmu: '17', tmu: '111.78', tmu_total: '111.78', minutes: '0.06707' }],
  tmu_sum: '111.78',
  minutes_per_tmu: '0.0006',
  basic_min: '0.06707',
  inexact: true,
}

describe('a GSD step\'s formulas', () => {
  const text = mathText(en, 'en')
  const gsd = gsdNames(en)

  it('shows a banded burst as MST, the sewing term, its TMU and its minutes, every group bracketed', () => {
    expect(lines(burstFormulas(banded.bursts![0]!, banded, text, gsd))).toEqual([
      ['MST = ((Stitch density) ÷ ((RPM) × (0.0006)))', '= ((15) ÷ ((2000) × (0.0006))) = 12.5'],
      ['Sewing term = ((MST) × (Length, in) × (Guide factor, M) × (Speed term))', '= ((12.5) × (4) × (1.2) × (1.01)) = 60.6'],
      ['TMU, S4MA = ((Sewing term) + (Start and stop) + (Stop, A))', '= ((60.6) + (17) + (0)) = 77.6'],
      ['Minutes, S4MA = ((TMU, S4MA) × (Minutes per TMU))', '= ((77.6) × (0.0006)) = 0.04656'],
    ])
    expect(lines(gsdFormulas(banded, text, gsd))).toEqual([
      ['TMU sum = (TMU, S4MA)', '= (77.6) = 77.6'],
      ['Minutes per TMU = ((60) ÷ (100000))', '= ((60) ÷ (100000)) = 0.0006'],
      ['Basic minutes = ((TMU sum) × (Minutes per TMU))', '= ((77.6) × (0.0006)) = 0.04656'],
    ])
  })

  it('shows the high-speed factor above 445 cm per minute as its own named steps', () => {
    const shown = lines(burstFormulas(fast.bursts![0]!, fast, text, gsd))
    expect(shown.map(([named]) => named)).toEqual([
      'MST = ((Stitch density) ÷ ((RPM) × (0.0006)))',
      'Stitches per cm = ((Stitch density) ÷ (2.54))',
      'Rate of feed, cm per minute = ((RPM) ÷ (Stitches per cm))',
      'MST per cm = ((Stitches per cm) ÷ ((RPM) × (0.0006)))',
      'Speed term = (((((4.5) − (MST per cm)) × ((4.5) − (MST per cm))) ÷ (100)) + (1))',
      'Sewing term = ((MST) × (Length, in) × (Guide factor, L) × (Speed term))',
      'TMU, S13.5LC = ((Sewing term) + (Start and stop) + (Stop, C))',
      'Minutes, S13.5LC = ((TMU, S13.5LC) × (Minutes per TMU))',
    ])
    expect(shown[4]![1]).toBe('= (((((4.5) − (1.85)) × ((4.5) − (1.85))) ÷ (100)) + (1)) = 1.07008')
  })

  it('gives, worked by hand from the numbers shown, the backend\'s figures', () => {
    // Exact figures give the backend's figure to 9 places. A rounded figure (the figure rule) is worked from the exact
    // value, never from the rounded one shown, so a hand calculation from the numbers shown lands within 0.2%.
    for (const answer of [banded, fast]) {
      for (const formula of [...burstFormulas(answer.bursts![0]!, answer, text, gsd), ...gsdFormulas(answer, text, gsd)]) {
        // The numbers line, "= (…) = result": the bracketed part worked out with a calculator's operators.
        const values = asText(formula.values)
        const worked = values.slice(2, values.lastIndexOf(' = ')).replaceAll('×', '*').replaceAll('÷', '/').replaceAll('−', '-')
        expect(/^[\d.()+\-*/ ]+$/.test(worked), worked).toBe(true)
        // eslint-disable-next-line no-new-func
        const byHand = Function(`return ${worked}`)() as number
        if (answer.inexact)
          expect(Math.abs(byHand - Number(formula.result.text)), formula.result.label).toBeLessThanOrEqual(Number(formula.result.text) * 0.002)
        else
          expect(byHand, formula.result.label).toBeCloseTo(Number(formula.result.text), 9)
      }
    }
  })

  it('shows Spanish figures with a decimal comma, constants too', () => {
    const shown = lines(burstFormulas(fast.bursts![0]!, fast, mathText(es, 'es'), gsdNames(es)))
    expect(shown[0]).toEqual(['MST = ((Densidad de puntada) ÷ ((RPM) × (0,0006)))', '= ((12) ÷ ((4250) × (0,0006))) = 4,71'])
    expect(shown[1]![0]).toBe('Puntadas por cm = ((Densidad de puntada) ÷ (2,54))')
  })
})

describe('a GSD step in the math view on the page', () => {
  let unmount: (() => void) | undefined
  afterEach(() => {
    unmount?.()
  })
  const clean = (element: Element) => element.textContent!.replace(/\s+/g, ' ').trim()

  async function show(evaluation: CodesAnswer, codes: string) {
    const host = document.createElement('div')
    document.body.append(host)
    const entry = { system: 'GSD' as const, codes, evaluation, errors: [], missing: [], saved_library: null, newest_library: null, agrees: true }
    const app = createApp({ render: () => h(MathView, { answer: { ...answer, coded: { S20: entry } }, operations }) }).use(i18n)
    app.mount(host)
    unmount = () => app.unmount()
    await nextTick()
    return host.querySelector('[data-step="S20"]')!
  }

  it('says the RPM band a banded burst took, and no figure is approximate', async () => {
    const step = await show(banded, 'S4MA')
    expect(clean(step.querySelector('[data-testid="codes-note"]')!)).toBe('GSD codes S4MA, at MTM100 (100,000 TMU per hour).')
    expect(clean(step.querySelector('[data-testid="speed-note"]')!)).toBe('2000 RPM is below 3000 RPM: speed term 1.01, banded by RPM.')
    expect(step.querySelector('[data-testid="inexact-note"]')).toBeNull()
    expect(step.querySelectorAll('[data-codes]')).toHaveLength(7)
  })

  it('says when figures are rounded by the figure rule', async () => {
    const step = await show(fast, 'S13.5LC')
    expect(step.querySelector('[data-testid="speed-note"]')).toBeNull()
    expect(clean(step.querySelector('[data-testid="inexact-note"]')!)).toBe('Some figures here have a decimal that never ends; each is shown rounded half up from its exact value: minutes to 5 places, TMU to 2, other figures to 5.')
  })

  it('says a feed not above 445 leaves the speed term at 1', async () => {
    const burst = { ...banded.bursts![0]!, sewing_term: '60', tmu: '77', tmu_total: '77', minutes: '0.0462', speed: { mode: 'high_speed_factor' as const, stitches_per_cm: '5.90551', rate_of_feed: '338.66667', feed_limit: '445', above_limit: false, mst_per_cm: '4.92', factor: '1' } }
    const step = await show({ ...banded, speed_term: 'high_speed_factor', bursts: [burst], tmu_sum: '77', basic_min: '0.0462', inexact: true }, 'S4MA')
    expect(clean(step.querySelector('[data-testid="speed-note"]')!)).toBe('The rate of feed, 338.66667 cm per minute, is not above 445, so the speed term is 1.')
  })
})

// BasicMOST and MODAPTS (SPEC S3). The figures are the backend's answers that backend/tests/test_most_api.py checks:
// KT-08, KT-12's bracketed row and KT-15, at MTM100, on test libraries.
function mostNames(messages: typeof en): MostNames {
  const m = messages.math
  return {
    indexOf: letter => m.indexOf.replace('{letter}', letter),
    indexSum: m.indexSum,
    modsOf: code => m.modsOf.replace('{code}', code),
    modsSum: m.modsSum,
    seconds: m.seconds,
  }
}

const row = (pairs: [string, number][]) => pairs.map(([letter, index]) => ({ letter, index }))
const kt08: CodesAnswer = {
  system: 'BasicMOST', pace_level: 'MTM100', library: { name: 'Test', version: '1' }, codes: [],
  model: { name: 'General Move', letters: ['A', 'B', 'G', 'A', 'B', 'P', 'A'] },
  parts: row([['A', 1], ['B', 0], ['G', 1], ['A', 16], ['B', 6], ['P', 1], ['A', 16]]),
  index_sum: '41', tmu_per_index: '10', tmu_sum: '410', minutes_per_tmu: '0.0006', basic_min: '0.246',
}
const kt12: CodesAnswer = {
  ...kt08,
  parts: [...row([['A', 1], ['B', 0], ['G', 1], ['A', 0], ['B', 0]]), { frequency: 4, sum: 7, total: 28, parts: row([['P', 3], ['A', 1], ['F', 3]]) }, ...row([['A', 1], ['B', 0], ['P', 1], ['A', 0]])],
  index_sum: '32', tmu_sum: '320', basic_min: '0.192',
}
const kt15: CodesAnswer = {
  system: 'MODAPTS', pace_level: 'MTM100', library: { name: 'Test', version: '1' }, codes: [],
  mods: [['M3', '3'], ['G1', '1'], ['M2', '2'], ['P2', '2'], ['A4', '4']].map(([code, mods]) => ({ code: code!, mods: mods! })),
  mods_sum: '12', seconds_per_mod: '0.129', seconds: '1.548', seconds_per_tmu: '0.036', tmu_per_mod: '3.58',
  tmu_sum: '43', minutes_per_tmu: '0.0006', basic_min: '0.0258', inexact: false,
}
// One MOD: 43/12 TMU, 3.58 by the figure rule, so a figure shown is rounded (backend/tests/test_most_api.py).
const oneMod: CodesAnswer = {
  ...kt15, mods: [{ code: 'M1', mods: '1' }], mods_sum: '1', seconds: '0.129', tmu_sum: '3.58', basic_min: '0.00215',
  inexact: true,
}

describe('a BasicMOST or MODAPTS step\'s formulas', () => {
  const text = mathText(en, 'en')
  const most = mostNames(en)

  it('adds a BasicMOST row\'s index values, then TMU = (index sum) × (10), then basic minutes', () => {
    expect(lines(mostFormulas(kt08, text, most))).toEqual([
      ['Index sum = ((Index, A) + (Index, B) + (Index, G) + (Index, A) + (Index, B) + (Index, P) + (Index, A))', '= ((1) + (0) + (1) + (16) + (6) + (1) + (16)) = 41'],
      ['TMU sum = ((Index sum) × (10))', '= ((41) × (10)) = 410'],
      ['Minutes per TMU = ((60) ÷ (100000))', '= ((60) ÷ (100000)) = 0.0006'],
      ['Basic minutes = ((TMU sum) × (Minutes per TMU))', '= ((410) × (0.0006)) = 0.246'],
    ])
  })

  it('shows a bracket as its frequency times exactly what it encloses', () => {
    expect(lines(mostFormulas(kt12, text, most))[0]![1]).toBe('= ((1) + (0) + (1) + (0) + (0) + ((4) × ((3) + (1) + (3))) + (1) + (0) + (1) + (0)) = 32')
  })

  it('shows a MODAPTS step\'s MODs, their seconds, and its TMU through 0.129 s per MOD and 0.036 s per TMU', () => {
    expect(lines(modaptsFormulas(kt15, text, most))).toEqual([
      ['MOD sum = ((MODs, M3) + (MODs, G1) + (MODs, M2) + (MODs, P2) + (MODs, A4))', '= ((3) + (1) + (2) + (2) + (4)) = 12'],
      ['Seconds = ((MOD sum) × (0.129))', '= ((12) × (0.129)) = 1.548'],
      ['TMU sum = ((MOD sum) × ((0.129) ÷ (0.036)))', '= ((12) × ((0.129) ÷ (0.036))) = 43'],
      ['Minutes per TMU = ((60) ÷ (100000))', '= ((60) ÷ (100000)) = 0.0006'],
      ['Basic minutes = ((TMU sum) × (Minutes per TMU))', '= ((43) × (0.0006)) = 0.0258'],
    ])
  })
})

describe.each(Object.entries(languages))('the guide\'s BasicMOST and MODAPTS examples match the math view, in %s', (locale, messages) => {
  const text = mathText(messages, locale)
  const section = messages.guide.sections.mostModapts
  const sentences = (example: string) => example.split(/(?<=\.)\s+(?=\p{Lu})/u).slice(1)
  const said = (formulas: Formula[]) => formulas.map(f => `${f.result.label} ${asText(f.values)}.`)

  it('BasicMOST', () => {
    expect(sentences(section.exampleMost)).toEqual(said(mostFormulas(kt08, text, mostNames(messages))))
  })

  it('MODAPTS', () => {
    expect(sentences(section.exampleModapts)).toEqual(said(modaptsFormulas(kt15, text, mostNames(messages))))
  })
})

describe('a BasicMOST or MODAPTS step in the math view on the page', () => {
  let unmount: (() => void) | undefined
  afterEach(() => {
    unmount?.()
  })
  const clean = (element: Element) => element.textContent!.replace(/\s+/g, ' ').trim()

  async function show(evaluation: CodesAnswer, codes: string) {
    const host = document.createElement('div')
    document.body.append(host)
    const entry = { system: evaluation.system, codes, evaluation, errors: [], missing: [], saved_library: evaluation.library, newest_library: evaluation.library, agrees: true }
    const app = createApp({ render: () => h(MathView, { answer: { ...answer, coded: { S20: entry } }, operations }) }).use(i18n)
    app.mount(host)
    unmount = () => app.unmount()
    await nextTick()
    return host.querySelector('[data-step="S20"]')!
  }

  it('names the model a BasicMOST row fits and shows its four formulas', async () => {
    const step = await show(kt08, 'A1 B0 G1 A16 B6 P1 A16')
    expect(clean(step.querySelector('[data-testid="codes-note"]')!)).toBe('BasicMOST codes A1 B0 G1 A16 B6 P1 A16, from the library Test, version 1, at MTM100 (100,000 TMU per hour).')
    expect(clean(step.querySelector('[data-testid="most-model"]')!)).toBe('The row\'s letters fit the model General Move.')
    expect(step.querySelectorAll('[data-codes]')).toHaveLength(4)
  })

  it('shows a MODAPTS step\'s five formulas and how the pace level applies to MODs; 12 MODs end, so no rounding note', async () => {
    const step = await show(kt15, 'M3G1M2P2A4')
    expect(step.querySelectorAll('[data-codes]')).toHaveLength(5)
    expect(clean(step.querySelector('[data-testid="modapts-pace"]')!)).toBe(en.math.modaptsPace)
    expect(step.querySelector('[data-testid="inexact-note"]')).toBeNull()
  })

  it('shows the rounding note for 1 MOD, whose TMU never ends', async () => {
    const step = await show(oneMod, 'M1')
    expect(step.querySelector('[data-testid="inexact-note"]')).not.toBeNull()
  })
})
