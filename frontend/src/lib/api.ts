// The page's one way to the backend. Every function here has a route in backend/app/main.py, and every route has a
// function here (no orphans). A refusal comes back as ApiError with the backend's own messages, so the page can show
// the step a check named.

import { noteDemoCopy } from '@/lib/demo'

// Who is using the app (GET /api/session): in solo mode its one user, Admin, with no sign-in; in team mode the signed-in
// account, or no one yet. `may` says what each of the page's controls may do, from the backend's one permission table
// (backend/app/access.py); the page hides a control its session may not use, and the backend refuses the call anyway.
export type Role = 'reader' | 'creator' | 'poweruser' | 'admin'
export const MAY_ACTIONS = ['edit', 'release', 'load_samples', 'approve_study', 'save_teardown', 'save_anatomy', 'change_settings', 'manage_accounts'] as const
export type MayAction = typeof MAY_ACTIONS[number]
export interface Session {
  mode: 'solo' | 'team'
  signed_in: boolean
  role: Role | null
  name: string | null
  // The engineer position, off by default: switched on, the app names the engineer beside a step's default owner.
  engineer_role: boolean
  // The public demo (SPEC D1): nothing is kept, and each visitor works in a private copy (backend/app/demo.py).
  demo: boolean
  may: Record<MayAction, boolean>
}

export function can(session: Session | null, action: MayAction) {
  return session?.may?.[action] === true
}

// An account as the Admin's screen lists it: never removed, only disabled; its password never leaves the backend.
export interface Account { id: number, name: string, role: Role, disabled: boolean, created_at: string, changed_at: string }

// What this install allows (GET /api/features): video upload and the AI draft are off in demo mode (SPEC D1); picture
// upload, for the manual Anatomy reveal, is on everywhere (SPEC S6, D8). The AI draft also says whether its owner switched it on, whether the claude executable is found, and
// when the notice of what it sends was confirmed.
export interface AiDraftState { demo: boolean, on: boolean, cli_found: boolean, notice_confirmed_at: string | null }
export interface Features {
  video_upload: boolean
  max_video_bytes: number
  video_types: string[]
  picture_upload: boolean
  max_picture_bytes: number
  picture_types: string[]
  ai_draft: AiDraftState
}
export interface InstallSettings { ai_draft: boolean, ai_notice_confirmed_at: string | null }

// The Anatomy reveal (SPEC S6, D8) as the backend keeps and works it out (backend/app/anatomy.py): the map's pictures,
// each part as a box on one picture with its name, phase and picks, each pick's basic minutes and the part's, every
// figure as exact decimal text; the steps a part may pick; and, once saved, each part's op ids and the corrections a
// later teardown made.
export interface PartBox { x: number, y: number, w: number, h: number }
export interface PartDetails { name: string, phase: string | null, picture: number, box: PartBox, picks: string[], ai: boolean }
export interface PickOption { id: string, from: 'starter' | 'library', key: string, en: string, es: string, kind?: string, smv?: number, system?: string, library?: { name: string, version: string } }
export interface PickFigure { id: string, from: 'starter' | 'library', key: string, en: string, es: string, basic_min: string, smv?: string, allowance_factor?: string, system?: string, tmu?: string, minutes_per_tmu?: string }
export interface PartFigures { errors: string[], picks: PickFigure[], basic_min: string | null }
export type AnatomyPart = PartDetails & { n: number, figures: PartFigures, op_ids?: string[] }
export interface AnatomyCorrection { part: number, teardown_id: number, version: number, replaced: string[], added: string[], corrected_at: string }
export interface Anatomy {
  id: number
  product_key: string
  version: number | null
  product_name: string | null
  created_at: string
  parts: AnatomyPart[]
  ai_draft: PartDetails[] | null
  ai_drafted_at: string | null
  status: 'open' | 'saved'
  saved_version: number | null
  saved_at: string | null
  pictures: { n: number, media: string }[]
  corrections: AnatomyCorrection[]
  missing: string[]
  complete: boolean
  settings: { pace_level: string, speed_term: string, personal_fatigue_percent: number, machine_delay_percent: number }
  phases: { key: string, en: string, es: string }[]
  options: PickOption[]
}

