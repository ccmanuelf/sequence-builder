import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createApp, h, nextTick } from 'vue'
import TickBar from '@/components/calc/TickBar.vue'
import UndoNote from '@/components/calc/UndoNote.vue'
import { i18n } from '@/i18n'
import { asText, englishWords } from '@/lib/formula'
import { calculate, defaultSettings, sampleLines } from '@/sample/calculator'
import CalculatorSample from '@/sample/CalculatorSample.vue'
import { mount } from './mount'

const names = {
  pieces: 'Pieces',
  quantity: (n: number) => `Quantity, line ${n}`,
  minutesPerPiece: (n: number) => `Minutes per piece, line ${n}`,
  lineMinutes: (n: number) => `Minutes, line ${n}`,
  orderMinutes: 'Order minutes',
  shiftHours: 'Shift, h',
  operators: 'Operators',
  efficiency: 'Efficiency, as a decimal',
  minutesPerHour: '60 min per h',
  teamHours: 'Team hours per shift',
  shifts: 'Shifts needed',
  hours: 'Hours',
  horizon: 'Horizon, shifts',
  pastHorizon: 'Hours past the horizon',
  rate: 'Labor rate, $ per h',
  laborCost: 'Labor cost, $',
  costPerPiece: 'Cost per piece, $',
}
const sample = sampleLines.map((line, i) => ({ id: i + 1, ...line }))

// The sample order's known answer, worked by hand: 900 × 2.5 + 600 × 3.75 = 4,500 minutes; a team of 10 at 0.8 for
// 8 h gives 64 hours a shift; 4,500 ÷ 60 ÷ 64 = 1.171875 shifts; × 8 = 9.375, shown 9.38 hours; 75 h × $12 = $900;
// $900 ÷ 1,500 pieces = $0.60.
describe('the calculator sample, worked out', () => {
  it('gives the known answer for the sample order', () => {
    const r = calculate(sample, defaultSettings, 2, names, englishWords)!
    expect(r.pieces).toBe(1500)
    expect(r.orderMinutes).toBe(4500)
    expect(r.shifts).toBe(1.171875)
    expect(r.hours).toBe(9.38)
    expect(r.laborCost).toBe(900)
    expect(r.costPerPiece).toBe(0.6)
    expect(r.overHours).toBe(0)
    expect(r.atLeast).toBe(false)
    expect(asText(r.steps.hours[0].formula)).toBe('Team hours per shift = (((Shift, h) × (Operators)) × (Efficiency, as a decimal))')
  })

  it('reports the hours past a one-shift horizon', () => {
    const r = calculate(sample, defaultSettings, 1, names, englishWords)!
    expect(r.overHours).toBe(1.38)
    expect(asText(r.steps.hours.at(-1)!.values)).toBe('= ((9.38) − ((1) × (8))) = 1.38')
  })

  it('counts complete lines only, and calls the answer a minimum while a started line is not complete', () => {
    const r = calculate([...sample, { id: 3, item: 'Jacket', quantity: 100, minutes: '' }], defaultSettings, 2, names, englishWords)!
    expect(r.counted).toBe(2)
    expect(r.atLeast).toBe(true)
    expect(calculate([{ id: 1, item: '', quantity: '', minutes: '' }], defaultSettings, 2, names, englishWords)).toBeNull()
  })
})

