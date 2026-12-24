import { useState, type FormEvent } from "react"
import { useAuth } from "@/lib/auth"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import Logo from "@/components/rp/Logo"
import { ServerNotice } from "@/components/rp/Loading"

/* Optional low-privilege demo account, so a visitor can look around.
   These are public (compiled into the bundle), so they must never be an admin. */
const DEMO_EMAIL = import.meta.env.VITE_DEMO_EMAIL as string | undefined
const DEMO_PASSWORD = import.meta.env.VITE_DEMO_PASSWORD as string | undefined

export default function Login() {
  const { signIn } = useAuth()
  const [email, setEmail] = useState("")
  const [password, setPassword] = useState("")
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function handleSubmit(e: FormEvent) {
    e.preventDefault()
    if (busy) return
    setBusy(true)
    setError(null)
    const problem = await signIn(email.trim(), password)
    if (problem) setError(problem)
    setBusy(false)
  }

  function fillDemo() {
    setEmail(DEMO_EMAIL ?? "")
    setPassword(DEMO_PASSWORD ?? "")
  }

  return (
    <main className="min-h-dvh flex flex-col items-center justify-center gap-4 p-4">
      <div className="rp-glass w-full max-w-sm p-6 sm:p-8 rp-enter">
        <div className="mb-8"><Logo size={40} /></div>
        <p className="rp-eyebrow mb-2">Sign in</p>
        <h1 className="text-3xl font-semibold mb-2">Welcome back</h1>
        <p className="text-sm mb-6" style={{ color: "var(--rp-muted)" }}>
          What you can see depends on your role and department.
        </p>

        <form onSubmit={handleSubmit} className="space-y-4" noValidate>
          <div className="space-y-2">
            <Label htmlFor="email">Work email</Label>
            <Input id="email" type="email" autoComplete="username" autoFocus required
              value={email} onChange={(e) => setEmail(e.target.value)} disabled={busy} />
          </div>
          <div className="space-y-2">
            <Label htmlFor="password">Password</Label>
            <Input id="password" type="password" autoComplete="current-password" required
              value={password} onChange={(e) => setPassword(e.target.value)} disabled={busy} />
          </div>

          {error && (
            <p role="alert" className="text-sm rounded-lg p-3" style={{ background: "var(--rp-signal-dim)", color: "var(--rp-on-signal-dim)" }}>
              {error}
            </p>
          )}

          <Button type="submit" className="w-full" disabled={busy || !email || !password}>
            {busy ? "Signing in\u2026" : "Sign in"}
          </Button>
        </form>

        {DEMO_EMAIL && DEMO_PASSWORD && (
          <button type="button" onClick={fillDemo}
            className="mt-4 text-sm underline underline-offset-4" style={{ color: "var(--rp-muted)" }}>
            Use the read-only demo account
          </button>
        )}
      </div>
      <ServerNotice className="w-full max-w-sm" />
    </main>
  )
}
