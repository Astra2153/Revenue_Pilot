import { useEffect, useState } from "react"
import { Link, Outlet, useLocation } from "react-router-dom"
import { Dialog as DialogPrimitive } from "radix-ui"
import { LogOut, Menu, Moon, Search, Sun, X } from "lucide-react"
import { cn } from "@/lib/utils"
import { API_BASE_URL, getHealth } from "@/lib/api"
import { useAuth } from "@/lib/auth"
import { useTheme } from "@/lib/theme"
import { APP_ROUTES, ROUTE_GROUPS } from "@/lib/access"
import CommandPalette from "@/components/rp/CommandPalette"
import Logo from "@/components/rp/Logo"

type ApiState = "waking" | "live" | "down"

const LAMP_COPY: Record<ApiState, string> = {
  waking: "Connecting…",
  live: "API connected",
  down: "API unreachable",
}

/** Everything inside the sidebar. Rendered twice: fixed on desktop, in a drawer on phones. */
function SidebarContent({ apiState, onNavigate, onSearch }: { apiState: ApiState; onNavigate?: () => void; onSearch: () => void }) {
  const location = useLocation()
  const { me, signOut } = useAuth()
  const { isDark, toggle } = useTheme()
  // Only show the pages this person's role includes (see lib/access.ts).
  const visible = APP_ROUTES.filter((r) => me && r.canAccess(me))

  return (
    <div className="flex flex-col h-full p-3">
      <div className="mb-4 mt-2 px-2"><Logo /></div>

      <button type="button" className="rp-searchbtn mb-4" onClick={onSearch}>
        <Search size={15} aria-hidden="true" />
        <span className="flex-1">Search</span>
        <kbd className="rp-kbd">Ctrl K</kbd>
      </button>

      <nav aria-label="Main" className="flex-1 overflow-y-auto space-y-5">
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
                    onClick={onNavigate}
                    aria-current={location.pathname === path ? "page" : undefined}
                    className={cn("rp-navitem", location.pathname === path && "rp-navitem--active")}
                  >
                    <Icon className="rp-navicon" size={17} strokeWidth={2} aria-hidden="true" />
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
          <div className="flex items-center gap-1 pl-2 mb-2">
            <div className="min-w-0 flex-1">
              <p className="text-sm font-medium truncate">{me.full_name}</p>
              <p className="text-xs truncate" style={{ color: "var(--rp-muted)" }}>
                {me.role}{me.department ? ` · ${me.department}` : ""}
              </p>
            </div>
            <button type="button" className="rp-iconbtn" onClick={toggle}
              aria-label={isDark ? "Switch to light mode" : "Switch to dark mode"} title={isDark ? "Light mode" : "Dark mode"}>
              {isDark ? <Sun size={16} /> : <Moon size={16} />}
            </button>
            <button type="button" className="rp-iconbtn" onClick={signOut} aria-label="Sign out" title="Sign out">
              <LogOut size={16} />
            </button>
          </div>
        )}
        <div className="flex items-center gap-2 px-2 py-1" role="status">
          <span className={cn("rp-lamp", `rp-lamp--${apiState}`)} aria-hidden="true" />
          <span className="text-xs" style={{ color: "var(--rp-muted)" }}>{LAMP_COPY[apiState]}</span>
          <a href={API_BASE_URL + "/docs"} target="_blank" rel="noopener noreferrer"
            className="ml-auto text-xs underline underline-offset-2" style={{ color: "var(--rp-muted)" }}>
            API docs
          </a>
        </div>
      </div>
    </div>
  )
}

export default function Layout() {
  const location = useLocation()
  const [apiState, setApiState] = useState<ApiState>("waking")
  const [drawerOpen, setDrawerOpen] = useState(false)
  const [paletteOpen, setPaletteOpen] = useState(false)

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

  // Each page starts at the top, with keyboard focus on its content.
  useEffect(() => {
    window.scrollTo(0, 0)
  }, [location.pathname])

  const openPalette = () => {
    setDrawerOpen(false)
    setPaletteOpen(true)
  }

  return (
    <div className="min-h-screen lg:flex">
      <a href="#main" className="rp-skip">Skip to content</a>

      {/* Desktop: a sidebar that stays put while the page scrolls. */}
      <aside className="rp-sidebar hidden lg:block w-60 shrink-0 h-screen sticky top-0">
        <SidebarContent apiState={apiState} onSearch={openPalette} />
      </aside>

      {/* Phone and tablet: a top bar, with the same sidebar in a slide-over drawer.
          Radix Dialog handles the focus trap, Escape and outside-click. */}
      <div className="rp-topbar lg:hidden sticky top-0 z-40 flex items-center gap-1 px-2 h-14">
        <DialogPrimitive.Root open={drawerOpen} onOpenChange={setDrawerOpen}>
          <DialogPrimitive.Trigger className="rp-iconbtn" aria-label="Open menu">
            <Menu size={20} />
          </DialogPrimitive.Trigger>
          <DialogPrimitive.Portal>
            <DialogPrimitive.Overlay className="rp-cmdk-overlay" />
            <DialogPrimitive.Content className="rp-sidebar fixed inset-y-0 left-0 z-[91] w-72 max-w-[85vw]"
              aria-describedby={undefined}>
              <DialogPrimitive.Title className="rp-sr-only">Menu</DialogPrimitive.Title>
              <DialogPrimitive.Close className="rp-iconbtn absolute right-2 top-2" aria-label="Close menu">
                <X size={18} />
              </DialogPrimitive.Close>
              <SidebarContent apiState={apiState} onNavigate={() => setDrawerOpen(false)} onSearch={openPalette} />
            </DialogPrimitive.Content>
          </DialogPrimitive.Portal>
        </DialogPrimitive.Root>
        <Logo size={28} />
        <button type="button" className="rp-iconbtn ml-auto" onClick={openPalette} aria-label="Search">
          <Search size={18} />
        </button>
      </div>

      <main id="main" tabIndex={-1} className="flex-1 min-w-0 outline-none">
        {/* key: remount on navigation so the entrance animation plays for each page */}
        <div key={location.pathname} className="rp-enter">
          <Outlet />
        </div>
      </main>

      <CommandPalette open={paletteOpen} onOpenChange={setPaletteOpen} />
    </div>
  )
}