// A Self-doc study as the backend keeps and works it out (backend/app/studies.py): its marks in seconds, its readings,
// and, once every cycle is marked, the spread check and the basic minutes, each figure as exact decimal text.
export interface StudyReading { cycle: number, seconds: string, minutes: string, rating: number, rated_apart: boolean }
export interface StudySpread {
  factor: number
  confidence_percent: number
  accuracy_percent: number
  n: number
  sum: string
  sum_of_squares: string
  required: string
  wide: boolean
  offer_cycles: number | null
}
export interface SelfDocStudy {
  id: number
  product_key: string
  version: number
  op_id: string
  operation: string
  created_at: string
  video: boolean
  cycles: number
  marks: number[]
  rating: 'slow' | 'normal' | 'fast'
  cycle_ratings: Record<string, 'slow' | 'normal' | 'fast'>
  status: 'open' | 'approved'
  approved_version: number | null
  approved_at: string | null
  wide_spread: boolean
  stills: number[]
  marks_needed: number
  readings: StudyReading[]
  complete: boolean
  spread: StudySpread | null
  basic: { rated_sum: string, n: number, basic_min: string } | null
}
// The type a video is sent as: the browser's, or, where it gives none (a .mov on Windows, often), the one its name's
// extension says, from the types the backend takes (backend/app/main.py, VIDEO_TYPES); with neither, none, which the
// backend refuses by name.
const VIDEO_EXTENSIONS: Record<string, string> = { mp4: 'video/mp4', mov: 'video/quicktime', webm: 'video/webm' }
export function videoTypeOf(file: Blob & { name?: string }): string {
  if (file.type)
    return file.type
  const extension = file.name?.split('.').at(-1)?.toLowerCase() ?? ''
  return VIDEO_EXTENSIONS[extension] ?? 'application/octet-stream'
}

// A table-mode teardown as the backend keeps and works it out (backend/app/teardowns.py): each seam marked on playback,
// with its details once filled in and their figures, the GSD codes evaluation and each starter step picked, every
// figure as exact decimal text; and what a seam may take: its phases, the newest GSD library's codes and the newest
// starter library's steps that are not machine-sewn, the ones a seam may add as handling.
export interface HandlingPick { from: 'gsd_library' | 'starter', key: string }
export interface SeamDetails {
  operation: string
  phase: string
  length: { value: number | string | null, unit: string | null }
  rpm: number | string | null
  stitches_per_length: number | string | null
  guide: string
  stop: string
  handling: HandlingPick[]
  // The part of the version's parts map the seam corrects, left out for none.
  part?: number
}
export interface SeamStarter { key: string, en: string, es: string, kind: string, study?: string | null, machine_type?: string | null, smv: string, allowance_factor: string, basic_min: string, stored: number }
export interface SeamFigures {
  codes: string
  errors: string[]
  gsd: CodesAnswer | null
  starter: SeamStarter[]
  gsd_basic_min?: string
  // The seam's basic minutes, its GSD minutes and each starter step's; the GSD step stores only its own (stored).
  basic_min: string | null
  stored: number | null
}
export type TeardownSeam = { n: number, mark: number, figures: SeamFigures | null, part?: number } & Partial<SeamDetails>
export interface Teardown {
  id: number
  product_key: string
  version: number | null
  product_name: string | null
  created_at: string
  video: boolean
  seams: TeardownSeam[]
  status: 'open' | 'saved'
  saved_version: number | null
  saved_at: string | null
  stills: number[]
  complete: boolean
  settings: { pace_level: string, speed_term: string, personal_fatigue_percent: number, machine_delay_percent: number }
  phases: { key: string, en: string, es: string }[]
  gsd_library: { name: string, version: string, codes: { code: string, tmu: string, description: string }[] } | null
  starter_steps: { key: string, en: string, es: string, kind: string, smv: number }[]
  // The version's parts map, when it has one: the parts a seam may name, those whose estimated steps are still there.
  parts_map: { anatomy_id: number, parts: { n: number, name: string }[] } | null
}

export interface StudyMarking { cycles: number, marks: number[], rating: SelfDocStudy['rating'], cycle_ratings: SelfDocStudy['cycle_ratings'] }

export interface ProductRow {
  key: string
  product_name: string
  category: string | null
  latest_version: number
  status: 'draft' | 'released'
}

// A product the front door offers, with its newest released version (GET /api/released).
export interface ReleasedRow {
  key: string
  product_name: string
  category: string | null
  version: number
}

