// npm run backend: starts the backend on BACKEND_PORT, from ports.js. It serves the built page, so run `npm run build`
// first. The README's Run section and the browser tests both start it this way.
import { spawn } from 'node:child_process'
import { fileURLToPath } from 'node:url'
import { readPorts } from '../ports.js'

const backend = fileURLToPath(new URL('../../backend/', import.meta.url))
const { backend: port } = readPorts()
// The address the backend listens on: 127.0.0.1, this machine only, unless SEQUENCE_BUILDER_HOST names another, to
// share a team install over the network (0.0.0.0 for every address of this machine). In solo mode the backend still
// answers only this machine, at localhost on its own port (backend/app/gate.py), so another host serves other machines
// nothing until an Admin turns team mode on. Shared, it needs https in front: see the README's "Sharing a team install".
const host = process.env.SEQUENCE_BUILDER_HOST || '127.0.0.1'
// The public demo (SEQUENCE_BUILDER_DEMO=1) answers every machine, each visitor in a private copy that is not kept
// (backend/app/demo.py).
if (process.env.SEQUENCE_BUILDER_DEMO === '1') {
  console.log(`Public demo on ${host}, port ${port}: it answers every machine, and nothing a visitor does is kept.`)
}
else if (!['127.0.0.1', 'localhost', '::1'].includes(host)) {
  console.log(`Listening on ${host}: in solo mode the app still answers only this machine, at http://localhost:${port}. `
    + 'Turn team mode on to share it, behind https (see the README).')
}

const server = spawn(
  `${backend}.venv/bin/python`,
  ['-m', 'uvicorn', '--factory', 'app.main:create_app', '--host', host, '--port', String(port)],
  { cwd: backend, stdio: 'inherit' },
)

server.on('error', (error) => {
  console.error(`Could not start the backend: ${error.message}. See the README's Install section.`)
  process.exit(1)
})

// Ctrl-C in a terminal reaches the backend too, and it stops by itself. A SIGINT sent to this process alone (kill -INT,
// or a tool that stops only its own child) does not, so if the backend is still running a moment later, ask it to
// stop. With SIGTERM, not SIGINT: a second SIGINT makes uvicorn skip its clean shutdown.
process.on('SIGINT', () => {
  setTimeout(() => {
    if (server.exitCode === null && server.signalCode === null)
      server.kill('SIGTERM')
  }, 500)
})
// A plain kill reaches only this process, so pass it on.
process.on('SIGTERM', () => server.kill('SIGTERM'))

// Exit the way the backend did: with its code, or by the same signal, so a clean stop doesn't read as a failure.
server.on('exit', (code, signal) => {
  if (!signal)
    process.exit(code)
  process.removeAllListeners(signal)
  process.kill(process.pid, signal)
})
