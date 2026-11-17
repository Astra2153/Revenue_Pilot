import { lazy, Suspense, type ComponentType, type LazyExoticComponent } from "react"
import { Routes, Route } from "react-router-dom"
import Layout from "@/components/Layout"
import { FullPageMessage, Restricted, Unlinked } from "@/components/AccessStates"
import { Skeleton } from "@/components/rp/Skeleton"
import { useAuth } from "@/lib/auth"
import { supabaseConfigured } from "@/lib/supabase"
import { APP_ROUTES } from "@/lib/access"
import Login from "@/pages/Login"

/* Each page is its own JavaScript file, downloaded the first time it is
   opened (React.lazy). Someone who only uses the dashboard never downloads
   the admin page or the charting code other pages need. */
const PAGES: Record<string, LazyExoticComponent<ComponentType>> = {
  "/": lazy(() => import("@/pages/Dashboard")),
  "/finance": lazy(() => import("@/pages/FinancePage")),
  "/customer-intelligence": lazy(() => import("@/pages/CustomerIntelligence")),
  "/crm": lazy(() => import("@/pages/CRMPortal")),
  "/admin": lazy(() => import("@/pages/AdminPortal")),
  "/marketing": lazy(() => import("@/pages/MarketingFunnel")),
  "/revenue-bridge": lazy(() => import("@/pages/RevenueBridge")),
  "/forecast": lazy(() => import("@/pages/ForecastTrust")),
  "/simulator": lazy(() => import("@/pages/ScenarioSimulator")),
  "/chatbot": lazy(() => import("@/pages/Chatbot")),
  "/reports": lazy(() => import("@/pages/ReportsPage")),
  "/audit-log": lazy(() => import("@/pages/AuditLog")),
  "/api-keys": lazy(() => import("@/pages/ApiKeys")),
  "/developers": lazy(() => import("@/pages/Developers")),
}

/** Shown for the moment a page's code is downloading. */
function PageFallback() {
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

function App() {
  const { status, me } = useAuth()

  if (!supabaseConfigured) {
    return (
      <FullPageMessage eyebrow="Setup" title="Sign-in isn't configured">
        <p>Set VITE_SUPABASE_URL and VITE_SUPABASE_ANON_KEY, then rebuild.</p>
      </FullPageMessage>
    )
  }
  if (status === "loading") return <FullPageMessage eyebrow="RevenuePilot" title={"Loading…"} />
  if (status === "signedOut") return <Login />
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
              element={route.canAccess(me) ? <Suspense fallback={<PageFallback />}><Page /></Suspense> : <Restricted />} />
          )
        })}
        <Route path="*" element={<Restricted />} />
      </Route>
    </Routes>
  )
}

export default App
