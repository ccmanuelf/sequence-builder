import { mkdtempSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { defineConfig } from '@playwright/test'
import { readPorts } from './ports.js'

// Each run starts from an empty database of its own, in a new temporary folder, and never the one SEQUENCE_BUILDER_DB
// names for everyday use. The folder is made once, here in the main process; the test workers inherit its name, and
// tests/e2e/teardown.ts removes it at the end.
process.env.SEQUENCE_BUILDER_E2E_DB ??= join(mkdtempSync(join(tmpdir(), 'sequence-builder-e2e-')), 'e2e.db')
// A backend a test starts by itself (backend-script.spec.ts) inherits this.
process.env.SEQUENCE_BUILDER_DB = process.env.SEQUENCE_BUILDER_E2E_DB

const backend = `http://127.0.0.1:${readPorts().backend}`

export default defineConfig({
  testDir: 'tests/e2e',
  reporter: 'list',
  globalTeardown: './tests/e2e/teardown.ts',
  use: {
    baseURL: backend,
    viewport: { width: 1280, height: 800 },
  },
  webServer: {
    // The real backend serving the real build, started the way the README starts it. It needs backend/.venv: see the
    // README.
    command: 'npm run build && npm run backend',
    url: `${backend}/api/health`,
    reuseExistingServer: false,
    env: { SEQUENCE_BUILDER_DB: process.env.SEQUENCE_BUILDER_E2E_DB },
    timeout: 120_000,
  },
})
