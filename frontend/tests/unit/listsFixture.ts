import type { ListVersion } from '@/lib/api'

// The built-in lists as GET /api/lists answers them, cut down and made up for the page's tests; the shipped lists
// and their checks are in backend/app/builtin_lists.py and backend/tests/test_lists.py.
const at = '2027-01-05T10:00:00Z'
export const LISTS: ListVersion[] = [
  { name: 'phases_sewing', version: 1, based_on_version: null, saved_at: at, content: { entries: [
    { key: 'assembly', en: 'Assembly', es: 'Ensamble' },
    { key: 'attachment', en: 'Attachment', es: 'Pegado' },
    { key: 'hemming', en: 'Hemming', es: 'Dobladillo' },
  ] } },
  { name: 'phases_harness', version: 1, based_on_version: null, saved_at: at, content: { entries: [
    { key: 'kitting', en: 'Kitting', es: 'Kiteo' },
  ] } },
  { name: 'machine_types', version: 2, based_on_version: 1, saved_at: at, content: { entries: [
    { key: 'overlock', en: 'Overlock', es: 'Overlock' },
    { key: 'single_needle_lockstitch', en: 'Single-needle lockstitch', es: 'Recta de una aguja' },
    { key: 'manual_table', en: 'Manual table', es: 'Mesa manual' },
  ] } },
  { name: 'stitch_classes', version: 1, based_on_version: null, saved_at: at, content: { entries: [
    { key: '301', en: '301 lockstitch', es: '301 pespunte' },
    { key: '504', en: '504 three-thread overedge', es: '504 sobrehilado de tres hilos' },
  ] } },
  { name: 'starter_steps', version: 1, based_on_version: null, saved_at: at, content: { steps: [
    { key: 's1', study: 'study-a', en: 'Join the shoulders', es: 'Unir los hombros', phase: 'assembly', machine_type: 'overlock', machine_type_from: 'estimate', kind: 'machine_held', smv: 0.336, published_smv: 0.336 },
    { key: 's2', study: 'study-a', en: 'Trim threads', es: 'Cortar hilos', phase: 'hemming', machine_type: 'manual_table', machine_type_from: 'estimate', kind: 'manual', smv: 0.3, published_smv: 0.241 },
    { key: 'own', study: null, en: 'Fold the tee', es: 'Doblar la playera', phase: 'kitting', machine_type: null, machine_type_from: null, kind: 'manual', smv: 0.25 },
  ] }, studies: [
    { key: 'study-a', citation: 'Someone (2020), A made-up journal', short: 'Someone 2020, MJ 1(1)', url: 'https://example.org/study-a', retrieved: '2026-12-27', operations: 2, printed_total: '0.577', steps: 2, published_sum: '0.577' },
  ] },
]

// A fetch that answers GET /api/lists with LISTS, and hands every other call to `rest`, so a test's own backend sees
// only the calls it is about. A list's versions are listed as
// 1 up to the version LISTS holds.
export function withLists(rest: (path: string, init?: RequestInit) => Promise<Response>) {
  return async (path: string, init?: RequestInit) => {
    if (init?.method === undefined && path === '/api/lists')
      return new Response(JSON.stringify(LISTS), { status: 200 })
    const versions = /^\/api\/lists\/([a-z_]+)\/versions$/.exec(path)
    const list = LISTS.find(item => item.name === versions?.[1])
    if (init?.method === undefined && list) {
      const rows = Array.from({ length: list.version }, (_, i) => ({ version: list.version - i, based_on_version: list.version - i > 1 ? list.version - i - 1 : null, saved_at: at }))
      return new Response(JSON.stringify(rows), { status: 200 })
    }
    return rest(path, init)
  }
}