// The sample sequences' keys (backend/app/samples.py): both public t-shirt studies, loaded together.
export const SAMPLE_KEYS = ['sample-basic-t-shirt', 'sample-placket-t-shirt'] as const

// What loading the samples did (POST /api/samples): the keys it saved, and those already here, left as they were.
export interface SamplesLoaded { loaded: string[], present: string[] }

// The exports of a version besides its sequence file (backend/app/exports.py), and the languages their headings take.
export const EXPORT_KINDS = ['csv', 'xlsx', 'pdf'] as const
export type ExportKind = typeof EXPORT_KINDS[number]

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
  // The version's material list (format v1, materials): each line from a calculator import, on a step or on none.
  materials?: MaterialLine[]
}

// A calculator by its name and version, as a hand-off file names it and a step or material line keeps it.
export interface CalculatorName { name: string, version: string }

export interface MaterialLine {
  item: string
  unit: string
  quantity_per_piece: number
  source: string
  calculator?: CalculatorName
  op_id?: string
}

// A calculator's hand-off file as the backend reads it (backend/app/handoff.py), before anything is saved: each work
// line's minutes per piece and each material line's quantity per piece, with the figures they came from.
export interface HandoffWorkLine {
  line: number
  area: string
  step: string
  resource: string
  driver: string
  count: number
  minutes_per_unit: number
  minutes: number
  source: string
  taken: 'minutes_per_unit' | 'minutes'
  minutes_per_piece: number
  // Whether the minutes already hold the calculator's own allowance, so they land as the step's allowed minutes and its
  // basic minutes are worked back (backend/app/handoff.py, HARNESS_FIGURE_IS_ALLOWED).
  allowance_included: boolean
}

export interface HandoffMaterialLine {
  line: number
  item: string
  unit: string
  quantity: number
  source: string
  // The order's pieces the quantity was divided by, for a file that gives the whole order's; else null.
  divided_by: number | null
  quantity_per_piece: number
}

export interface HandoffRead {
  calculator: CalculatorName
  purpose: 'bom' | 'crp'
  created_at: string
  order: { name: string, quantity: number, unit: string }
  work_lines: HandoffWorkLine[]
  material_lines: HandoffMaterialLine[]
  flags: string[]
}

// Where a work line lands: a new step of the kind picked, or the new minutes of a step imported from the same
// calculator. Where a material line lands: a step of the sequence, a step this import makes, or none. Either may be
// left out (skip); the version's note names it.
export type WorkPlacement = { line: number, new: { kind: string } } | { line: number, replace: string } | { line: number, skip: true }
export type MaterialPlacement = { line: number, step: string | null } | { line: number, new_step_of: number } | { line: number, skip: true }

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
  // The slowest steps per piece, for the front door: those whose allowed minutes are at least the third highest, a tie
  // at the cut included (backend/app/main.py, slowest).
  slowest: string[]
  // Each coded step's codes, worked out again against the newest library, and whether they still give the stored
  // TMU and basic minutes (backend/app/main.py, coded_steps).
  coded: Record<string, CodedStep>
  // Each step imported from a calculator: its calculator, and whether the calculator's figure is the step's allowed
  // minutes, its own allowance included (backend/app/main.py, version_minutes).
  imported?: Record<string, { calculator: CalculatorName, allowance_included: boolean }>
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

// The built-in lists and the starter step library (backend/app/builtin_lists.py), each kept as numbered versions.
export const ENTRY_LISTS = ['phases_sewing', 'phases_harness', 'machine_types', 'stitch_classes'] as const
export const PHASE_LIST_NAMES = ['phases_sewing', 'phases_harness'] as const
export const STARTER = 'starter_steps'
export type EntryListName = typeof ENTRY_LISTS[number]
export type ListName = EntryListName | typeof STARTER

// A list entry: its key (for a phase, the phase key a sequence file holds) and its name in each language.
export interface ListEntry { key: string, en: string, es: string }

// A starter step. Its figure is an SMV, allowances included; a study's step also carries the SMV the study prints,
// which an edit of smv never changes.
export interface StarterStep {
  key: string
  study: string | null
  en: string
  es: string
  phase: string
  machine_type: string | null
  machine_type_from: 'study' | 'estimate' | null
  kind: Operation['kind']
  smv: number | string
  published_smv?: number
}

// A sample study (SPEC D4), with how many of its steps the version holds and the exact sum of their printed figures.
export interface Study {
  key: string
  citation: string
  short: string
  url: string
  retrieved: string
  operations: number
  printed_total: string
  steps: number
  published_sum: string
}

