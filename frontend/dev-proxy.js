// The dev server's proxy for /api (npm run dev), to the backend on BACKEND_PORT. The backend answers a change only from
// its own origin, and in solo mode only at localhost, 127.0.0.1 or [::1] on its own port (backend/app/gate.py). So the
// proxy sends the backend's own host, and a change the dev page itself makes, from localhost, 127.0.0.1 or [::1] on
// FRONTEND_PORT, carries the backend's own origin; an Origin from anywhere else passes on as it came, and the backend
// refuses it. Sec-Fetch-Site passes on unchanged, so a change sent from another site is refused here too.

/** @param {{ backend: number, frontend: number }} ports */
export function backendOrigin(ports) {
  return `http://127.0.0.1:${ports.backend}`
}

/**
 * The Origin the proxy sends on: the backend's own for the dev page's, any other as it came.
 * @param {string | undefined} origin
 * @param {{ backend: number, frontend: number }} ports
 * @returns {string | undefined}
 */
export function proxiedOrigin(origin, ports) {
  const devPage = ['localhost', '127.0.0.1', '[::1]'].map(host => `http://${host}:${ports.frontend}`)
  return origin !== undefined && devPage.includes(origin.toLowerCase()) ? backendOrigin(ports) : origin
}

/**
 * Vite's proxy options for /api.
 * @param {{ backend: number, frontend: number }} ports
 */
export function apiProxy(ports) {
  return {
    target: backendOrigin(ports),
    // The Host header the backend gets: its own, 127.0.0.1:BACKEND_PORT, not the dev server's.
    changeOrigin: true,
    /** @param {{ on: (event: 'proxyReq', listener: (proxyReq: { setHeader: (name: string, value: string) => void }, req: { headers: Record<string, string | string[] | undefined> }) => void) => void }} proxy */
    configure(proxy) {
      proxy.on('proxyReq', (proxyReq, req) => {
        const origin = req.headers.origin
        if (typeof origin === 'string')
          proxyReq.setHeader('origin', /** @type {string} */ (proxiedOrigin(origin, ports)))
      })
    },
  }
}
