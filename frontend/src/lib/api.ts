// The page's one way to the backend. Every function here has a route in backend/app/main.py, and every route has a
// function here (no orphans). A refusal comes back as ApiError with the backend's own messages, so the page can show
// the step a check named.

export interface Session { mode: 'solo' | 'team', role: 'reader' | 'creator' | 'poweruser' | 'admin' }

export interface ProductRow {
  key: string
  product_name: string
  category: string | null
  latest_version: number
  status: 'draft' | 'released'
}

export interface VersionRow {
  version: number
  based_on_version: number | null
  status: 'draft' | 'released'
  note: string | null
  saved_at: string
}

export interface Operation {
  op_id: string
  step: number
  phase: string
  operation: string
  kind: 'manual' | 'machine_held' | 'bundle_handling'
  predecessors: string[]
  method: string
  basic_time_min: number
  time_basis: 'per_piece' | 'per_bundle'
  source: string
  [field: string]: unknown
}

export interface SequenceContent {
  sequence: {
    key: string
    product_name: string
    category?: string
    language?: 'en' | 'es'
    status: 'draft' | 'released'
    note?: string
  }
  settings: Record<string, unknown>
  phases: { key: string, name: string }[]
  operations: Operation[]
}

export interface SequenceFile extends SequenceContent {
  created_at: string
  sequence: SequenceContent['sequence'] & { version: number, based_on_version: number | null }
}

// A saved version's minutes, worked out by the backend (backend/app/allowances.py), the one place allowed minutes are
// worked out. Every figure is exact decimal text, shown with every digit it has.
export interface StepMinutes {
  op_id: string
  kind: Operation['kind']
  time_basis: Operation['time_basis']
  basic_min: string
  machine_run_min: string | null
  machine_delay_applies: boolean
  allowance_factor: string
  allowed_min: string
}

export interface VersionMinutes {
  allowance_form: 'add-on'
  personal_fatigue_percent: string
  machine_delay_percent: string
  personal_fatigue_decimal: string
  machine_delay_decimal: string
  steps: StepMinutes[]
  per_piece_total: { op_ids: string[], basic_min: string, allowed_min: string } | null
  // Each coded step's codes, worked out again against the newest library, and whether they still give the stored
  // TMU and basic minutes (backend/app/main.py, coded_steps).
  coded: Record<string, CodedStep>
}

// The time systems whose steps carry codes (backend/app/libraries.py, SYSTEMS).
export const CODED_SYSTEMS = ['MTM-1', 'MTM-SD', 'MTM-MEK', 'MTM-2', 'GSD', 'BasicMOST', 'MODAPTS'] as const
export type CodedSystem = typeof CODED_SYSTEMS[number]

// The pace levels a sequence file names (format v1, settings.pace_level).
export const PACE_LEVELS = ['MTM100', 'BSI100'] as const

// The speed terms a sequence file names (format v1, settings.speed_term): banded by RPM, the default, or the
// high-speed factor (backend/app/gsd.py).
export const SPEED_TERMS = ['banded_rpm', 'high_speed_factor'] as const

// A GSD step's length units (format v1, operation.sewing.length_unit): stitches per inch with inches, or per cm with cm.
export const LENGTH_UNITS = ['in', 'cm'] as const

// A GSD step's sewing inputs as sent: each a number when it reads as one, else the text typed, for the backend to
// refuse; a field left blank is left out, and the backend names it.
export interface SewingInputs { rpm?: number | string, stitches_per_length?: number | string, length_unit?: string }

// A GSD sewing burst worked out by the backend (backend/app/gsd.py): every figure decimal text, exact when its
// decimal ends, else rounded half up by the figure rule, FIGURE_RULE (the answer's `inexact` says so).
export interface BurstAnswer {
  code: string
  count: number
  length: string
  unit: typeof LENGTH_UNITS[number]
  guide: string
  guide_factor: string
  stop: string
  stop_tmu: string
  rpm: string
  stitches_per_length: string
  mst: string
  speed: {
    mode: typeof SPEED_TERMS[number]
    factor: string
    band_from?: string
    band_below?: string | null
    stitches_per_cm?: string
    rate_of_feed?: string
    feed_limit?: string
    above_limit?: boolean
    mst_per_cm?: string
  }
  sewing_term: string
  start_stop_tmu: string
  tmu: string
  tmu_total: string
  minutes: string
}

// A time-system library by its name and version.
export interface LibraryName { name: string, version: string }

// A BasicMOST row's part as the backend reads it (backend/app/basic_most.py): a parameter letter and its index value, or
// a bracket with its frequency, the parts it encloses, their index sum and that sum times the frequency.
export type MostPart = { letter: string, index: number } | { frequency: number, parts: MostPart[], sum: number, total: number }

// A step's codes worked out by the backend (backend/app/codes.py): every figure exact decimal text.
// A GSD step's answer also has its sewing bursts and the speed term they took; its library is null when only sewing
// codes were worked out.
export interface CodesAnswer {
  system: CodedSystem
  pace_level: typeof PACE_LEVELS[number]
  library: LibraryName | null
  codes: { code: string, count: number, tmu_each: string, tmu: string }[]
  tmu_sum: string
  minutes_per_tmu: string
  basic_min: string
  speed_term?: typeof SPEED_TERMS[number] | null
  bursts?: BurstAnswer[]
  inexact?: boolean
  // A BasicMOST step's row (backend/app/basic_most.py): the model its letters fit, its parts, the index sum and the TMU
  // per index (10).
  model?: { name: string, letters: string[] }
  parts?: MostPart[]
  index_sum?: string
  tmu_per_index?: string
  // A MODAPTS step's codes (backend/app/modapts.py): each code's MODs, their sum, the seconds, and the TMU per MOD,
  // from 0.129 s per MOD and 0.036 s per TMU, by the figure rule.
  mods?: { code: string, mods: string }[]
  mods_sum?: string
  seconds_per_mod?: string
  seconds?: string
  seconds_per_tmu?: string
  tmu_per_mod?: string
}

