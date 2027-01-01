// The other apps of the toolset, as the front door's "Works with the other apps" names them (SPEC › Expectations,
// the owner's rule of 2027-01-01). Each entry's words are in the language files under worksWith.apps.<id>; `url` is
// the public repository of an app that is released, and null for one that is planned, which shows no link. The
// Sequence builder works without any of them: this list only says what each adds and which file goes where.

export type CoreAppId = 'albSam' | 'vsm' | 'layout' | 'simulator' | 'embroidery' | 'thread' | 'harness' | 'cutting'

export interface CoreApp {
  id: CoreAppId
  // The chain of core apps that read this app's files, or the optional calculators.
  group: 'chain' | 'calculators'
  url: string | null
}

export const CORE_APPS: readonly CoreApp[] = [
  { id: 'albSam', group: 'chain', url: 'https://github.com/ccmanuelf/alb-sam' },
  { id: 'vsm', group: 'chain', url: null },
  { id: 'layout', group: 'chain', url: null },
  { id: 'simulator', group: 'chain', url: null },
  { id: 'embroidery', group: 'calculators', url: 'https://github.com/ccmanuelf/embroidery-calculator' },
  { id: 'thread', group: 'calculators', url: 'https://github.com/ccmanuelf/thread-consumption-calculator' },
  { id: 'harness', group: 'calculators', url: 'https://github.com/ccmanuelf/panel-harness-calculator' },
  { id: 'cutting', group: 'calculators', url: 'https://github.com/ccmanuelf/cutting-room-calculator' },
]
