// Keep the credential policy explicit at each call site.
export function apiRequest(path: string, options: RequestInit & { credentials: RequestCredentials }) {
  const timeout = AbortSignal.timeout(15000)
  return fetch('/api/v1' + path, {
    cache: 'no-store',
    redirect: 'error',
    ...options,
    signal: options.signal ? AbortSignal.any([options.signal, timeout]) : timeout,
  })
}
