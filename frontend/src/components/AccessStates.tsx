import type { ReactNode } from "react"
import { useAuth } from "@/lib/auth"
import { Button } from "@/components/ui/button"

/** Centered full-page message, used for loading, setup and access problems. */
export function FullPageMessage({ eyebrow, title, children }: { eyebrow: string; title: string; children?: ReactNode }) {
  return (
    <main className="min-h-screen flex items-center justify-center p-4">
      <div className="max-w-md text-center">
        <p className="rp-eyebrow mb-2">{eyebrow}</p>
        <h1 className="text-2xl font-semibold mb-3">{title}</h1>
        <div className="text-sm space-y-4" style={{ color: "var(--rp-slate)" }}>{children}</div>
      </div>
    </main>
  )
}

/** Shown inside the app shell when a signed-in user opens a page their role does not include. */
export function Restricted() {
  const { me } = useAuth()
  return (
    <div className="p-8 flex justify-center">
      <div className="max-w-md text-center mt-16">
        <p className="rp-eyebrow mb-2">Restricted</p>
        <h1 className="text-2xl font-semibold mb-3">This page isn't part of your role</h1>
        <p className="text-sm" style={{ color: "var(--rp-slate)" }}>
          You're signed in as {me?.role}
          {me?.department ? ` in ${me.department}` : ""}. Ask an admin if you need access.
        </p>
      </div>
    </div>
  )
}

/** Signed in to Supabase, but the API could not match the login to an employee. */
export function Unlinked() {
  const { problem, signOut } = useAuth()
  return (
    <FullPageMessage eyebrow="Almost there" title="Your login isn't set up yet">
      <p>{problem ?? "The API could not confirm your account."}</p>
      <p>
        If the API was asleep, wait a minute and reload. Otherwise an admin needs to link this
        login to your employee record.
      </p>
      <div className="flex gap-2 justify-center">
        <Button variant="outline" onClick={() => window.location.reload()}>Reload</Button>
        <Button onClick={signOut}>Sign out</Button>
      </div>
    </FullPageMessage>
  )
}
