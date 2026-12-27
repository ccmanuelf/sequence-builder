// The table-mode teardown on the page (SPEC S5, AC6). The page records where each seam's mark falls in the video, takes
// its still and sends each seam's details as typed; every figure comes back from the backend
// (backend/app/teardowns.py), the one place they are worked out.
import type { HandlingPick, SeamDetails, TeardownSeam } from '@/lib/api'
import { readMinutes } from '@/lib/steps'

// The guide and stop letters a sewing code carries (backend/app/gsd.py, GUIDES and STOPS).
export const GUIDES = ['N', 'L', 'M', 'H'] as const
export const STOPS = ['A', 'B', 'C'] as const

// A seam's details as typed: numbers as text, the unit, guide and stop blank until picked (none has a default).
export interface SeamForm {
  operation: string
  phase: string
  length: string
  unit: string
  rpm: string
  density: string
  guide: string
  stop: string
  handling: HandlingPick[]
  // The part of the version's parts map the seam corrects, by number, or blank for none.
  part: string
}

// The marks with one more at `time`, in seconds; null when the time is not after the last mark (the backend refuses it
// too).
export function withSeamMark(marks: number[], time: number): number[] | null {
  if (!Number.isFinite(time) || time < 0)
    return null
  const last = marks.at(-1)
  return last !== undefined && time <= last ? null : [...marks, time]
}

const text = (value: unknown) => value === null || value === undefined ? '' : String(value)

// The form for a seam: its details as kept, or blank for a seam only marked.
export function formOf(seam: TeardownSeam): SeamForm {
  return {
    operation: seam.operation ?? '',
    phase: seam.phase ?? '',
    length: text(seam.length?.value),
    unit: seam.length?.unit ?? '',
    rpm: text(seam.rpm),
    density: text(seam.stitches_per_length),
    guide: seam.guide ?? '',
    stop: seam.stop ?? '',
    handling: [...(seam.handling ?? [])],
    part: seam.part === undefined ? '' : String(seam.part),
  }
}

// The seam's details as sent. A number typed with a point or a comma is sent as a number; other text as typed; a blank
// is left out, so the backend names it: a blank is never read as 0, and the unit has no default.
export function detailsOf(form: SeamForm): SeamDetails {
  const details: Record<string, unknown> = { operation: form.operation, phase: form.phase, guide: form.guide, stop: form.stop, handling: form.handling }
  const length: Record<string, unknown> = {}
  if (form.length.trim() !== '')
    length.value = readMinutes(form.length)
  if (form.unit !== '')
    length.unit = form.unit
  details.length = length
  if (form.rpm.trim() !== '')
    details.rpm = readMinutes(form.rpm)
  if (form.density.trim() !== '')
    details.stitches_per_length = readMinutes(form.density)
  if (form.part !== '')
    details.part = Number(form.part)
  return details as unknown as SeamDetails
}

// The seams with no still yet, which the save refuses (backend/app/storage.py, save_teardown).
export function seamsWithoutStill(count: number, stills: number[]): number[] {
  const kept = new Set(stills)
  return Array.from({ length: count }, (_, i) => i + 1).filter(n => !kept.has(n))
}
