import { Routes, Route } from "react-router-dom"
import type { ReactNode } from "react"
import Layout from "@/components/Layout"
import { FullPageMessage, Restricted, Unlinked } from "@/components/AccessStates"
import { useAuth } from "@/lib/auth"
import { supabaseConfigured } from "@/lib/supabase"
import { APP_ROUTES } from "@/lib/access"
import Login from "@/pages/Login"
import Dashboard from "@/pages/Dashboard"
import CRMPortal from "@/pages/CRMPortal"
import AdminPortal from "@/pages/AdminPortal"
import MarketingFunnel from "@/pages/MarketingFunnel"
import ScenarioSimulator from "@/pages/ScenarioSimulator"
import Chatbot from "@/pages/Chatbot"
import AuditLog from "@/pages/AuditLog"
import FinancePage from "@/pages/FinancePage"
import CustomerIntelligence from "@/pages/CustomerIntelligence"
import ReportsPage from "@/pages/ReportsPage"
import ApiKeys from "@/pages/ApiKeys"
import Developers from "@/pages/Developers"

const PAGES: Record<string, ReactNode> = {
  "/": <Dashboard />,
  "/finance": <FinancePage />,
  "/customer-intelligence": <CustomerIntelligence />,
  "/crm": <CRMPortal />,
  "/admin": <AdminPortal />,
  "/marketing": <MarketingFunnel />,
  "/simulator": <ScenarioSimulator />,
  "/chatbot": <Chatbot />,
  "/reports": <ReportsPage />,
  "/audit-log": <AuditLog />,
  "/api-keys": <ApiKeys />,
  "/developers": <Developers />,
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
  if (status === "loading") return <FullPageMessage eyebrow="RevenuePilot" title={"Loading\u2026"} />
  if (status === "signedOut") return <Login />
  if (status === "unlinked" || !me) return <Unlinked />

  return (
    <Routes>
      <Route element={<Layout />}>
        {/* A page the role doesn't include renders the Restricted notice, and the
            API would refuse its data anyway. */}
        {APP_ROUTES.map((route) => (
          <Route key={route.path} path={route.path}
            element={route.canAccess(me) ? PAGES[route.path] : <Restricted />} />
        ))}
        <Route path="*" element={<Restricted />} />
      </Route>
    </Routes>
  )
}

export default App
