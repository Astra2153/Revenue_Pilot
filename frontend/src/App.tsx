import { lazy, Suspense, type ComponentType, type LazyExoticComponent } from "react"
import { Routes, Route } from "react-router-dom"
import Layout from "@/components/Layout"
import { FullPageMessage, Offline, Restricted, Unlinked } from "@/components/AccessStates"
import { AppLoading, PageSkeleton } from "@/components/rp/Loading"
import { useAuth } from "@/lib/auth"
import { supabaseConfigured } from "@/lib/supabase"
import { APP_ROUTES } from "@/lib/access"
import Login from "@/pages/Login"

/* Each page is its own JavaScript file, downloaded the first time it is
   opened (React.lazy). Someone who only uses the dashboard never downloads
   the admin page or the charting code other pages need. */
const LOADERS: Record<string, () => Promise<{ default: ComponentType }>> = {
  "/": () => import("@/pages/Dashboard"),
  "/finance": () => import("@/pages/FinancePage"),
  "/customer-intelligence": () => import("@/pages/CustomerIntelligence"),
  "/crm": () => import("@/pages/CRMPortal"),
  "/admin": () => import("@/pages/AdminPortal"),
  "/marketing": () => import("@/pages/MarketingFunnel"),
  "/revenue-bridge": () => import("@/pages/RevenueBridge"),
  "/forecast": () => import("@/pages/ForecastTrust"),
  "/simulator": () => import("@/pages/ScenarioSimulator"),
  "/chatbot": () => import("@/pages/Chatbot"),
  "/reports": () => import("@/pages/ReportsPage"),
  "/audit-log": () => import("@/pages/AuditLog"),
  "/api-keys": () => import("@/pages/ApiKeys"),
  "/developers": () => import("@/pages/Developers"),
}
const PAGES: Record<string, LazyExoticComponent<ComponentType>> = Object.fromEntries(
  Object.entries(LOADERS).map(([path, load]) => [path, lazy(load)]),
)

/* Fetch the page being opened straight away, while we are still finding out who
   is signed in, instead of afterwards. A failure here is retried by React.lazy. */
LOADERS[window.location.pathname]?.().catch(() => undefined)

function App() {
  const { status, me } = useAuth()

  if (!supabaseConfigured) {
    return (
      <FullPageMessage eyebrow="Setup" title="Sign-in isn't configured">
        <p>Set VITE_SUPABASE_URL and VITE_SUPABASE_ANON_KEY, then rebuild.</p>
      </FullPageMessage>
    )
  }
  if (status === "loading") return <AppLoading />
  if (status === "signedOut") return <Login />
  if (status === "offline") return <Offline />
  if (status === "unlinked" || !me) return <Unlinked />

  return (
    <Routes>
      <Route element={<Layout />}>
        {/* A page the role doesn't include renders the Restricted notice, and the
            API would refuse its data anyway. */}
        {APP_ROUTES.map((route) => {
          const Page = PAGES[route.path]
          return (
            <Route key={route.path} path={route.path}
              element={route.canAccess(me) ? <Suspense fallback={<PageSkeleton />}><Page /></Suspense> : <Restricted />} />
          )
        })}
        <Route path="*" element={<Restricted />} />
      </Route>
    </Routes>
  )
}

export default App