// A starter step's basic minutes for a version (POST /api/starter-steps/basic): its SMV ÷ the step's allowance factor,
// stored by the figure rule, and the allowed minutes those give, which are the SMV or the SMV to 5 places.
export interface StarterBasic {
  smv: string
  allowance_factor: string
  smv_is_allowed: boolean
  basic_min: string
  basic_time_min: number
  allowed_min: string
}

export interface ListVersionBase { version: number, based_on_version: number | null, saved_at: string }
export type EntryListVersion = ListVersionBase & { name: EntryListName, content: { entries: ListEntry[] } }
export type StarterVersion = ListVersionBase & { name: typeof STARTER, content: { steps: StarterStep[] }, studies: Study[] }
export type ListVersion = EntryListVersion | StarterVersion
export type ListContent = ListVersion['content']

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

function json(method: string, body: unknown): RequestInit {
  return { method, headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) }
}

// Sent on the window when the backend refuses a call for want of a sign-in (team mode, a session that ended): the app
// reads who is using it again and shows the sign-in screen (App.vue).
export const SIGNED_OUT = 'sequence-builder:signed-out'

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, init)
  noteDemoCopy(response)
  const body = await response.json().catch(() => null)
  if (!response.ok) {
    if (response.status === 401 && path !== '/api/session')
      window.dispatchEvent(new Event(SIGNED_OUT))
    throw new ApiError(response.status, messagesOf(body, response.status))
  }
  return body as T
}

