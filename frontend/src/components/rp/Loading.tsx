import { useEffect, useState } from "react"
import { Skeleton } from "@/components/rp/Skeleton"
import { Button } from "@/components/ui/button"
import { useServer, wakeServer } from "@/lib/server"

/**
 * Says why nothing is showing yet: the server is waking, the data is slow, or
 * the server cannot be reached. Shows nothing when all is well, and waits a
 * moment first so a normal page load never flashes it.
 */
export function ServerNotice({ className = "" }: { className?: string }) {
  const { state, since, slow } = useServer()
  const [now, setNow] = useState(Date.now())

  useEffect(() => {
    if (state !== "waking") return
    const timer = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(timer)
  }, [state])

  const seconds = Math.max(0, Math.round((now - since) / 1000))
  if (state === "live" ? !slow : state === "waking" && seconds < 3) return null

  const [title, body] =
    state === "down"
      ? ["The server isn't answering", "It may be restarting, or your connection may be down."]
      : state === "waking"
        ? ["The server is waking up", "It sleeps when nobody is using it. This usually takes under a minute."]
        : ["Still loading your data", "The first load after a quiet spell is the slowest."]

  return (
    <div role="status" className={`rp-glass flex items-center gap-3 px-4 py-3 text-left ${className}`}>
      <span className={`rp-lamp rp-lamp--${state === "down" ? "down" : "waking"}`} aria-hidden="true" />
      <div className="min-w-0 flex-1 text-sm">
        <p className="font-medium">{title}</p>
        <p style={{ color: "var(--rp-muted)" }}>{body}</p>
      </div>
      {state === "waking" && <span className="rp-num text-sm" style={{ color: "var(--rp-muted)" }} aria-hidden="true">{seconds}s</span>}
      {state === "down" && <Button variant="outline" size="sm" onClick={() => wakeServer()}>Try again</Button>}
    </div>
  )
}

/** The outline of a page, while its code or data is on the way. */
export function PageSkeleton() {
  return (
    <div className="rp-page" role="status" aria-label="Loading page">
      <Skeleton className="h-9 w-56" />
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        {[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-24" />)}
      </div>
      <Skeleton className="h-72" />
    </div>
  )
}

/** The outline of the whole app, while we find out who is signed in. */
export function AppLoading() {
  return (
    <main className="min-h-dvh lg:flex">
      <div className="rp-sidebar rp-sidebar--desktop hidden lg:block shrink-0 w-60 p-5 space-y-3" aria-hidden="true">
        <Skeleton className="h-8 w-36 mb-8" />
        {[0, 1, 2, 3, 4, 5].map((i) => <Skeleton key={i} className="h-7" />)}
      </div>
      <div className="flex-1 min-w-0">
        <h1 className="rp-sr-only">Loading RevenuePilot</h1>
        <div className="max-w-[1500px] mx-auto px-4 sm:px-8 pt-4 empty:hidden"><ServerNotice /></div>
        <PageSkeleton />
      </div>
    </main>
  )
}
