import { describe, expect, it } from 'vitest'
import { apiProxy, proxiedOrigin } from '../../dev-proxy.js'

// The dev proxy's half of reaching the backend (backend/tests/test_gate.py checks the backend's half with what this
// proxy sends).
const ports = { backend: 8720, frontend: 5720 }

describe('the dev proxy', () => {
  it('sends the backend its own host', () => {
    const options = apiProxy(ports)
    expect(options.target).toBe('http://127.0.0.1:8720')
    expect(options.changeOrigin).toBe(true)
  })

  it('gives the dev page\'s own changes the backend\'s origin', () => {
    for (const origin of ['http://localhost:5720', 'http://127.0.0.1:5720', 'http://[::1]:5720', 'http://LOCALHOST:5720'])
      expect(proxiedOrigin(origin, ports), origin).toBe('http://127.0.0.1:8720')
  })

  it('passes any other origin on as it came, for the backend to refuse', () => {
    for (const origin of ['http://evil.example', 'http://localhost:5721', 'https://localhost:5720', 'null'])
      expect(proxiedOrigin(origin, ports), origin).toBe(origin)
    expect(proxiedOrigin(undefined, ports)).toBeUndefined()
  })

  it('rewrites the Origin header on each proxied request that has one', () => {
    let listener: ((proxyReq: { setHeader: (name: string, value: string) => void }, req: { headers: Record<string, string | string[] | undefined> }) => void) | undefined
    apiProxy(ports).configure({ on: (_event, given) => { listener = given } })
    const set: [string, string][] = []
    const proxyReq = { setHeader: (name: string, value: string) => { set.push([name, value]) } }
    listener!(proxyReq, { headers: { origin: 'http://localhost:5720' } })
    listener!(proxyReq, { headers: { origin: 'http://evil.example' } })
    listener!(proxyReq, { headers: {} })
    expect(set).toEqual([['origin', 'http://127.0.0.1:8720'], ['origin', 'http://evil.example']])
  })
})
