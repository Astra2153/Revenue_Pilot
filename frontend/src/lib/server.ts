import { useSyncExternalStore } from "react"

const HEALTH_URL = `${import.meta.env.VITE_API_BASE_URL}/api/health`
const GIVE_UP_AFTER = 120_000
const RECHECK_EVERY = 60_000

/* waking - no answer yet (the free host sleeps when idle and takes a while to start)
   live   - answering
   down   - no answer for two minutes */
export type ServerState = "waking" | "live" | "down"

let state: ServerState = "waking"
let since = Date.now()
let slowRequests = 0
let waking: Promise<boolean> | null = null
const listeners = new Set<() => void>()

/* React compares snapshots with ===, so state is handed over as one string. */
const snapshot = () => `${state}|${since}|${slowRequests > 0 ? 1 : 0}`
const notify = () => listeners.forEach((listener) => listener())

function setState(next: ServerState) {
  if (next === state) return
  if (next === "waking") since = Date.now()
  state = next
  notify()
}

/* No custom headers, so the browser needs no permission request first. */
const ping = () =>
  fetch(HEALTH_URL, { signal: AbortSignal.timeout(75_000) }).then((r) => r.ok, () => false)

/** Knock until the server answers. True = it is up; false = it stayed silent for two minutes. */
export function wakeServer(): Promise<boolean> {
  waking ??= (async () => {
    const started = Date.now()
    while (!(await ping())) {
      setState("waking")
      if (Date.now() - started > GIVE_UP_AFTER) {
        setState("down")
        return false
      }
      await new Promise((resolve) => setTimeout(resolve, 3000))
    }
    setState("live")
    return true
  })().finally(() => (waking = null))
  return waking
}

/** Called once, before the app draws: the server starts waking while the person is still signing in. */
export function watchServer() {
  wakeServer()
  setInterval(() => document.visibilityState === "visible" && wakeServer(), RECHECK_EVERY)
}

/** Marks a request as slow if it runs past five seconds. Returns the function that ends the watch. */
export function watchRequest(): () => void {
  let slow = false
  const timer = setTimeout(() => {
    slow = true
    slowRequests++
    notify()
  }, 5000)
  return () => {
    clearTimeout(timer)
    if (!slow) return
    slowRequests--
    notify()
  }
}

export function useServer(): { state: ServerState; since: number; slow: boolean } {
  const [current, start, slow] = useSyncExternalStore(
    (listener) => {
      listeners.add(listener)
      return () => listeners.delete(listener)
    },
    snapshot,
  ).split("|")
  return { state: current as ServerState, since: Number(start), slow: slow === "1" }
}
