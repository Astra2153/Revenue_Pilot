import { useEffect, useState } from "react"
import { Link, Outlet, useLocation } from "react-router-dom"
import { LogOut } from "lucide-react"
import { cn } from "@/lib/utils"
import { getHealth } from "@/lib/api"
import { useAuth } from "@/lib/auth"
import { APP_ROUTES, ROUTE_GROUPS } from "@/lib/access"
import logo from "@/assets/revenuepilot-logo.svg"

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL

type ApiState = "waking" | "live" | "down"

const LAMP_COPY: Record<ApiState, string> = {
  waking: "Connecting\u2026",
  live: "API connected",
  down: "API unreachable",
}

export default function Layout() {
  const location = useLocation()
  const { me, signOut } = useAuth()
  // Only show the pages this person's role includes (see lib/access.ts).
  const visible = APP_ROUTES.filter((r) => me && r.canAccess(me))
  const [apiState, setApiState] = useState<ApiState>("waking")

  useEffect(() => {
    let cancelled = false
    const check = () => {
      getHealth()
        .then(() => !cancelled && setApiState("live"))
        .catch(() => !cancelled && setApiState("down"))
    }
    check()
    const timer = setInterval(check, 60000)
    return () => {
      cancelled = true
      clearInterval(timer)
    }
  }, [])

  return (
    <div className="flex min-h-screen">
      <aside className="rp-sidebar w-60 shrink-0 flex flex-col p-3">
        <img src={logo} alt="RevenuePilot" className="w-full h-auto mb-6 mt-2 px-2" />

        <nav className="flex-1 overflow-y-auto space-y-5">
          {ROUTE_GROUPS.map((group) => {
            const items = visible.filter((r) => r.group === group)
            if (items.length === 0) return null
            return (
              <div key={group}>
                <p className="rp-eyebrow px-3 mb-1.5">{group}</p>
                <div className="space-y-0.5">
                  {items.map(({ path, label, Icon }) => (
                    <Link
                      key={path}
                      to={path}
                      aria-current={location.pathname === path ? "page" : undefined}
                      className={cn("rp-navitem", location.pathname === path && "rp-navitem--active")}
                    >
                      <Icon className="rp-navicon" size={17} strokeWidth={2} />
                      {label}
                    </Link>
                  ))}
                </div>
              </div>
            )
          })}
        </nav>

        <div className="mt-4 pt-3 px-1" style={{ borderTop: "1px solid var(--rp-hairline)" }}>
          {me && (
            <div className="flex items-center gap-2 px-2 mb-3">
              <div className="min-w-0 flex-1">
                <p className="text-sm font-medium truncate">{me.full_name}</p>
                <p className="text-xs truncate" style={{ color: "var(--rp-slate)" }}>
                  {me.role}{me.department ? ` \u00b7 ${me.department}` : ""}
                </p>
              </div>
              <button type="button" onClick={signOut} aria-label="Sign out" title="Sign out"
                className="rounded-lg p-2 hover:bg-white/70" style={{ color: "var(--rp-slate)" }}>
                <LogOut size={16} />
              </button>
            </div>
          )}
          <div className="flex items-center gap-2 px-2 mb-1.5">
            <span className={cn("rp-lamp", `rp-lamp--${apiState}`)} aria-hidden="true" />
            <span className="text-xs" style={{ color: "var(--rp-slate)" }}>
              {LAMP_COPY[apiState]}
            </span>
          </div>
          <a
            href={API_BASE_URL + "/docs"}
            target="_blank"
            rel="noopener noreferrer"
            className="block rounded-lg px-2 py-1.5 text-xs font-medium hover:bg-white/70"
            style={{ color: "var(--rp-slate)" }}
          >
            Backend API docs
          </a>
        </div>
      </aside>

      <main className="flex-1 min-w-0 overflow-x-hidden">
        <Outlet />
      </main>
    </div>
  )
}
