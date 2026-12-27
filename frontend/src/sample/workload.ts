// Generic, made-up sample data. Delete src/sample when an app starts.

export interface Team {
  id: string
  name: string
  assigned: number
  capacity: number
}

export type Tone = 'success' | 'warning' | 'danger'

export function initialTeams(): Team[] {
  return [
    { id: 'alpha', name: 'Alpha', assigned: 32, capacity: 40 },
    { id: 'bravo', name: 'Bravo', assigned: 38, capacity: 40 },
    { id: 'charlie', name: 'Charlie', assigned: 46, capacity: 40 },
    { id: 'delta', name: 'Delta', assigned: 28, capacity: 40 },
    { id: 'echo', name: 'Echo', assigned: 41, capacity: 40 },
  ]
}

// Multiply first: 41 / 40 * 100 comes out as 102.49999... in floating point, which would round down to 102.
// A team over capacity never shows 100: rounded, 251 of 250 hours would read as exactly at capacity.
export function loadPercent(team: Team) {
  const percent = Math.round((team.assigned * 100) / team.capacity)
  return team.assigned > team.capacity ? Math.max(percent, 101) : percent
}

// Over capacity is any hour above capacity. Below that, the status follows the Load % shown: tight from 90,
// on track below, so 179 of 200 hours (shown as 90) reads Tight.
export function toneFor(team: Team): Tone {
  if (team.assigned > team.capacity)
    return 'danger'
  return loadPercent(team) >= 90 ? 'warning' : 'success'
}

// Moves hours from the busiest team to the least busy one, until the two are level.
export function moveHours(teams: Team[]): Team[] {
  const byLoad = [...teams].sort((a, b) => a.assigned / a.capacity - b.assigned / b.capacity)
  const least = byLoad[0]!
  const busiest = byLoad[byLoad.length - 1]!
  const moved = Math.floor((busiest.assigned - least.assigned) / 2)
  return teams.map((team) => {
    if (team.id === busiest.id)
      return { ...team, assigned: team.assigned - moved }
    if (team.id === least.id)
      return { ...team, assigned: team.assigned + moved }
    return team
  })
}

// Gives every team the same hours, keeping the total.
export function evenOut(teams: Team[]): Team[] {
  const total = teams.reduce((sum, team) => sum + team.assigned, 0)
  const share = Math.floor(total / teams.length)
  let extra = total - share * teams.length
  return teams.map((team) => {
    const assigned = share + (extra > 0 ? 1 : 0)
    extra -= 1
    return { ...team, assigned }
  })
}
