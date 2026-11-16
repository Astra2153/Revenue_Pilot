import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react"
import type { Session } from "@supabase/supabase-js"
import { supabase } from "@/lib/supabase"
import { getMe, logSession, type Me } from "@/lib/api"

/* status:
   loading   - working out whether someone is signed in
   signedOut - nobody is signed in: show the login page
   ready     - signed in AND the API returned this person's role
   unlinked  - signed in, but the API refused them (no employee record) */
type AuthStatus = "loading" | "signedOut" | "ready" | "unlinked"

interface AuthState {
  status: AuthStatus
  me: Me | null
  problem: string | null
  signIn: (email: string, password: string) => Promise<string | null>
  signOut: () => Promise<void>
}

const AuthContext = createContext<AuthState | null>(null)

/** Short description of the browser, for the sign-in log. */
function describeDevice(): string {
  const ua = navigator.userAgent
  const browser = /Edg\//.test(ua) ? "Edge" : /Chrome\//.test(ua) ? "Chrome" : /Firefox\//.test(ua) ? "Firefox" : /Safari\//.test(ua) ? "Safari" : "Unknown browser"
  const os = /Windows/.test(ua) ? "Windows" : /Android/.test(ua) ? "Android" : /iPhone|iPad/.test(ua) ? "iOS" : /Mac OS X/.test(ua) ? "macOS" : /Linux/.test(ua) ? "Linux" : "Unknown OS"
  return `${browser} on ${os}`
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [status, setStatus] = useState<AuthStatus>("loading")
  const [me, setMe] = useState<Me | null>(null)
  const [problem, setProblem] = useState<string | null>(null)

  /* Ask OUR API who this is. The role shown in the UI always comes from the
     server, never from anything stored in the browser. */
  const loadMe = useCallback(async (session: Session | null) => {
    if (!session) {
      setMe(null)
      setStatus("signedOut")
      return
    }
    try {
      setMe(await getMe())
      setProblem(null)
      setStatus("ready")
    } catch (err) {
      setMe(null)
      setProblem(err instanceof Error ? err.message : String(err))
      setStatus("unlinked")
    }
  }, [])

  useEffect(() => {
    supabase.auth.getSession().then(({ data }) => loadMe(data.session))
    /* Fires on sign-in and sign-out (including in another tab). Token refreshes
       are skipped: the person and their role have not changed. */
    const { data: listener } = supabase.auth.onAuthStateChange((event, session) => {
      if (event === "SIGNED_IN" || event === "SIGNED_OUT") {
        // setTimeout: Supabase advises against calling its client inside this callback.
        setTimeout(() => loadMe(session), 0)
      }
    })
    return () => listener.subscription.unsubscribe()
  }, [loadMe])

  async function signIn(email: string, password: string): Promise<string | null> {
    const { error } = await supabase.auth.signInWithPassword({ email, password })
    if (error) return error.message
    logSession(describeDevice()).catch(() => undefined) // best effort; never blocks sign-in
    return null
  }

  async function signOut() {
    await supabase.auth.signOut()
  }

  return <AuthContext.Provider value={{ status, me, problem, signIn, signOut }}>{children}</AuthContext.Provider>
}

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error("useAuth must be used inside <AuthProvider>")
  return ctx
}