export const api = {
  session: () => call<Session>('/api/session'),
  // Team mode: signing in and out. The session's token lives only in an HttpOnly cookie the browser keeps.
  signIn: (name: string, password: string) => call<Session>('/api/session', json('POST', { name, password })),
  signOut: () => call<Session>('/api/session', { method: 'DELETE' }),
  // Team mode on, with the Admin's own account named first, or off again.
  teamOn: (name: string, password: string) => call<Session>('/api/team', json('PUT', { on: true, name, password })),
  teamOff: () => call<Session>('/api/team', json('PUT', { on: false })),
  accounts: () => call<Account[]>('/api/accounts'),
  createAccount: (name: string, role: Role, password: string) => call<Account>('/api/accounts', json('POST', { name, role, password })),
  changeAccount: (id: number, change: { role?: Role, disabled?: boolean }) => call<Account>(`/api/accounts/${id}`, json('PUT', change)),
  resetPassword: (id: number, password: string) => call<Account>(`/api/accounts/${id}/password`, json('PUT', { password })),
  switchEngineerRole: (on: boolean) => call<{ engineer_role: boolean }>('/api/settings/engineer-role', json('PUT', { on })),
  products: () => call<ProductRow[]>('/api/products'),
  versions: (key: string) => call<VersionRow[]>(`/api/products/${encodeURIComponent(key)}/versions`),
  version: (key: string, version: number) =>
    call<SequenceFile>(`/api/products/${encodeURIComponent(key)}/versions/${version}`),
  minutes: (key: string, version: number) =>
    call<VersionMinutes>(`/api/products/${encodeURIComponent(key)}/versions/${version}/minutes`),
  // The saved file as a download, exactly the stored text. The page links to it, so the browser saves it as a file.
  fileUrl: (key: string, version: number) => `/api/products/${encodeURIComponent(key)}/versions/${version}/file`,
  // The version as CSV, XLSX or PDF, with headings in the language given. The page links to it, as to the file.
  exportUrl: (key: string, version: number, kind: ExportKind, lang: string) =>
    `/api/products/${encodeURIComponent(key)}/versions/${version}/export/${kind}?lang=${lang === 'es' ? 'es' : 'en'}`,
  // A draft released (SPEC D2): the same file with its status released, which the front door then offers. A version
  // already released comes back as it is.
  release: (key: string, version: number) =>
    call<SequenceFile>(`/api/products/${encodeURIComponent(key)}/versions/${version}/release`, { method: 'POST' }),
  released: () => call<ReleasedRow[]>('/api/released'),
  loadSamples: () => call<SamplesLoaded>('/api/samples', { method: 'POST' }),
  libraries: () => call<LibraryRow[]>('/api/libraries'),
  // The library file's bytes, sent as they are: the backend reads and checks the file itself.
  loadLibrary: async (file: Blob) => {
    const response = await fetch('/api/libraries', { method: 'POST', headers: { 'content-type': 'application/json' }, body: file })
    noteDemoCopy(response)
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
  // The newest version of each built-in list and of the starter library.
  lists: () => call<ListVersion[]>('/api/lists'),
  listVersions: (name: ListName) => call<ListVersionBase[]>(`/api/lists/${name}/versions`),
  listVersion: (name: ListName, version: number) => call<ListVersion>(`/api/lists/${name}/versions/${version}`),
  // Saved as the list's next version, based on the newest, which the backend checks.
  saveList: (name: ListName, content: ListContent, basedOnVersion: number) =>
    call<ListVersion>(`/api/lists/${name}/versions`, {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ based_on_version: basedOnVersion, content }),
    }),
  // A starter step's basic minutes, worked back from its SMV with the allowances of the version being edited.
  starterBasic: (smv: number | string, kind: string, settings: Record<string, unknown>) =>
    call<StarterBasic>('/api/starter-steps/basic', {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ smv, kind, settings }),
    }),
  // A calculator's hand-off file, sent as it is: what it holds and how each line lands.
  readHandoff: (file: Blob) => call<HandoffRead>('/api/handoff', { method: 'POST', headers: { 'content-type': 'application/json' }, body: file }),
  // The editor's content with the file's lines placed, saved as the next version. The file's text goes too: the
  // backend reads it again, so the minutes and quantities saved are the file's.
  saveImport: (key: string, content: SequenceContent, basedOnVersion: number, file: string, work: WorkPlacement[], materials: MaterialPlacement[]) =>
    call<SequenceFile>(`/api/products/${encodeURIComponent(key)}/imports`, {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ based_on_version: basedOnVersion, content, file, work, materials }),
    }),
  features: () => call<Features>('/api/features'),
  studies: (key: string) => call<SelfDocStudy[]>(`/api/products/${encodeURIComponent(key)}/studies`),
  newStudy: (key: string, version: number, opId: string) =>
    call<SelfDocStudy>(`/api/products/${encodeURIComponent(key)}/studies`, {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ version, op_id: opId }),
    }),
  study: (id: number) => call<SelfDocStudy>(`/api/studies/${id}`),
  // The video's bytes as the file holds them, with its type; the backend checks both and keeps it beside its database.
  uploadVideo: (id: number, file: Blob & { name?: string }) =>
    call<SelfDocStudy>(`/api/studies/${id}/video`, { method: 'PUT', headers: { 'content-type': videoTypeOf(file) }, body: file }),
  // The study's video, played back on the page while the study is open.
  videoUrl: (id: number) => `/api/studies/${id}/video`,
  markStudy: (id: number, marking: StudyMarking) =>
    call<SelfDocStudy>(`/api/studies/${id}`, { method: 'PUT', headers: { 'content-type': 'application/json' }, body: JSON.stringify(marking) }),
  putStill: (id: number, cycle: number, jpeg: Blob) =>
    call<SelfDocStudy>(`/api/studies/${id}/stills/${cycle}`, { method: 'PUT', headers: { 'content-type': 'image/jpeg' }, body: jpeg }),
  // A cycle's still; `taken` changes the address when the still is taken again, so the browser shows the new one.
  stillUrl: (id: number, cycle: number, taken: number) => `/api/studies/${id}/stills/${cycle}?taken=${taken}`,
  // An open study removed with its marks, ratings, stills and video; an approved one is refused.
  discardStudy: (id: number) => call<{ discarded: number }>(`/api/studies/${id}`, { method: 'DELETE' }),
  // Saves the next version with the step measured and deletes the video; tagged wide spread only when the readings
  // spread widely.
  approveStudy: (id: number, wideSpread: boolean) =>
    call<{ version: SequenceFile, study: SelfDocStudy }>(`/api/studies/${id}/approve`, {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ wide_spread: wideSpread }),
    }),
  teardowns: (key: string) => call<Teardown[]>(`/api/products/${encodeURIComponent(key)}/teardowns`),
  // The teardowns that start a new product, for the products screen.
  newProductTeardowns: () => call<Teardown[]>('/api/teardowns'),
  // A teardown of a saved version, or one that starts a new product with its name and settings.
  newTeardown: (key: string, start: { version: number } | { product_name: string, settings: typeof DEFAULT_SETTINGS }) =>
    call<Teardown>(`/api/products/${encodeURIComponent(key)}/teardowns`, {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify(start),
    }),
  uploadTeardownVideo: (id: number, file: Blob & { name?: string }) =>
    call<Teardown>(`/api/teardowns/${id}/video`, { method: 'PUT', headers: { 'content-type': videoTypeOf(file) }, body: file }),
  teardownVideoUrl: (id: number) => `/api/teardowns/${id}/video`,
  markSeam: (id: number, mark: number) =>
    call<Teardown>(`/api/teardowns/${id}/seams`, { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ mark }) }),
  undoSeam: (id: number) => call<Teardown>(`/api/teardowns/${id}/seams/last`, { method: 'DELETE' }),
  fillSeam: (id: number, n: number, details: SeamDetails) =>
    call<Teardown>(`/api/teardowns/${id}/seams/${n}`, { method: 'PUT', headers: { 'content-type': 'application/json' }, body: JSON.stringify(details) }),
  putSeamStill: (id: number, n: number, jpeg: Blob) =>
    call<Teardown>(`/api/teardowns/${id}/stills/${n}`, { method: 'PUT', headers: { 'content-type': 'image/jpeg' }, body: jpeg }),
  seamStillUrl: (id: number, n: number, taken: number) => `/api/teardowns/${id}/stills/${n}?taken=${taken}`,
  discardTeardown: (id: number) => call<{ discarded: number }>(`/api/teardowns/${id}`, { method: 'DELETE' }),
  // Saves the seams as draft steps tagged derived, as the next version or a new product's version 1; `lang` names a
  // new product's phases. The video is deleted.
  saveTeardown: (id: number, lang: string) =>
    call<{ version: SequenceFile, teardown: Teardown }>(`/api/teardowns/${id}/save`, {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ lang }),
    }),
  // Install settings: the AI draft's switch (its owner's) and the record that its notice was confirmed.
  settings: () => call<InstallSettings>('/api/settings'),
  switchAiDraft: (on: boolean) =>
    call<InstallSettings>('/api/settings/ai-draft', { method: 'PUT', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ on }) }),
  confirmAiNotice: () =>
    call<InstallSettings>('/api/settings/ai-notice', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ confirmed: true }) }),
  anatomies: (key: string) => call<Anatomy[]>(`/api/products/${encodeURIComponent(key)}/anatomies`),
  // The parts maps that start a new product, for the products screen.
  newProductAnatomies: () => call<Anatomy[]>('/api/anatomies'),
  // A parts map of a saved version, or one that starts a new product with its name and settings.
  newAnatomy: (key: string, start: { version: number } | { product_name: string, settings: typeof DEFAULT_SETTINGS }) =>
    call<Anatomy>(`/api/products/${encodeURIComponent(key)}/anatomies`, {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify(start),
    }),
  // A picture's bytes with its type; the backend checks both by the first bytes and keeps it in its database.
  addPicture: (id: number, file: Blob) =>
    call<Anatomy>(`/api/anatomies/${id}/pictures`, { method: 'POST', headers: { 'content-type': file.type || 'application/octet-stream' }, body: file }),
  pictureUrl: (id: number, n: number) => `/api/anatomies/${id}/pictures/${n}`,
  removePicture: (id: number, n: number) => call<Anatomy>(`/api/anatomies/${id}/pictures/${n}`, { method: 'DELETE' }),
  // The parts as the page holds them; the backend checks each and answers with its figures.
  putParts: (id: number, parts: PartDetails[]) =>
    call<Anatomy>(`/api/anatomies/${id}/parts`, { method: 'PUT', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ parts }) }),
  // The AI draft (SPEC D8): its parts come back for the user to review and edit; the backend keeps none as a part.
  aiDraft: (id: number) => call<{ draft: PartDetails[], anatomy: Anatomy }>(`/api/anatomies/${id}/ai-draft`, { method: 'POST' }),
  discardAnatomy: (id: number) => call<{ discarded: number }>(`/api/anatomies/${id}`, { method: 'DELETE' }),
  // Saves each part's picks as draft steps tagged estimated, as the next version or a new product's version 1, and
  // freezes the map; `lang` names the steps and a new product's phases.
  saveAnatomy: (id: number, lang: string) =>
    call<{ version: SequenceFile, anatomy: Anatomy }>(`/api/anatomies/${id}/save`, {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ lang }),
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
