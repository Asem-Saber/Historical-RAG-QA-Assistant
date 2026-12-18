// Memory only, deliberately: an access token in localStorage is readable by
// any injected script, and the refresh cookie restores the session on reload.
let held: string | null = null

export function readToken(): string | null {
  return held
}

export function writeToken(token: string): void {
  held = token
}

export function clearToken(): void {
  held = null
}
