import { ref } from 'vue'

// The public demo keeps nothing (SPEC D1; backend/app/demo.py): each visitor works in a private copy that the backend
// discards after a while unused, or when too many are live. A call whose copy was discarded gets a fresh one, and its
// answer says so in this header, so the page can tell the visitor (DemoNotice.vue). The same header says when the demo
// has no room for a new copy ("full", 503) and when the visitor's copy is at its limit ("copy-full", 507).
export const DEMO_COPY = 'x-demo-copy'

const restarted = ref(false)
const full = ref(false)
const copyFull = ref(false)

export function useDemoRestarted() {
  return restarted
}

export function useDemoFull() {
  return full
}

export function useDemoCopyFull() {
  return copyFull
}

/** Notes what an answer says of the visitor's copy: started again fresh, no room for one, or at its limit. */
export function noteDemoCopy(response: Response) {
  const copy = response.headers?.get(DEMO_COPY)
  if (copy === 'restarted')
    restarted.value = true
  if (copy === 'full')
    full.value = true
  else if (response.ok)
    full.value = false
  if (copy === 'copy-full')
    copyFull.value = true
}

export function resetDemoCopy() {
  restarted.value = false
  full.value = false
  copyFull.value = false
}
