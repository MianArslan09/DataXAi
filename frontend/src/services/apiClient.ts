import type { AuthenticatedUser, AuthService } from './contracts'
import { makeUser } from '../auth/identity'

type Json = Record<string, unknown>
const expired = 'Session expired. Sign in again.'

export class ApiError extends Error {
  readonly status: number
  readonly code: string

  constructor(status: number, code: string, message: string) {
    super(message)
    this.status = status
    this.code = code
  }
}

async function request<T = Json>(path: string, options: RequestInit = {}): Promise<T> {
  let response: Response
  try {
    response = await fetch(path, {
      ...options,
      signal: AbortSignal.timeout(options.body instanceof FormData ? 120000 : 12000),
      credentials: 'omit',
      cache: 'no-store',
      redirect: 'error',
    })
  } catch {
    throw new Error('Django is unavailable. Check the connection and try again.')
  }
  if (!response.ok) {
    const body = await response.json().catch(() => null)
    const code = typeof body?.error?.code === 'string' ? body.error.code : 'error'
    let message = 'Django could not complete the request. Try again.'
    if (response.status === 401)
      message = path.endsWith('/token/') ? 'Username or password is incorrect.' : expired
    else if (response.status === 403)
      message =
        code === 'permission_denied' &&
        typeof body?.error?.message === 'string' &&
        body.error.message.trim()
          ? body.error.message
          : 'Permission denied by Django.'
    else if (response.status < 500 && typeof body?.error?.message === 'string')
      message = body.error.message
    throw new ApiError(response.status, code, message)
  }
  try {
    return await response.json()
  } catch {
    throw new Error('Unexpected response from Django.')
  }
}

const post = (body: Json) => ({
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify(body),
})
function requireString(value: unknown): string {
  if (typeof value !== 'string' || !value)
    throw new Error('Django returned an incomplete authentication response.')
  return value
}
function expiry(token: string): number {
  try {
    const body = JSON.parse(atob(token.split('.')[1].replace(/-/g, '+').replace(/_/g, '/')))
    if (typeof body.exp === 'number' && Number.isFinite(body.exp)) return body.exp * 1000
  } catch {
    /* The token response must contain an expiry before renewal can be scheduled. */
  }
  throw new Error('Django returned an unreadable token expiry.')
}
type SessionListener = (user: AuthenticatedUser | null, reason?: string) => void

export class DjangoAuth implements AuthService {
  private access = ''
  private refresh = ''
  private expires = 0
  private generation = 0
  private revision = 0
  private refreshing?: Promise<AuthenticatedUser>
  private listener?: SessionListener
  private identity?: AuthenticatedUser

  subscribe(listener: SessionListener) {
    this.listener = listener
    return () => {
      if (this.listener === listener) this.listener = undefined
    }
  }

  private assertCurrent(generation: number) {
    if (generation !== this.generation) throw new Error('Session ended.')
  }

  private async accept(pair: Json, generation: number, previousRefresh?: string) {
    this.assertCurrent(generation)
    const access = requireString(pair.access)
    const refresh = requireString(pair.refresh ?? previousRefresh)
    const expires = expiry(access)
    const me = await request('/api/auth/me/', { headers: { Authorization: 'Bearer ' + access } })
    this.assertCurrent(generation)
    if ((typeof me.id !== 'number' && typeof me.id !== 'string') || me.is_active !== true)
      throw new Error('Django did not return an active account.')
    const username = requireString(me.username)
    const business = me.business as Json | undefined
    const user = makeUser(
      {
        userId: String(me.id),
        username,
        fullName: me.full_name ? requireString(me.full_name) : username,
        backendRole: requireString(me.role),
      },
      'api',
      business
        ? { businessId: requireString(business.id), businessName: requireString(business.name) }
        : undefined,
    )
    if (
      this.identity &&
      (this.identity.userId !== user.userId ||
        this.identity.backendRole !== user.backendRole ||
        this.identity.businessId !== user.businessId)
    ) {
      throw new Error('Account access changed. Sign in again.')
    }
    this.identity = user
    this.access = access
    this.refresh = refresh
    this.expires = expires
    this.revision++
    return user
  }

  async login(username: string, password: string) {
    this.clear()
    const generation = this.generation
    return this.accept(await request('/api/auth/token/', post({ username, password })), generation)
  }

  private expire(reason: string) {
    this.clear()
    this.listener?.(null, reason)
  }

  renew(): Promise<AuthenticatedUser> {
    if (this.refreshing) return this.refreshing
    const generation = this.generation
    const refresh = this.refresh
    if (!refresh) return Promise.reject(new Error(expired))
    this.refreshing = request('/api/auth/token/refresh/', post({ refresh }))
      .then((pair) => {
        // Signed out while renewing: cancel the replacement token too.
        if (generation !== this.generation && typeof pair.refresh === 'string')
          this.cancel(pair.refresh)
        return this.accept(pair, generation, refresh)
      })
      .then((user) => {
        this.assertCurrent(generation)
        this.listener?.(user)
        return user
      })
      .catch((error) => {
        if (generation === this.generation)
          this.expire(error instanceof Error ? error.message : expired)
        throw error
      })
      .finally(() => {
        if (generation === this.generation) this.refreshing = undefined
      })
    return this.refreshing
  }

  async authorized<T>(path: string, options: RequestInit = {}): Promise<T> {
    if (!path.startsWith('/api/') || !this.access) throw new Error(expired)
    const generation = this.generation
    for (let attempt = 0; ; attempt++) {
      if (this.refreshing) await this.refreshing
      this.assertCurrent(generation)
      const revision = this.revision
      const headers = new Headers(options.headers)
      headers.set('Authorization', 'Bearer ' + this.access)
      try {
        const data = await request<T>(path, { ...options, headers })
        this.assertCurrent(generation)
        return data
      } catch (error) {
        this.assertCurrent(generation)
        if (!(error instanceof ApiError) || error.status !== 401) throw error
        if (attempt === 1) {
          if (this.revision === revision) this.expire(expired)
          throw error
        }
        // A different request may already have renewed the rejected access token.
        if (this.revision === revision) await this.renew()
      }
    }
  }

  nextCheck() {
    return Math.max(500, this.expires - Date.now() - 15000)
  }

  /** Cancel a session on the server. Signing out here never waits for it or fails. */
  private cancel(refresh: string) {
    request('/api/auth/logout/', { ...post({ refresh }), keepalive: true }).catch(() => undefined)
  }

  logout() {
    if (this.refresh) this.cancel(this.refresh)
    this.clear()
  }

  private clear() {
    this.generation++
    this.access = ''
    this.refresh = ''
    this.expires = 0
    this.identity = undefined
    this.refreshing = undefined
  }
}