describe('the calculator sample screen', () => {
  let host: HTMLElement
  const find = (selector: string) => host.querySelector(selector) as HTMLElement
  const findAll = (selector: string) => [...host.querySelectorAll(selector)] as HTMLElement[]
  const click = async (selector: string) => {
    find(selector).click()
    await nextTick()
  }
  const type = async (selector: string, value: string) => {
    const input = find(selector) as HTMLInputElement
    input.value = value
    input.dispatchEvent(new Event('input'))
    await nextTick()
  }

  beforeEach(async () => {
    localStorage.clear()
    i18n.global.locale.value = 'en'
    host = document.createElement('div')
    document.body.append(host)
    createApp({ render: () => [h(CalculatorSample), h(UndoNote)] }).use(i18n).mount(host)
    await nextTick()
  })
  afterEach(() => {
    host.remove()
    vi.useRealTimers()
  })

  it('draws a line\'s garment with Tabler, and with Phosphor at the same size where Tabler has none', () => {
    const [shirt, trousers] = findAll('[data-testid="order-line"]').map(line => line.querySelector('.lh svg') as SVGElement)
    expect(shirt.getAttribute('data-icon-set')).toBe('tabler')
    expect(trousers.getAttribute('data-icon-set')).toBe('phosphor')
    // Both take the shared icon class, which sizes them at 18px; Phosphor also draws at 18 by itself.
    expect(shirt.classList.contains('ic')).toBe(true)
    expect(trousers.classList.contains('ic')).toBe(true)
    expect(trousers.getAttribute('width')).toBe('18')
    expect(trousers.getAttribute('aria-hidden')).toBe('true')
    expect(trousers.querySelector('path')).not.toBeNull()
  })

  it('opens on the sample order, with its answer and the sample note', () => {
    expect(find('[data-testid="answer-value"]').textContent).toBe('9.4')
    expect(find('[data-testid="answer-second"]').textContent).toBe('1.17 shifts of 8 h')
    expect(find('[data-testid="sample-note"]').textContent).toContain('Sample order.')
    expect(find('[data-testid="guide-switch"]').getAttribute('aria-checked')).toBe('true')
  })

  it('swaps the sample note for the configurable line after any one change', async () => {
    await type('#calc-1-quantity', '901')
    expect(find('[data-testid="sample-note"]').textContent?.trim())
      .toBe('The system is configurable to be adapted to your custom requirements and shop conditions.')
  })

  it('says "at least" on the answer and on the line derived from it while a line is not complete', async () => {
    await click('[data-testid="start-own"]')
    await type('#calc-3-item', 'Shirt')
    await type('#calc-3-quantity', '800')
    await type('#calc-3-minutes', '3')
    expect(find('[data-testid="answer-value"]').textContent).toBe('5.0')
    await click('button.obtn.sp')
    await type('#calc-4-item', 'Jacket')
    expect(find('#answer-label').textContent).toBe('At least this many hours')
    expect(find('[data-testid="answer-second"]').textContent).toBe('At least 0.63 of an 8 h shift')
  })

  it('points the guide at the next field to fill', async () => {
    await click('[data-testid="start-own"]')
    expect(find('[data-testid="guide-hint"]').textContent).toContain('line 1, the item to sew')
    await type('#calc-3-item', 'Shirt')
    expect(find('[data-testid="guide-hint"]').textContent).toContain('line 1, how many pieces')
    expect(find('#calc-3-quantity').getAttribute('aria-describedby')).toBe('calc-guide')
  })

  it('hides the rate and the cost from a Creator', async () => {
    expect(find('[data-testid="rate"]')).not.toBeNull()
    expect(find('[data-testid="cost-tile"]').textContent).toContain('$0.6000')
    findAll('[data-testid="role-switch"] button')[0].click()
    await nextTick()
    expect(find('[data-testid="rate"]')).toBeNull()
    expect(find('[data-testid="cost-tile"]')).toBeNull()
    const steps = findAll('[data-testid="math-step"] summary').map(summary => summary.textContent ?? '')
    expect(steps.some(step => step.includes('Cost'))).toBe(false)
  })

  it('shows the math for every step, with this order\'s numbers under each formula', () => {
    const lines = findAll('[data-testid="formula"]').map(f => f.textContent ?? '')
    expect(lines).toContain('Team hours per shift = (((Shift, h) × (Operators)) × (Efficiency, as a decimal))= (((8) × (10)) × (0.8)) = 64')
    expect(lines.some(line => line.startsWith('Hours = ((Shifts needed) × (Shift, h))= ((1.171875) × (8)) = 9.38'))).toBe(true)
  })

  it('removes a line with an Undo note that puts it back', async () => {
    await click('[aria-label="Remove line 2"]')
    expect(findAll('[data-testid="order-line"]')).toHaveLength(1)
    expect(find('[data-testid="undo-note"]').textContent).toContain('Line 2 removed')
    await click('[data-testid="undo-note"] button')
    expect(findAll('[data-testid="order-line"]')).toHaveLength(2)
  })

  it('holds the Undo note while the focus is on it, and closes it five seconds after the focus leaves', async () => {
    vi.useFakeTimers()
    await click('[aria-label="Remove line 2"]')
    expect(document.activeElement).toBe(find('[data-testid="undo-note"] button'))
    vi.advanceTimersByTime(6000)
    await nextTick()
    expect(find('[data-testid="undo-note"]').classList.contains('show')).toBe(true)
    find('#calc-1-item').focus()
    vi.advanceTimersByTime(4900)
    await nextTick()
    expect(find('[data-testid="undo-note"]').classList.contains('show')).toBe(true)
    vi.advanceTimersByTime(100)
    await nextTick()
    expect(find('[data-testid="undo-note"]').classList.contains('show')).toBe(false)
  })

  it('fills lines from rows pasted from a spreadsheet, and adds the lines it needs', async () => {
    await click('[data-testid="start-own"]')
    const event = new Event('paste', { bubbles: true, cancelable: true })
    Object.defineProperty(event, 'clipboardData', { value: { getData: () => 'Shirt\t900\t2.5\nTrousers\t600\t3,75\n' } })
    find('#calc-3-item').dispatchEvent(event)
    await nextTick()
    expect(event.defaultPrevented).toBe(true)
    expect(findAll('[data-testid="order-line"]')).toHaveLength(2)
    expect(find('[data-testid="answer-value"]').textContent).toBe('9.4')
    expect(find('[data-testid="undo-note"]').textContent).toContain('Pasted 2 rows into lines 1 to 2: 6 values filled.')
  })

  it('leaves the focus where the user put it when the Undo note closes', async () => {
    vi.useFakeTimers()
    await click('[aria-label="Remove line 2"]')
    const quantity = find('#calc-1-quantity') as HTMLInputElement
    quantity.focus()
    vi.advanceTimersByTime(5000)
    await nextTick()
    expect(find('[data-testid="undo-note"]').classList.contains('show')).toBe(false)
    expect(document.activeElement).toBe(quantity)
  })

  it('asks before clearing the user\'s own order, and Keep editing keeps it', async () => {
    await type('#calc-1-quantity', '901')
    await click('[data-testid="clear-order"]')
    expect(find('[data-testid="clear-question"]').getAttribute('role')).toBe('alertdialog')
    expect(document.activeElement).toBe(find('[data-testid="clear-keep"]'))
    expect(findAll('[data-testid="order-line"]')).toHaveLength(2)
    await click('[data-testid="clear-keep"]')
    await nextTick()
    expect(find('[data-testid="clear-question"]')).toBeNull()
    expect(findAll('[data-testid="order-line"]')).toHaveLength(2)
    expect(document.activeElement).toBe(find('[data-testid="clear-order"]'))
  })

  it('clears the user\'s own order once asked, with an Undo note that brings it back', async () => {
    await type('#calc-1-quantity', '901')
    await click('[data-testid="clear-order"]')
    await click('[data-testid="clear-yes"]')
    expect(findAll('[data-testid="order-line"]')).toHaveLength(1)
    expect(find('[data-testid="answer-empty"]')).not.toBeNull()
    expect(find('[data-testid="undo-note"]').textContent).toContain('Order cleared')
    await click('[data-testid="undo-note"] button')
    expect(findAll('[data-testid="order-line"]')).toHaveLength(2)
  })

  it('lets a screen reader read both the guide line and the error on the same field', async () => {
    await click('[data-testid="start-own"]')
    const event = new Event('paste', { bubbles: true, cancelable: true })
    Object.defineProperty(event, 'clipboardData', { value: { getData: () => 'Shirt\tmany\t2.5\n' } })
    find('#calc-3-item').dispatchEvent(event)
    await nextTick()
    expect(find('#calc-3-quantity').getAttribute('aria-describedby')).toBe('calc-guide calc-3-quantity-msg')
    expect(find('#calc-3-quantity-msg').textContent).toBe('Pasted "many" is not a number')
  })

  it('adds a line on Enter in the last field of the last line', async () => {
    find('#calc-2-minutes').dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true }))
    await nextTick()
    expect(findAll('[data-testid="order-line"]')).toHaveLength(3)
  })

  it('warns, in words, when the order runs past the horizon', async () => {
    await click('[aria-label="One shift less"]')
    expect(find('[data-testid="over-chip"]').textContent).toBe('Needs 1.4 more hours, about 1 extra shift')
    expect(find('[data-testid="answer-card"]').classList.contains('warning')).toBe(true)
  })
})

describe('the tick bar', () => {
  const cells = (used: number, horizon: number) => [...mount(TickBar, { used, horizon }).querySelectorAll('i')].map(i => i.className)

  it('fills the share of the horizon used', () => {
    const c = cells(0.5, 1)
    expect(c.filter(x => x === 'filled')).toHaveLength(24)
    expect(c.filter(x => x.includes('over'))).toHaveLength(0)
  })

  it('shows the horizon line and amber ticks even just past the horizon', () => {
    const c = cells(1.005, 1)
    expect(c.filter(x => x === 'over horizon')).toHaveLength(1)
    expect(c.at(-1)).toBe('over horizon')
  })
})
