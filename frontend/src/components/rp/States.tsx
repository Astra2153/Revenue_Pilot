import type { ReactNode } from "react"
import { Inbox, TriangleAlert } from "lucide-react"
import { ApiError } from "@/lib/api"
import { Button } from "@/components/ui/button"

/** Nothing to show yet: say what would appear here and, if possible, how to get it. */
export function EmptyState({ title, children, action }: { title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="flex flex-col items-center text-center py-10 px-4">
      <Inbox size={28} style={{ color: "var(--rp-muted)" }} aria-hidden="true" />
      <p className="font-medium mt-3">{title}</p>
      {children && <p className="text-sm mt-1 max-w-md" style={{ color: "var(--rp-muted)" }}>{children}</p>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  )
}

/** A request failed: say what happened in plain words and offer a way forward. */
export function ErrorState({ error, onRetry }: { error: Error; onRetry?: () => void }) {
  const status = error instanceof ApiError ? error.status : null
  /* A failed fetch with no HTTP status is nearly always the free-tier API
     waking from sleep, so say that instead of "Failed to fetch". */
  const { title, body } =
    status === 403
      ? { title: "Your role doesn't include this", body: error.message }
      : status === 429
        ? { title: "Slow down a little", body: error.message }
        : status === null
          ? { title: "Can't reach the server", body: "Check your connection, then try again." }
          : status >= 500
            ? { title: "The server had a problem", body: "Nothing you did wrong. Try again in a moment." }
            : { title: "Something went wrong", body: error.message }

  return (
    <div role="alert" className="flex flex-col items-center text-center py-10 px-4">
      <TriangleAlert size={28} style={{ color: "var(--rp-signal-text)" }} aria-hidden="true" />
      <p className="font-medium mt-3">{title}</p>
      <p className="text-sm mt-1 max-w-md" style={{ color: "var(--rp-muted)" }}>{body}</p>
      {onRetry && status !== 403 && (
        <Button variant="outline" className="mt-4" onClick={onRetry}>Try again</Button>
      )}
    </div>
  )
}

/** Small inline error line for forms and actions. */
export function InlineError({ children }: { children: ReactNode }) {
  if (!children) return null
  return (
    <p role="alert" className="text-sm" style={{ color: "var(--rp-signal-text)" }}>
      {children}
    </p>
  )
}
