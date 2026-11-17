import {
  LayoutDashboard,
  Landmark,
  Megaphone,
  Users,
  SlidersHorizontal,
  Briefcase,
  Shield,
  MessageSquare,
  ScrollText,
  Mail,
  KeyRound,
  Code2,
  GitCompareArrows,
  Target,
  type LucideIcon,
} from "lucide-react"
import type { Me } from "@/lib/api"

/* One list drives the sidebar, the router and the route guard, so a page can
   never be reachable but hidden, or shown but blocked.

   IMPORTANT: this only decides what the UI SHOWS. The API checks the same
   rules again on every request, so editing this file in the browser reveals
   a menu item, not any data. */
export interface AppRoute {
  path: string
  label: string
  group: "Overview" | "Analytics" | "Operations" | "Tools"
  Icon: LucideIcon
  canAccess: (me: Me) => boolean
}

const has = (area: string) => (me: Me) => me.areas.includes(area)

export const APP_ROUTES: AppRoute[] = [
  { path: "/", label: "Dashboard", group: "Overview", Icon: LayoutDashboard, canAccess: () => true },
  { path: "/finance", label: "Finance", group: "Analytics", Icon: Landmark, canAccess: has("finance") },
  { path: "/marketing", label: "Marketing", group: "Analytics", Icon: Megaphone, canAccess: has("marketing") },
  { path: "/customer-intelligence", label: "Customers", group: "Analytics", Icon: Users, canAccess: has("customer") },
  { path: "/revenue-bridge", label: "Revenue bridge", group: "Analytics", Icon: GitCompareArrows, canAccess: has("sales") },
  { path: "/forecast", label: "Forecast trust", group: "Analytics", Icon: Target, canAccess: has("finance") },
  // The simulator combines the revenue forecast (finance) with churn (customer).
  { path: "/simulator", label: "Simulator", group: "Analytics", Icon: SlidersHorizontal, canAccess: (me) => has("finance")(me) && has("customer")(me) },
  { path: "/crm", label: "CRM", group: "Operations", Icon: Briefcase, canAccess: (me) => me.is_team_lead },
  { path: "/admin", label: "Admin", group: "Operations", Icon: Shield, canAccess: (me) => me.is_admin },
  { path: "/api-keys", label: "API keys", group: "Operations", Icon: KeyRound, canAccess: (me) => me.is_admin },
  { path: "/chatbot", label: "Chatbot", group: "Tools", Icon: MessageSquare, canAccess: (me) => me.areas.length > 0 },
  { path: "/reports", label: "Reports", group: "Tools", Icon: Mail, canAccess: (me) => me.is_admin },
  { path: "/audit-log", label: "Audit Log", group: "Tools", Icon: ScrollText, canAccess: (me) => me.is_admin },
  { path: "/developers", label: "Developer API", group: "Tools", Icon: Code2, canAccess: () => true },
]

export const ROUTE_GROUPS: AppRoute["group"][] = ["Overview", "Analytics", "Operations", "Tools"]
