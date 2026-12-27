// @vitest-environment node
import type { Team } from '../../src/sample/workload'
import { describe, expect, it } from 'vitest'
import { loadPercent, toneFor } from '../../src/sample/workload'

// The rule over a range, not on a few cases: over capacity means any hour above it, and an over-capacity team never
// shows 100, which would read as exactly at capacity.
describe('Load % and status against capacity', () => {
  const capacities = Array.from({ length: 400 }, (_, index) => index + 1)
  const team = (assigned: number, capacity: number): Team => ({ id: 'team', name: 'Team', assigned, capacity })
  const describeTeam = (t: Team) => `${t.assigned} of ${t.capacity}: shows ${loadPercent(t)}, ${toneFor(t)}`
  const summary = (wrong: Team[]) => ({ count: wrong.length, first: wrong.slice(0, 3).map(describeTeam) })

  it('every whole number from 1 to 5 hours over capacity shows more than 100 and reads Over, for capacities 1 to 400', () => {
    const wrong = capacities
      .flatMap(capacity => [1, 2, 3, 4, 5].map(extra => team(capacity + extra, capacity)))
      .filter(t => loadPercent(t) <= 100 || toneFor(t) !== 'danger')
    expect(summary(wrong)).toEqual({ count: 0, first: [] })
  })

  it('every whole number up to capacity shows 100 or less and never reads Over, for capacities 1 to 400', () => {
    const wrong = capacities
      .flatMap(capacity => Array.from({ length: capacity + 1 }, (_, assigned) => team(assigned, capacity)))
      .filter(t => loadPercent(t) > 100 || toneFor(t) === 'danger')
    expect(summary(wrong)).toEqual({ count: 0, first: [] })
  })
})
