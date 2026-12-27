// The built-in lists and the starter step library as the page uses them, in plain TypeScript so they are tested
// without a browser: an entry's name in the language on screen, the edits a list's next version is made of, and a
// starter step turned into a step of the editor. Nothing here checks a list: the backend does, when the next version
// is saved, and its messages name the entry (backend/app/builtin_lists.py).

import type { EntryListVersion, ListEntry, ListVersion, Operation, StarterStep, StarterVersion, Study } from '@/lib/api'
import type { StepRow } from '@/lib/steps'
import { ENTRY_LISTS, PHASE_LIST_NAMES, STARTER } from '@/lib/api'
import { plainNumber, readMinutes } from '@/lib/steps'

export type Named = Pick<ListEntry, 'en' | 'es'>

// An entry's name in the language on screen.
export function nameIn(entry: Named, locale: string): string {
  return locale.startsWith('es') ? entry.es : entry.en
}

const same = (text: string) => text.trim().replace(/\s+/g, ' ').toLocaleLowerCase()

// The entry named by the text, in either language, case and runs of spaces ignored.
export function matchEntry<T extends Named>(entries: readonly T[], text: string): T | undefined {
  const wanted = same(text)
  return wanted === '' ? undefined : entries.find(entry => same(entry.en) === wanted || same(entry.es) === wanted)
}

// A key made from a name, as phase keys are written in a sequence file (lower case, a to z, 0 to 9, words joined by
// "_"), made unique among `taken` with a number after it. A name with no letter or digit gives "entry".
export function keyFor(name: string, taken: Iterable<string>): string {
  const base = name.normalize('NFKD').replace(/[\u0300-\u036F]/g, '').toLowerCase()
    .replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, '').slice(0, 56) || 'entry'
  const used = new Set(taken)
  let key = base
  for (let n = 2; used.has(key); n += 1)
    key = `${base}_${n}`
  return key
}

export function entryList(lists: readonly ListVersion[] | null, name: typeof ENTRY_LISTS[number]): ListEntry[] {
  return (lists?.find(list => list.name === name) as EntryListVersion | undefined)?.content.entries ?? []
}

export function starterOf(lists: readonly ListVersion[] | null): StarterVersion | undefined {
  return lists?.find(list => list.name === STARTER) as StarterVersion | undefined
}

// Every phase of the two phase lists, by key.
export function phaseEntries(lists: readonly ListVersion[] | null): ListEntry[] {
  return PHASE_LIST_NAMES.flatMap(name => entryList(lists, name))
}

// A list entry added at the end, with a key made from its English name; renamed; or removed.
export function addEntry(entries: readonly ListEntry[], en: string, es: string): ListEntry[] {
  return [...entries, { key: keyFor(en, entries.map(entry => entry.key)), en, es }]
}

export function renameEntry(entries: readonly ListEntry[], key: string, names: Partial<Named>): ListEntry[] {
  return entries.map(entry => entry.key === key ? { ...entry, ...names } : entry)
}

export function removeEntry<T extends { key: string }>(entries: readonly T[], key: string): T[] {
  return entries.filter(entry => entry.key !== key)
}

// A starter step added on this install: it has no study, and its machine type, if any, is an estimate. Its SMV goes
// to the backend as a number when it reads as one, and as the text typed otherwise, for the backend to refuse.
export function addStarter(steps: readonly StarterStep[], fields: { en: string, es: string, phase: string,
  machineType: string, kind: string, minutes: string }): StarterStep[] {
  return [...steps, {
    key: keyFor(fields.en, steps.map(step => step.key)),
    study: null,
    en: fields.en,
    es: fields.es,
    phase: fields.phase,
    machine_type: fields.machineType === '' ? null : fields.machineType,
    machine_type_from: fields.machineType === '' ? null : 'estimate',
    kind: fields.kind as StarterStep['kind'],
    smv: readMinutes(fields.minutes),
  }]
}

// A starter step renamed or retimed. A study's step keeps the SMV its study prints.
export function editStarter(steps: readonly StarterStep[], key: string, change: { en?: string, es?: string,
  minutes?: string }): StarterStep[] {
  return steps.map(step => step.key !== key
    ? step
    : {
        ...step,
        ...(change.en !== undefined ? { en: change.en } : {}),
        ...(change.es !== undefined ? { es: change.es } : {}),
        ...(change.minutes !== undefined ? { smv: readMinutes(change.minutes) } : {}),
      })
}

// Where a starter step's SMV is from: its study, unchanged; its study, changed on this install; or this install.
export function starterOrigin(step: StarterStep): 'study' | 'changed' | 'added' {
  if (step.study === null)
    return 'added'
  return step.smv === step.published_smv ? 'study' : 'changed'
}

// The note a starter step carries into a sequence file (format v1, operation.notes): where the step came from, in one
// stable text whatever the language on screen, as "Starter step: Rahman et al. 2023, IJIM 17(3), estimate".
export function starterNote(step: StarterStep, studies: readonly Study[]): string {
  const study = studies.find(item => item.key === step.study)
  return `Starter step: ${study ? study.short : 'added on this install'}, estimate`
}

// A machine type or stitch class as a sequence file stores it: an entry of its list by its English name, whatever the
// language on screen, and a value outside the list as typed, trimmed.
export function storedName(entries: readonly ListEntry[], text: string): string {
  const trimmed = text.trim()
  return matchEntry(entries, trimmed)?.en ?? trimmed
}

// A starter step as a new step of the editor: method estimate, source estimated, its phase and kind, its machine type
// by its English name (storedName), its note (starterNote), and the basic minutes the backend worked back from its SMV
// with the version's allowances (api.starterBasic), so its allowed minutes are the SMV. It is edited afterwards like any
// step: new minutes typed make it a step whose minutes were entered (steps.ts, operationFrom).
export function starterRow(step: StarterStep, opId: string, number: number, machineTypes: readonly ListEntry[],
  locale: string, basicMinutes: number, note: string): StepRow {
  const machine = machineTypes.find(entry => entry.key === step.machine_type)
  const origin: Operation = {
    op_id: opId,
    step: number,
    phase: step.phase,
    operation: nameIn(step, locale),
    kind: step.kind,
    predecessors: [],
    method: 'estimate',
    basic_time_min: basicMinutes,
    time_basis: 'per_piece',
    source: 'estimated',
    notes: note,
  }
  return {
    op_id: opId,
    step: number,
    operation: nameIn(step, locale),
    phase: step.phase,
    kind: step.kind,
    predecessors: '',
    basic: plainNumber(basicMinutes),
    machineRun: '',
    timeBasis: 'per_piece',
    method: 'estimate',
    codes: '',
    tmu: '',
    mods: '',
    rpm: '',
    density: '',
    lengthUnit: '',
    machineTool: machine ? machine.en : (step.machine_type ?? ''),
    stitchClass: '',
    calculator: '',
    origin,
  }
}
