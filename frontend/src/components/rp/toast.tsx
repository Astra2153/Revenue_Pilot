import { createContext, useCallback, useContext, useRef, useState, type ReactNode } from "react"
import { CircleCheck, TriangleAlert, X } from "lucide-react"

type ToastKind = "success" | "error"
interface Toast {
  id: number
  kind: ToastKind
  message: string
}

interface ToastApi {
  success: (message: string) => void
  error: (message: string) => void
}

const ToastContext = createContext<ToastApi | null>(null)
const MAX_TOASTS = 3
const SUCCESS_MS = 4000
const ERROR_MS = 7000   // errors stay longer: they usually need reading twice

/**
 * Short confirmations ("Employee saved") and action errors, bottom-right.
 * No library: a list in state plus a timer per toast.
 *
 * aria-live makes screen readers announce each message without moving focus:
 * "polite" for confirmations, "assertive" for errors.
 */
export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([])
  const nextId = useRef(1)

  const dismiss = useCallback((id: number) => setToasts((list) => list.filter((t) => t.id !== id)), [])

  const push = useCallback((kind: ToastKind, message: string) => {
    const id = nextId.current++
    setToasts((list) => [...list, { id, kind, message }].slice(-MAX_TOASTS))
    setTimeout(() => dismiss(id), kind === "error" ? ERROR_MS : SUCCESS_MS)
  }, [dismiss])

  const api = useRef<ToastApi>({
    success: (message) => push("success", message),
    error: (message) => push("error", message),
  })

  return (
    <ToastContext.Provider value={api.current}>
      {children}
      <div className="rp-toasts">
        {toasts.map((t) => (
          <div key={t.id} className="rp-toast" role={t.kind === "error" ? "alert" : "status"}
            aria-live={t.kind === "error" ? "assertive" : "polite"}>
            {t.kind === "error"
              ? <TriangleAlert size={18} style={{ color: "var(--rp-signal-text)", flex: "none", marginTop: 1 }} aria-hidden="true" />
              : <CircleCheck size={18} style={{ color: "var(--rp-up-text)", flex: "none", marginTop: 1 }} aria-hidden="true" />}
            <p className="flex-1 min-w-0 break-words">{t.message}</p>
            <button type="button" onClick={() => dismiss(t.id)} aria-label="Dismiss" style={{ color: "var(--rp-muted)" }}>
              <X size={16} />
            </button>
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  )
}

export function useToast(): ToastApi {
  const ctx = useContext(ToastContext)
  if (!ctx) throw new Error("useToast must be used inside <ToastProvider>")
  return ctx
}

/** The readable part of an unknown thrown value. */
export function errorMessage(err: unknown): string {
  return err instanceof Error ? err.message : String(err)
}
