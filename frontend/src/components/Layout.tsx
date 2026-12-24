import { useEffect, useState } from "react"
import { Link, Outlet, useLocation } from "react-router-dom"
import { Dialog as DialogPrimitive } from "radix-ui"
import { LogOut, Menu, Moon, PanelLeftClose, PanelLeftOpen, Search, Sun, X } from "lucide-react"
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
function SidebarContent({ apiState, onNavigate, onSearch, collapsed = false, onToggle }: {
  apiState: ApiState
  onNavigate?: () => void
  onSearch: () => void
  collapsed?: boolean
  onToggle?: () => void // desktop only: the phone drawer has its own close button
}) {
  const location = useLocation()
  const { me, signOut } = useAuth()
  const { isDark, toggle } = useTheme()
  // Only show the pages this person's role includes (see lib/access.ts).
  const visible = APP_ROUTES.filter((r) => me && r.canAccess(me))

  return (
    <div className={cn("flex flex-col h-full p-3", collapsed && "items-center px-2")}>
      <div className={cn("mb-4 mt-2 flex items-center gap-2", collapsed ? "flex-col" : "justify-between pl-2")}>
        <Logo markOnly={collapsed} />
        {onToggle && (
          <button type="button" className="rp-iconbtn" onClick={onToggle} aria-expanded={!collapsed}
            aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"} title={collapsed ? "Expand sidebar" : "Collapse sidebar"}>
            {collapsed ? <PanelLeftOpen size={17} /> : <PanelLeftClose size={17} />}
          </button>
        )}
      </div>

      {collapsed ? (
        <button type="button" className="rp-iconbtn mb-4" onClick={onSearch} aria-label="Search" title="Search (Ctrl K)">
          <Search size={17} />
        </button>
      ) : (
        <button type="button" className="rp-searchbtn mb-4" onClick={onSearch}>
          <Search size={15} aria-hidden="true" />
          <span className="flex-1">Search</span>
          <kbd className="rp-kbd">Ctrl K</kbd>
        </button>
      )}

      <nav aria-label="Main" className="flex-1 w-full overflow-y-auto space-y-5">
        {ROUTE_GROUPS.map((group) => {
          const items = visible.filter((r) => r.group === group)
          if (items.length === 0) return null
          return (
            <div key={group}>
              <p className={cn("rp-eyebrow px-3 mb-1.5", collapsed && "rp-sr-only")}>{group}</p>
              <div className="space-y-0.5">
                {items.map(({ path, label, Icon }) => (
                  <Link
                    key={path}
                    to={path}
                    onClick={onNavigate}
                    aria-current={location.pathname === path ? "page" : undefined}
                    title={collapsed ? label : undefined}
                    className={cn("rp-navitem", collapsed && "justify-center px-0", location.pathname === path && "rp-navitem--active")}
                  >
                    <Icon className="rp-navicon" size={17} strokeWidth={2} aria-hidden="true" />
                    <span className={cn(collapsed && "rp-sr-only")}>{label}</span>
                  </Link>
                ))}
              </div>
            </div>
          )
        })}
      </nav>

      <div className="mt-4 pt-3 px-1 w-full" style={{ borderTop: "1px solid var(--rp-hairline)" }}>
        {me && (
          <div className={cn("flex items-center gap-1 mb-2", collapsed ? "flex-col" : "pl-2")}>
            <div className={cn("min-w-0 flex-1", collapsed && "rp-sr-only")}>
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
        <div className={cn("flex items-center gap-2 px-2 py-1", collapsed && "justify-center")} role="status" title={collapsed ? LAMP_COPY[apiState] : undefined}>
          <span className={cn("rp-lamp", `rp-lamp--${apiState}`)} aria-hidden="true" />
          <span className={cn("text-xs", collapsed && "rp-sr-only")} style={{ color: "var(--rp-muted)" }}>{LAMP_COPY[apiState]}</span>
          <a href={API_BASE_URL + "/docs"} target="_blank" rel="noopener noreferrer"
            className={cn("ml-auto text-xs underline underline-offset-2", collapsed && "hidden")} style={{ color: "var(--rp-muted)" }}>
            API docs
          </a>
        </div>
      </div>
    </div>
  )
}

/**
 * Scrolls to a section and marks it briefly. The page may still be downloading
 * or filling with data, which moves the section, so for a few seconds it is
 * kept in place until the person scrolls, taps or types.
 */
function goToSection(id: string) {
  const main = document.getElementById("main")!
  let found = false
  const align = () => {
    const section = document.getElementById(id)
    if (!section) return
    section.scrollIntoView({ block: "start" })
    if (found) return
    found = true
    section.tabIndex = -1
    section.focus({ preventScroll: true })
    section.classList.add("rp-arrived")
    section.addEventListener("animationend", () => section.classList.remove("rp-arrived"), { once: true })
  }
  const watcher = new ResizeObserver(align) // also runs once straight away
  watcher.observe(main)
  const stop = () => {
    watcher.disconnect()
    clearTimeout(timer)
    STOP_ON.forEach((type) => window.removeEventListener(type, stop))
  }
  const timer = setTimeout(stop, 5000)
  STOP_ON.forEach((type) => window.addEventListener(type, stop, { passive: true }))
  return stop
}
const STOP_ON = ["wheel", "touchmove", "pointerdown", "keydown"]

export default function Layout() {
  const location = useLocation()
  const [apiState, setApiState] = useState<ApiState>("waking")
  const [drawerOpen, setDrawerOpen] = useState(false)
  const [paletteOpen, setPaletteOpen] = useState(false)
  // The saved choice wins; otherwise small laptops and landscape tablets start with the narrow rail.
  // Storage can be blocked, so failures are ignored.
  const [collapsed, setCollapsed] = useState(() => {
    let saved: string | null = null
    try {
      saved = localStorage.getItem("rp-sidebar-collapsed")
    } catch {
      /* no saved choice */
    }
    return saved ? saved === "1" : window.innerWidth < 1280
  })

  function toggleSidebar() {
    setCollapsed(!collapsed)
    try {
      localStorage.setItem("rp-sidebar-collapsed", collapsed ? "0" : "1")
    } catch {
      /* not remembered this time */
    }
  }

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

  // Each page starts at the top, or at the section a card linked to ("/finance#margins").
  useEffect(() => {
    if (!location.hash) {
      window.scrollTo(0, 0)
      return
    }
    return goToSection(location.hash.slice(1))
  }, [location])

  const openPalette = () => {
    setDrawerOpen(false)
    setPaletteOpen(true)
  }

  return (
    <div className="min-h-dvh lg:flex">
      <a href="#main" className="rp-skip">Skip to content</a>

      {/* Desktop: a sidebar that stays put while the page scrolls. */}
      <aside className={cn("rp-sidebar rp-sidebar--desktop hidden lg:block shrink-0", collapsed ? "w-[4.5rem]" : "w-60")}>
        <SidebarContent apiState={apiState} onSearch={openPalette} collapsed={collapsed} onToggle={toggleSidebar} />
      </aside>

      {/* Phone and tablet: a top bar, with the same sidebar in a slide-over drawer.
          Radix Dialog handles the focus trap, Escape and outside-click. */}
      <header className="rp-topbar lg:hidden sticky z-40 flex items-center gap-1 px-2 h-14">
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
      </header>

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
