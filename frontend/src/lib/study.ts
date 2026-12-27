// The line-mode Self-doc study on the page (SPEC S4, AC5). The page only records where each mark falls in the video
// and takes a still there; every reading and figure comes back from the backend (backend/app/studies.py), the one
// place they are worked out.

// The rating words and the figures they are read as (SPEC D6), normal by default, as the backend reads them.
export const RATINGS = { slow: 90, normal: 100, fast: 110 } as const
export type Rating = keyof typeof RATINGS

// A study of N cycles takes N + 1 marks: one at each cycle start and the last one ending the last cycle.
export const marksNeeded = (cycles: number) => cycles + 1

// The marks with one more at `time`, in seconds; null when the study is fully marked or the time is not after the last
// mark (the backend refuses both too).
export function withMark(marks: number[], time: number, cycles: number): number[] | null {
  if (!Number.isFinite(time) || time < 0 || marks.length >= marksNeeded(cycles))
    return null
  const last = marks.at(-1)
  if (last !== undefined && time <= last)
    return null
  return [...marks, time]
}

// Every mark keeps a still, numbered as the mark is: mark k's still is cycle k's, the frame where it starts. The mark
// ending the last cycle keeps one too, so when the count is raised later it is already there as the next cycle's
// start; approval drops it otherwise (backend/app/storage.py, put_still).
// The cycles of the count with no still yet, which approval refuses (backend/app/storage.py, approve_study).
export function missingStills(cycles: number, stills: number[]): number[] {
  const kept = new Set(stills)
  return Array.from({ length: cycles }, (_, i) => i + 1).filter(cycle => !kept.has(cycle))
}

// A size limit as the page says it: whole gigabytes or megabytes (1024-based) where it is one, else bytes, as the
// backend's messages write it (backend/app/main.py, size_text).
export function sizeText(size: number): string {
  for (const [unit, name] of [[1024 ** 3, 'GB'], [1024 ** 2, 'MB']] as const) {
    if (size >= unit && size % unit === 0)
      return `${size / unit} ${name}`
  }
  return `${size} bytes`
}

// The cycles rated apart with one cycle's rating set, or taken back to the study's rating with null.
export function withCycleRating(ratings: Record<string, Rating>, cycle: number, rating: Rating | null) {
  const next = { ...ratings }
  if (rating === null)
    delete next[String(cycle)]
  else
    next[String(cycle)] = rating
  return next
}