export interface CodedStep {
  system: CodedSystem
  codes: string | null
  evaluation: CodesAnswer | null
  errors: string[]
  // The step's codes the newest library does not hold: the next save is refused until they are back or the step changes.
  missing: string[]
  // The library the step was saved with (none in a file saved before the format named it), and the newest loaded.
  saved_library: LibraryName | null
  newest_library: LibraryName | null
  agrees: boolean
}

// A loaded time-system library, as GET /api/libraries lists it, newest first.
export interface LibraryRow {
  system: CodedSystem
  name: string
  version: string
  source: string
  licence_holder: string
  // Its codes, or for a BasicMOST library its sequence models.
  code_count: number
  loaded_at: string
  in_use: boolean
}

export class ApiError extends Error {
  constructor(readonly status: number, readonly messages: string[]) {
    super(messages.join('; '))
  }
}

// The reader's messages, the API's own words, or the framework's checks on a malformed request, in that order.
function messagesOf(body: any, status: number): string[] {
  return Array.isArray(body?.errors)
    ? body.errors
    : typeof body?.detail === 'string'
      ? [body.detail]
      : Array.isArray(body?.detail)
        ? body.detail.map((item: { msg?: unknown }) => String(item?.msg ?? item))
        : [`HTTP ${status}`]
}

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, init)
  const body = await response.json().catch(() => null)
  if (!response.ok)
    throw new ApiError(response.status, messagesOf(body, response.status))
  return body as T
}

export const api = {
  session: () => call<Session>('/api/session'),
  products: () => call<ProductRow[]>('/api/products'),
  versions: (key: string) => call<VersionRow[]>(`/api/products/${encodeURIComponent(key)}/versions`),
  version: (key: string, version: number) =>
    call<SequenceFile>(`/api/products/${encodeURIComponent(key)}/versions/${version}`),
  minutes: (key: string, version: number) =>
    call<VersionMinutes>(`/api/products/${encodeURIComponent(key)}/versions/${version}/minutes`),
  // The saved file as a download, exactly the stored text. The page links to it, so the browser saves it as a file.
  fileUrl: (key: string, version: number) => `/api/products/${encodeURIComponent(key)}/versions/${version}/file`,
  libraries: () => call<LibraryRow[]>('/api/libraries'),
  // The library file's bytes, sent as they are: the backend reads and checks the file itself.
  loadLibrary: async (file: Blob) => {
    const response = await fetch('/api/libraries', { method: 'POST', headers: { 'content-type': 'application/json' }, body: file })
    const body = await response.json().catch(() => null)
    if (!response.ok)
      throw new ApiError(response.status, messagesOf(body, response.status))
    return { row: body as LibraryRow, created: response.status === 201 }
  },
  // A GSD step sends its speed term and sewing inputs too; the backend reads them only on a GSD step.
  evaluateCodes: (system: string, codes: string, paceLevel: string, speedTerm?: string, sewing?: SewingInputs | null) =>
    call<CodesAnswer>('/api/codes/evaluate', {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ system, codes, pace_level: paceLevel, speed_term: speedTerm, sewing: sewing ?? null }),
    }),
  saveVersion: (key: string, content: SequenceContent, basedOnVersion: number | null) =>
    call<SequenceFile>(`/api/products/${encodeURIComponent(key)}/versions`, {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ based_on_version: basedOnVersion, content }),
    }),
}

// A product's key, made from its name: lower case, a to z and 0 to 9, words joined by "-" (the format's rule).
export function keyFrom(name: string) {
  return name.normalize('NFKD').replace(/[\u0300-\u036F]/g, '').toLowerCase()
    .replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 64)
}

// The settings a new product starts with, from SPEC.md › Expectations: MTM100, the speed term banded by RPM,
// add-on allowances of 15% personal and fatigue and 5% machine delay. All are defaults the user may change later.
export const DEFAULT_SETTINGS = {
  settings_version: 1,
  pace_level: 'MTM100',
  speed_term: 'banded_rpm',
  allowance_form: 'add-on',
  personal_fatigue_percent: 15,
  machine_delay_percent: 5,
  figure_name: 'SAM',
}

// The kinds of step the format knows (format v1, operation.kind).
export const KINDS = ['manual', 'machine_held', 'bundle_handling'] as const

// A step's time basis (format v1, operation.time_basis): its minutes are per piece, or per bundle.
export const TIME_BASES = ['per_piece', 'per_bundle'] as const

// The built-in phase lists, per domain (SPEC D5). Each is a phase key in the format; its name comes from the locale.
export const PHASE_LISTS = [
  { domain: 'sewing', phases: ['cutting', 'prep', 'fusing', 'assembly', 'attachment', 'closure', 'finishing', 'hemming', 'labeling', 'qc', 'pressing', 'packing'] },
  { domain: 'harness', phases: ['kitting', 'cut_strip', 'crimp', 'route', 'splice', 'harness_assembly', 'test', 'label', 'pack'] },
] as const
